"""Reality News — Live News Pipeline (main)
Pipeline: collect -> normalize -> dedup -> AI process -> breaking/trending -> publish

Usage:  python backend/live/main.py  [--no-ai]"""

import argparse
import os
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from dotenv import load_dotenv
load_dotenv(ROOT / "backend" / ".env")

from fetchers import providers as P
from live.provider_manager import ProviderManager, load_settings
from live.publisher import publish, select_breaking
from ai.groq_client import GroqClient, keyword_categorize
from ai.openrouter_client import OpenRouterClient
from processing.normalizer import normalize, deduplicate, retain, _is_english
from storage.b2_client import B2Client
from firebase.firestore_client import FirestoreWriter


def collect(pm, provider_gap=60):
    raw = []
    for prov in pm.enabled():
        pid = prov["id"]
        key = pm.keys_for(pid)
        if not key:
            pm.record(pid, False, 0, "no API key")
            continue
        try:
            arts = P.FETCHERS[pid](key)
            raw.extend(arts)
            pm.record(pid, True, len(arts))
            print(f"  ✓ {pid}: {len(arts)} articles")
        except Exception as e:
            pm.record(pid, False, 0, str(e)[:120])
            print(f"  ✗ {pid}: {e}")
        # Owner rule: generous gap between API providers — rate limits avoid
        # (Dec 22: raised to 60s per owner instruction — 1 min per provider call)
        time.sleep(provider_gap)
    # RSS feeds (fallback always-on, lighter gap)
    for feed in pm.rss_feeds():
        try:
            arts = P.fetch_rss(feed)
            raw.extend(arts)
            pm.record(feed["id"], True, len(arts))
            print(f"  ✓ rss {feed['id']}: {len(arts)} articles")
        except Exception as e:
            pm.record(feed["id"], False, 0, str(e)[:120])
            print(f"  ✗ rss {feed['id']}: {e}")
        time.sleep(60)  # owner rule: 60s between EVERY request (was 30s)
    return raw



PHASE_NAMES = {1: "Collection", 2: "Normalize", 3: "Deduplicate", 3.5: "AI Processing",
               4: "Retention + Selection", 5: "Images", 6: "Full Details", 7: "Publishing"}


def report_phase(phase, detail="", record=None):
    """Live phase progress -> Firestore meta/pipeline_status (owner Live Monitor).
    Fire-and-forget: a status write failure must NEVER break the pipeline."""
    try:
        import json as _j
        payload = {
            "phase": phase,
            "phase_name": PHASE_NAMES.get(phase, str(phase)),
            "phase_detail": str(detail)[:160],
            "phase_updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "run_kind": "live",
        }
        if record:
            payload["records_processed"] = record
        fs = FirestoreWriter()
        fs.write_pipeline_status(payload)
    except Exception:
        pass


AI_RUN_STATS = {}

# Dec 2026 fix — scheduled runs were being killed at the 180-min job timeout
# after hanging for ~3h in the AI phase (phase 3.5). Three hard guards now:
#   1. AI_VOLUME_CAP  — AI only processes the newest N articles (retain() would
#      publish at most ~120 anyway; processing 700+ collected articles through
#      30s-gapped lanes is what blew the time budget)
#   2. AI_TIME_BUDGET — hard wall-clock budget for the whole AI phase
#   3. DETAILS_TIME_BUDGET — hard budget for the Tavily/Firecrawl details phase
# Anything that misses a budget falls back (keyword categorize) or is marked
# queued for the next run — the run ALWAYS reaches the publish phase.
AI_VOLUME_CAP = 350
AI_TIME_BUDGET_MIN = 60
# Dec 15 (owner): NO queuing — every published article's details in ONE run.
# 6 parallel workers × ~200 min ceiling covers all ~300 even under rate limits;
# quota cooldown inside the generator keeps the ceiling honest.
DETAILS_TIME_BUDGET_MIN = 200


