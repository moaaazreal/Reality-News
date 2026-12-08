"""Reality News — JSON Publisher v9 (Blueprint Sections 4, 16, 23)
- Asia/Karachi date classification: Today / Yesterday / Last Week / Last Month
- Non-overlapping section assignment + AI-importance ranking
- Sections doc for the frontend; manifest with section versions
- Breaking: importance >= 6 within the Last Week window (blueprint 4.8)"""

import json
import os
import re
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    PK_TZ = ZoneInfo("Asia/Karachi")
except Exception:
    PK_TZ = timezone(timedelta(hours=5))

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA_DIR = os.path.join(ROOT, "data")
NEWS_DIR = os.path.join(DATA_DIR, "news")


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _version():
    return datetime.now(timezone.utc).strftime("%Y%m%d.%H%M")


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    print(f"  ✓ wrote {os.path.relpath(path, ROOT)}")


def _parse(a):
    try:
        d = datetime.fromisoformat(a["published_at"].replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return datetime.now(timezone.utc)


def _slugify(title):
    s = "".join(ch.lower() if ch.isalnum() else "-" for ch in title)[:80]
    s = re.sub(r"-+", "-", s).strip("-")
    return s or "article"


def assign_sections(articles):
    """Non-overlapping chronological sections + ranking (blueprint 4.4/4.6)."""
    now = datetime.now(timezone.utc)
    today_pk = now.astimezone(PK_TZ).date()
    yday_pk = today_pk - timedelta(days=1)

    buckets = {"today": [], "yesterday": [], "last_week": [], "last_month": []}
    for a in articles:
        dt = _parse(a)
        pk_date = dt.astimezone(PK_TZ).date()
        a["published_at_pk"] = dt.astimezone(PK_TZ).strftime("%Y-%m-%dT%H:%M:%S+05:00")
        a["slug"] = _slugify(a["title"])
        age_days = (now - dt).days
        if pk_date == today_pk:
            buckets["today"].append(a)
        elif pk_date == yday_pk:
            buckets["yesterday"].append(a)
        elif age_days < 7:
            buckets["last_week"].append(a)
        elif age_days < 28:
            buckets["last_month"].append(a)

    sections = {}
    for name, arr in buckets.items():
        arr.sort(key=lambda x: -(x.get("importance") or 0))
        for rank, a in enumerate(arr, 1):
            a["rank"] = rank
            a["section"] = name
        sections[name] = [a["id"] for a in arr]
    return sections


def select_breaking(articles, settings):
    """Blueprint 4.8: Breaking may come from Today/Yesterday/Last Week only.
    Threshold importance >= 6; window = 7 days (Last Week boundary)."""
    now = datetime.now(timezone.utc)
    out = []
    for a in articles:
        dt = _parse(a)
        if (now - dt) > timedelta(days=7):
            continue
        if (a.get("importance") or 0) >= 6:
            a["breaking"] = True
            out.append(a)
    out.sort(key=lambda x: -(x.get("importance") or 0))
    return out[:settings.get("publish_limits", {}).get("breaking", 15)]


def publish(latest, breaking, trending, provider_report):
    ver = _version()
    now = _now()

    sections = assign_sections(latest)

    _write(os.path.join(NEWS_DIR, "latest.json"), {
        "version": ver, "updated_at": now, "count": len(latest), "articles": latest})
    _write(os.path.join(NEWS_DIR, "breaking.json"), {
        "version": ver, "updated_at": now, "count": len(breaking), "articles": breaking})
    _write(os.path.join(NEWS_DIR, "trending.json"), {
        "version": ver, "updated_at": now, "count": len(trending), "articles": trending})
    _write(os.path.join(NEWS_DIR, "sections.json"), {
        "version": ver, "updated_at": now, "sections": sections,
        "top5": {k: v[:5] for k, v in sections.items()},
    })

    manifest = {
        "version": ver,
        "updated_at": now,
        "files": {
            "live_news": {"version": ver, "path": "news/latest.json", "count": len(latest)},
            "breaking_news": {"version": ver, "path": "news/breaking.json", "count": len(breaking)},
            "trending_news": {"version": ver, "path": "news/trending.json", "count": len(trending)},
            "sections": {"version": ver, "path": "news/sections.json"},
        },
    }
    _write(os.path.join(NEWS_DIR, "manifest.json"), manifest)

    # CRITICAL (deploy bug fix): mirror JSON into frontend/data/ so the
    # PRODUCTION site (Netlify serves frontend/ only) can fetch /data/news/*.json.
    # Without this, /data/* 404s on production and visitors see no news.
    import shutil
    fe_data = os.path.join(ROOT, "frontend", "data")
    os.makedirs(os.path.join(fe_data, "news"), exist_ok=True)
    os.makedirs(os.path.join(fe_data, "archive", "topics"), exist_ok=True)
    for fn in ("latest.json", "breaking.json", "trending.json", "sections.json", "manifest.json"):
        srcf = os.path.join(NEWS_DIR, fn)
        if os.path.exists(srcf):
            shutil.copy2(srcf, os.path.join(fe_data, "news", fn))
    # archive index + topics mirror (read by archive frontend)
    arc_idx = os.path.join(DATA_DIR, "archive", "index.json")
    if os.path.exists(arc_idx):
        shutil.copy2(arc_idx, os.path.join(fe_data, "archive", "index.json"))
    arc_topics = os.path.join(DATA_DIR, "archive", "topics")
    if os.path.isdir(arc_topics):
        for fn in os.listdir(arc_topics):
            if fn.endswith(".json"):
                shutil.copy2(os.path.join(arc_topics, fn),
                             os.path.join(fe_data, "archive", "topics", fn))
    # pipeline status mirror (console + site status)
    _write(os.path.join(DATA_DIR, "pipeline-status.json"), {
        "last_live_update": now,
        "last_workflow_execution": now,
        "provider_status": provider_report,
        "records_processed": len(latest) + len(breaking) + len(trending),
        "published": {"latest": len(latest), "breaking": len(breaking), "trending": len(trending)},
        "sections": {k: len(v) for k, v in sections.items()},
        "version": ver,
    })
    return manifest, sections
