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
    ap.add_argument("--max-candidates", type=int, default=10,
                    help="max historical candidates selected per run (default: 10)")
    args = ap.parse_args()

    print("=" * 60)
    print("REALITY NEWS - News-to-History Feeder v10.0 (archive-only era)")
    print("=" * 60)
    print("Owner redesign Dec 23: news is raw material. No news pages, no news")
    print("AI enrichment. Collect -> dedupe -> SELECT the stories that deserve")
    print("a permanent historical record -> queue them for the archive pipeline.")
    print("(Selection = Groq + OpenRouter keys. Archive enrichment = Gemini keys.)")

    pm = ProviderManager()

    print("\n[1/6] Collecting news from providers...")
    report_phase(1, "collecting from all sources (60s gaps)")
    raw = collect(pm)
    if not raw:
        print("  WARNING: No articles collected - check API keys/network.")

    print("\n[2/6] Normalizing (%d raw)..." % len(raw))
    report_phase(2, "")
    arts = normalize(raw)

    print("[3/6] Deduplicating (%d)..." % len(arts))
    report_phase(3, "")
    arts = deduplicate(arts)
    arts.sort(key=_published_time, reverse=True)
    print("  -> %d unique articles" % len(arts))

    print("\n[4/6] HISTORY SELECTION (Groq + OpenRouter): which stories deserve")
    print("      a permanent historical record?")
    report_phase(4, "selecting from %d unique stories" % len(arts))
    picked = []
    try:
        from live.news_history_feed import select_historical
        picked = select_historical(arts, max_items=args.max_candidates)
    except Exception as e:
        print("  x history selection failed (%s)" % e)

    # B2 storage report (Dec 23 owner spec: NO auto-delete anywhere, report only)
    b2_report = {}
    try:
        _b2 = B2Client()
        if _b2.available:
            b2_report = _b2.storage_report()
            print("\n[B2] storage report (no deletions): %.1fMB, %s objects" % (
                b2_report.get("total_bytes", 0) / 1e6, b2_report.get("objects", "?")))
    except Exception as e:
        print("  x B2 storage report failed (%s)" % e)

    print("\n[5/6] Queueing candidates for the archive pipeline...")
    report_phase(5, "%d historical candidates" % len(picked))
    from archive.main import _slugify  # same slug basis as archive stubs

    feed_items = []
    fs = FirestoreWriter()
    if picked and fs.available:
        try:
            from live.news_history_feed import write_candidates
            n = write_candidates(fs, picked)
            print("  OK %d candidates queued (archive_news_queue, pending)" % n)
            for item in picked:
                feed_items.append({
                    "slug": _slugify(item.get("title", "")),
                    "title": item.get("title", ""),
                    "why": item.get("why", ""),
                    "category": item.get("category", "war-politics"),
                    "event_date": item.get("event_date", ""),
                })
        except Exception as e:
            print("  x candidate queueing failed (%s)" % e)

    print("\n[6/6] Publishing history feed + status...")
    report_phase(6, "")
    now = datetime.now(timezone.utc)
    now_iso = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if fs.available:
        feed_doc = {
            "version": now.strftime("%Y%m%d.%H%M"),
            "updated_at": now_iso,
            "count": len(feed_items),
            "items": feed_items,
            "note": "Today's news selected for permanent historical records. "
                    "Records appear in the archive once the AI enrichment pass completes.",
        }
        fs.write_news("history_feed", feed_doc)
        fs.write_pipeline_status({
            "last_feed_update": now_iso,
            "collected": len(arts),
            "selected_for_history": len(feed_items),
            "b2_storage": b2_report,
            "ai_stats": {"selection_provider": "groq+openrouter"},
            "version": feed_doc["version"],
            "source": "news-feeder",
        })
        print("  OK Firestore updated (news_data/history_feed: %d items)" % len(feed_items))
    else:
        print("  i Firestore not configured - candidates not queued (CI/keys check)")
    print("\nDone. Archive pipeline (next step in this run) will import the")
    print("candidates as topic stubs and enrich them to the 700-word standard.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