def _published_time(a):
    try:
        d = datetime.fromisoformat(a["published_at"].replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


def ai_process(articles, settings, use_ai=True, deadline=None):
    """v2 AI engine (owner spec, Dec 2026):
    - 12 AI keys across 3 providers (Gemini 4 / Groq 4 / OpenRouter 4)
    - Weighted distribution: Gemini 50% (fastest + longest content),
      Groq 30%, OpenRouter 20%
    - 3 lanes run in PARALLEL; each lane rotates its 4 keys with a strict
      60-second gap between every request on a key (Dec 22: raised from 30s)
    - Failed batches spill to any available provider (failover preserved)
    - Dec 2026 fix: hard wall-clock deadline + live phase heartbeat so the
      phase can never silently consume the whole job timeout again
    - Returns per-provider counts for the AI load dashboard (R5)"""
    from ai.processor import WeightedAI, DualProviderAI

    if use_ai:
        ai = WeightedAI()
        if ai.lanes:
            print(f"  v2 weighted lanes: {', '.join(l.name + ' ' + str(int(l.weight * 100)) + '%' for l in ai.lanes)} | {len(articles)} articles")
            done_batches = [0]
            last_report = [time.time()]

            def progress():
                done_batches[0] += 1
                if time.time() - last_report[0] >= 120:  # heartbeat every 2 min
                    last_report[0] = time.time()
                    print(f"  AI progress: {done_batches[0]} batches done")
                    report_phase(3.5, f"AI progress: {done_batches[0]} batches done")

            articles = ai.process(articles, progress_cb=progress, deadline=deadline)
            by = ai.stats["ai_by_provider"]
            print(f"  AI load: Gemini={by.get('gemini', 0)}, Groq={by.get('groq', 0)}, OpenRouter={by.get('openrouter', 0)}")
            print(f"  Done: summarized={ai.stats['summarized']}, translated={ai.stats['translated']}, failed={ai.stats['failed']}")
            articles = _attach_ai_stats(articles, ai.stats)
        else:
            print("  ✗ No AI providers configured — falling back to legacy dual-provider")
            ai = DualProviderAI()
            if ai.providers:
                articles = ai.process_all(articles, deadline=deadline)
    # Fallback categorization for anything the AI could not process
    from ai.groq_client import keyword_categorize
    for a in articles:
        if not a.get("ai_processed"):
            a["category"] = keyword_categorize(a["title"], a.get("summary", ""), settings)
            a.setdefault("importance", 5)
    return articles


def _attach_ai_stats(articles, stats):
    """Store AI load distribution for the dashboard (R5) — module-level, NOT in articles."""
    global AI_RUN_STATS
    AI_RUN_STATS = {
        "by_provider": stats.get("ai_by_provider", {}),
        "summarized": stats.get("summarized", 0),
        "translated": stats.get("translated", 0),
        "failed": stats.get("failed", 0),
    }
    return articles


SOURCE_RELIABILITY = {
    # R1 — trusted sources get a small importance boost, unknown sources none
    "reuters": 2, "bbc": 2, "dawn": 2, "aljazeera": 2, "guardian": 2,
    "npr": 1, "cnbc": 1, "wired": 1, "techcrunch": 1, "tribune": 1,
    "nation": 1, "business recorder": 1, "euronews": 1, "politico": 1,
    "axios": 1, "vox": 1, "engadget": 1, "globalvoices": 1, "nasa": 2,
}


def apply_source_reliability(articles):
    """R1 — adjust importance by source trust (capped 1-10)."""
    for a in articles or []:
        src_name = (a.get("source") or "").lower()
        boost = next((v for k, v in SOURCE_RELIABILITY.items() if k in src_name), 0)
        try:
            a["importance"] = max(1, min(10, int(a.get("importance", 5)) + (1 if boost >= 2 else 0)))
        except Exception:
            pass
    return articles


def upload_images(articles, max_images=40):
    """Upload article images to Backblaze B2; rewrite image URLs with auth token."""
    b2 = B2Client()
    if not b2.available:
        print("  B2 not configured — keeping provider image URLs")
        return articles
    auth_tok = b2.download_authorization()
    if not auth_tok:
        print("  B2 download authorization failed — keeping provider image URLs")
        return articles
    up = 0
    for a in articles[:max_images]:
        img = a.get("image")
        if not img or not img.startswith("http") or img.startswith("http"):
            if not img:
                continue
        try:
            r = requests.get(img, timeout=15, headers={"User-Agent": "RealityNews/1.0"})
            if r.status_code != 200 or not r.content or len(r.content) < 2000:
                continue
            ctype = r.headers.get("Content-Type", "image/jpeg")
            if "png" in ctype:
                ext, ct = "png", "image/png"
            elif "webp" in ctype:
                ext, ct = "webp", "image/webp"
            else:
                ext, ct = "jpg", "image/jpeg"
            res = b2.upload_image(r.content, ext, ct)
            if res:
                url = b2.image_url(res["key"], auth_tok)
                if url:
                    a["image"] = url
                    a["image_b2"] = True
                    up += 1
        except Exception:
            continue
    print(f"  B2 images uploaded: {up}")
    return articles


import requests  # noqa: E402  (used by upload_images)


def select_trending(articles, limit=12):
    """Stories reported by multiple sources/events = trending score."""
    from collections import Counter
    event_counts = Counter((a.get("event") or a["title"][:40]).lower() for a in articles)
    scored = []
    for a in articles:
        key = (a.get("event") or a["title"][:40]).lower()
        score = event_counts[key] * 2 + (a.get("importance") or 0)
        scored.append((score, a))
    scored.sort(key=lambda x: -x[0])
    seen = set()
    out = []
    for score, a in scored:
        if a["id"] in seen:
            continue
        seen.add(a["id"])
        out.append(a)
        if len(out) >= limit:
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-ai", action="store_true", help="skip AI processing (offline test)")
    ap.add_argument("--no-details", action="store_true", help="skip full article details generation")
    ap.add_argument("--no-research", action="store_true", help="skip Tavily/Firecrawl research")
    args = ap.parse_args()

    print("=" * 60)
    print("REALITY NEWS — Live News Pipeline v9.0")
    print("=" * 60)

    pm = ProviderManager()
    settings = load_settings()

    print("\n[1/8] Collecting news from providers...")
    report_phase(1, "collecting from 27 sources (60s gaps)")
    raw = collect(pm)
    if not raw:
        print("  ⚠ No articles collected — check API keys/network.")

    print(f"\n[2/8] Normalizing ({len(raw)} raw)...")
    report_phase(2, "")
    arts = normalize(raw)

    print(f"[3/8] Deduplicating ({len(arts)})...")
    report_phase(3, "")
    arts = deduplicate(arts)
    print(f"  → {len(arts)} unique articles")

    print("[4/8] AI processing (Groq + Gemini + OpenRouter, failover)...")
    # AI volume cap: newest articles only (publish limit is ~120 anyway)
    if len(arts) > AI_VOLUME_CAP:
        arts.sort(key=_published_time, reverse=True)
        skipped = len(arts) - AI_VOLUME_CAP
        arts = arts[:AI_VOLUME_CAP]
        print(f"  AI volume cap: processing newest {AI_VOLUME_CAP}, skipping {skipped} older articles")
    report_phase(3.5, f"{len(arts)} articles queued for AI")
    try:
        arts = ai_process(arts, settings, use_ai=not args.no_ai,
                          deadline=time.time() + AI_TIME_BUDGET_MIN * 60)
    except Exception as e:
        print(f"  ✗ AI failed ({e}) — using original metadata fallback")

    # All published news must be English — drop records whose translation failed
    before = len(arts)
    arts = [a for a in arts if _is_english(a["title"])]
    if len(arts) < before:
        print(f"  Dropped {before - len(arts)} non-English articles (translation failed)")

    print("[5/8] Retention + selection (published set)...")
    report_phase(4, "")
    arts = retain(arts, settings.get("publish_limits", {}).get("latest", 300))
    breaking = select_breaking(arts, settings)
    trending = select_trending(arts, settings.get("publish_limits", {}).get("trending", 12))
    print(f"  latest={len(arts)} breaking={len(breaking)} trending={len(trending)}")

    # Feature 9 — B2 storage management: delete images older than 35 days
    # (never deleting images still referenced by live articles) + storage report
    b2_report = {}
    try:
        from storage.b2_client import B2Client
        _b2 = B2Client()
        if _b2.available:
            all_live = list(arts) + list(breaking) + list(trending)
            b2_report = _b2.cleanup_old_images(all_live, days=35)
            print(f"  B2 retention: deleted={b2_report.get('deleted')}, kept={b2_report.get('kept')}, "
                  f"bucket={round(b2_report.get('total_bytes', 0) / 1e6, 1)}MB")
    except Exception as e:
        print(f"  ✗ B2 retention failed ({e})")

    print("[6/8] Images for ALL published articles (B2 + Wikimedia Commons fallback)...")
    report_phase(5, "")
    try:
        arts = upload_images(arts, max_images=300)
    except Exception as e:
        print(f"  ✗ B2 failed ({e}) — keeping provider image URLs")

    # Blueprint 11.1: licence-checked Wikimedia Commons fallback for imageless articles
    try:
        from live.image_fallback import fill_missing_images
        arts, commons_n = fill_missing_images(arts)  # 100% coverage guarantee
        if commons_n:
            print(f"  ✓ {commons_n} imageless articles illustrated via Wikimedia Commons")
    except Exception as e:
        print(f"  ✗ Commons fallback failed ({e}) — continuing without")

    print("[7/8] Full article details (Tavily/Firecrawl research + AI coverage)...")
    report_phase(6, "")
    details_generated = 0
    quota_status = {}
    if not args.no_details:
        try:
            from live.article_details import DetailGenerator
            priority_sorted = sorted(
                arts, key=lambda a: (0 if a.get("breaking") else 1, -(a.get("importance") or 0)))
            dg = DetailGenerator(max_details=None if not args.no_research else 0)
            details_generated = dg.generate_for(
                priority_sorted, deadline=time.time() + DETAILS_TIME_BUDGET_MIN * 60)
            quota_status = dg.research.quota.status()
            print(f"  details generated: {details_generated} (ALL articles, research {'ON' if not args.no_research else 'OFF'})")
        except Exception as e:
            print(f"  ✗ details failed ({e}) — articles marked queued")

    # Owner rule: content safety pass — no adult/abusive wording anywhere
    try:
        from live.content_filter import filter_articles
        arts, hits = filter_articles(arts)
        breaking, h2 = filter_articles(breaking)
        trending, h3 = filter_articles(trending)
        if hits + h2 + h3:
            print(f"  ✓ content safety: {hits + h2 + h3} flagged terms softened")
    except Exception as e:
        print(f"  ✗ content filter failed ({e}) — publishing as-is")

    print("[8/8] Publishing JSON + Firestore...")
    report_phase(7, "")
    manifest, sections = publish(arts, breaking, trending, pm.report())

    # Firestore (primary production store)
    fs = FirestoreWriter()
    import json as _json
    fs_ok = fs.write_news("live", {"version": manifest["version"], "updated_at": manifest["updated_at"], "count": len(arts), "articles": arts})
    fs.write_news("breaking", {"version": manifest["version"], "updated_at": manifest["updated_at"], "count": len(breaking), "articles": breaking})
    fs.write_news("trending", {"version": manifest["version"], "updated_at": manifest["updated_at"], "count": len(trending), "articles": trending})
    fs.write_news("sections", {"version": manifest["version"], "updated_at": manifest["updated_at"],
                               "sections": sections,
                               "top5": {k: v[:5] for k, v in sections.items()}})
    fs.write_news("manifest", manifest)
    fs.write_pipeline_status({
        "last_live_update": manifest["updated_at"],
        "records_processed": len(arts) + len(breaking) + len(trending),
        "published": {"latest": len(arts), "breaking": len(breaking), "trending": len(trending),
                      "sections": {k: len(v) for k, v in sections.items()},
                      "details_generated": details_generated},
        "quota_status": quota_status,
        "ai_stats": AI_RUN_STATS,
        "b2_storage": b2_report,
        "version": manifest["version"],
        "source": "live-pipeline",
    })
    # article details -> Firestore
    if details_generated or os.path.isdir(os.path.join(ROOT, "data", "article-details")):
        try:
            from live.article_details import DetailGenerator
            n = DetailGenerator().write_fs(fs)
            if n:
                print(f"  ✓ Firestore article_details published: {n}")
        except Exception as e:
            print(f"  ✗ article_details Firestore: {e}")
    if fs_ok:
        print("  ✓ Firestore updated (news_data)")
    else:
        print("  ℹ Firestore not configured — local JSON only")
    print("\n✓ Pipeline complete — data/news/ updated.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
