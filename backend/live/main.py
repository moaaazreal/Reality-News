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


def collect(pm, provider_gap=30):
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
        time.sleep(5)
    return raw


def ai_process(articles, settings, use_ai=True):
    """Dual-provider AI (Groq + OpenRouter):
    - EVERY article: summary generation + English conversion (translate/enhance)
    - If Groq stalls -> OpenRouter takes over; if OpenRouter stalls -> Groq takes over
    - Processes until all articles are handled"""
    from ai.processor import DualProviderAI

    if use_ai:
        ai = DualProviderAI()
        if ai.providers:
            print(f"  Providers: {', '.join(p.name for p in ai.providers)} | {len(articles)} articles to process")
            articles = ai.process_all(articles)
            print(f"  Done: summarized={ai.stats['summarized']}, translated={ai.stats['translated']}")
        else:
            print("  ✗ No AI providers configured")
    # Fallback categorization for anything the AI could not process
    from ai.groq_client import keyword_categorize
    for a in articles:
        if not a.get("ai_processed"):
            a["category"] = keyword_categorize(a["title"], a.get("summary", ""), settings)
            a.setdefault("importance", 5)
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
    raw = collect(pm)
    if not raw:
        print("  ⚠ No articles collected — check API keys/network.")

    print(f"\n[2/8] Normalizing ({len(raw)} raw)...")
    arts = normalize(raw)

    print(f"[3/8] Deduplicating ({len(arts)})...")
    arts = deduplicate(arts)
    print(f"  → {len(arts)} unique articles")

    print("[4/8] AI processing (Groq + Gemini + OpenRouter, failover)...")
    try:
        arts = ai_process(arts, settings, use_ai=not args.no_ai)
    except Exception as e:
        print(f"  ✗ AI failed ({e}) — using original metadata fallback")

    # All published news must be English — drop records whose translation failed
    before = len(arts)
    arts = [a for a in arts if _is_english(a["title"])]
    if len(arts) < before:
        print(f"  Dropped {before - len(arts)} non-English articles (translation failed)")

    print("[5/8] Retention + selection (published set)...")
    arts = retain(arts, settings.get("publish_limits", {}).get("latest", 120))
    breaking = select_breaking(arts, settings)
    trending = select_trending(arts, settings.get("publish_limits", {}).get("trending", 12))
    print(f"  latest={len(arts)} breaking={len(breaking)} trending={len(trending)}")

    print("[6/8] Images for ALL published articles (B2 + Wikimedia Commons fallback)...")
    try:
        arts = upload_images(arts, max_images=120)
    except Exception as e:
        print(f"  ✗ B2 failed ({e}) — keeping provider image URLs")

    # Blueprint 11.1: licence-checked Wikimedia Commons fallback for imageless articles
    try:
        from live.image_fallback import fill_missing_images
        arts, commons_n = fill_missing_images(arts, max_fill=40)
        if commons_n:
            print(f"  ✓ {commons_n} imageless articles illustrated via Wikimedia Commons")
    except Exception as e:
        print(f"  ✗ Commons fallback failed ({e}) — continuing without")

    print("[7/8] Full article details (Tavily/Firecrawl research + AI coverage)...")
    details_generated = 0
    quota_status = {}
    if not args.no_details:
        try:
            from live.article_details import DetailGenerator
            priority_sorted = sorted(
                arts, key=lambda a: (0 if a.get("breaking") else 1, -(a.get("importance") or 0)))
            dg = DetailGenerator(max_details=None if not args.no_research else 0)
            details_generated = dg.generate_for(priority_sorted)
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
