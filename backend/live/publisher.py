"""Reality News — JSON Publisher
Writes data/news/{latest,breaking,trending}.json + manifest.json + pipeline-status.json
Manifest versioning: frontend checks version -> smart incremental update."""

import json
import os
import time
from datetime import datetime, timezone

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


def publish(latest, breaking, trending, provider_report):
    ver = _version()
    now = _now()

    _write(os.path.join(NEWS_DIR, "latest.json"), {
        "version": ver, "updated_at": now, "count": len(latest), "articles": latest})
    _write(os.path.join(NEWS_DIR, "breaking.json"), {
        "version": ver, "updated_at": now, "count": len(breaking), "articles": breaking})
    _write(os.path.join(NEWS_DIR, "trending.json"), {
        "version": ver, "updated_at": now, "count": len(trending), "articles": trending})

    _write(os.path.join(NEWS_DIR, "manifest.json"), {
        "version": ver,
        "updated_at": now,
        "files": {
            "live_news": {"version": ver, "path": "news/latest.json", "count": len(latest)},
            "breaking_news": {"version": ver, "path": "news/breaking.json", "count": len(breaking)},
            "trending_news": {"version": ver, "path": "news/trending.json", "count": len(trending)},
        },
    })

    _write(os.path.join(DATA_DIR, "pipeline-status.json"), {
        "last_live_update": now,
        "last_workflow_execution": now,
        "provider_status": provider_report,
        "records_processed": len(latest) + len(breaking) + len(trending),
        "published": {"latest": len(latest), "breaking": len(breaking), "trending": len(trending)},
        "version": ver,
    })
