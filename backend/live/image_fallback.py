"""Reality News — Wikimedia Commons image fallback (Blueprint Section 11)
For articles WITHOUT a provider image: search Wikimedia Commons (free licences
only: CC0 / CC-BY / CC-BY-SA / Public Domain), upload to B2, retain attribution.
No watermarked / fair-use / non-free files. Never unrelated or misleading images."""

import json
import os
import re
import sys
import time

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "RealityNews/1.0 (news image fallback; contact via site)"}
ALLOWED = ("cc0", "cc by", "cc-by", "public domain", "pd", "cc by-sa", "cc by sa")
STOPWORDS = {"the", "a", "an", "of", "in", "on", "for", "and", "to", "with", "at", "by", "from", "as", "is", "are", "after", "over", "into", "new", "says", "said", "amid", "us"}


def _query(a):
    """Short keyword query from the headline (top meaningful words)."""
    words = re.findall(r"[A-Za-z]{3,}", a.get("title") or "")
    keep = [w for w in words if w.lower() not in STOPWORDS][:5]
    return " ".join(keep) or (a.get("event") or "")


def _license_ok(meta):
    short = str((meta.get("LicenseShortName") or {}).get("value", "")).lower()
    if any(tag in short for tag in ALLOWED):
        return True
    # License shorthand like "CC BY-SA 4.0" covered above; reject anything else (incl. fair use)
    return False


def find_commons_image(query, max_candidates=4):
    """Returns (bytes, ext, attribution) or None. Only licence-approved files."""
    if not query:
        return None
    try:
        r = requests.get(COMMONS_API, params={
            "action": "query", "format": "json",
            "generator": "search", "gsrsearch": query, "gsrnamespace": 6,
            "gsrlimit": max_candidates, "prop": "imageinfo",
            "iiprop": "url|extmetadata|mime|size", "iiurlwidth": 800,
        }, headers=HEADERS, timeout=20)
        data = r.json()
        pages = (data.get("query") or {}).get("pages") or {}
        for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
            ii = (p.get("imageinfo") or [{}])[0]
            mime = ii.get("mime", "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            meta = ii.get("extmetadata") or {}
            if not _license_ok(meta):
                continue
            url = ii.get("thumburl") or ii.get("url")
            if not url:
                continue
            img = requests.get(url, headers=HEADERS, timeout=20)
            if img.status_code != 200 or len(img.content) < 5000:
                continue
            author = str((meta.get("Artist") or {}).get("value", "Unknown author"))
            author = re.sub(r"<[^>]+>", "", author).strip()[:80]
            lic = str((meta.get("LicenseShortName") or {}).get("value", "")).strip()
            attribution = f"{author} / {lic} / Wikimedia Commons"
            ext = "png" if "png" in mime else "jpg"
            return img.content, ext, attribution, p.get("title", "")
    except Exception:
        return None
    return None


def fill_missing_images(articles, b2=None, max_fill=60):
    """Give every image-less article a licence-approved Commons image via B2."""
    from storage.b2_client import B2Client
    if b2 is None:
        b2 = B2Client()
    if not b2.available:
        print("  Commons fallback: B2 not configured — skipped")
        return articles, 0
    auth_tok = b2.download_authorization()
    if not auth_tok:
        return articles, 0
    filled = 0
    for a in articles:
        if filled >= max_fill:
            break
        if a.get("image") and a.get("image_b2"):
            continue  # already has a stored image
        if a.get("image"):
            continue  # has a provider image (hotlink allowed) — no replacement needed
        res = find_commons_image(_query(a))
        if not res:
            continue
        data, ext, attribution, ftitle = res
        up = b2.upload_image(data, ext, f"image/{ext}")
        if not up:
            continue
        a["image"] = b2.image_url(up["key"], auth_tok)
        a["image_attribution"] = attribution
        a["image_source"] = "wikimedia-commons"
        a["image_b2"] = True
        filled += 1
        time.sleep(0.4)  # polite rate limiting
    print(f"  Commons fallback images: {filled}")
    return articles, filled


if __name__ == "__main__":
    """Standalone pass: read data/news/latest.json, fill images, rewrite + Firestore."""
    path = os.path.join(ROOT, "data", "news", "latest.json")
    with open(path, "r", encoding="utf-8") as f:
        payload = json.load(f)
    arts, n = fill_missing_images(payload.get("articles", []))
    payload["articles"] = arts
    payload["count"] = len(arts)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    from firebase.firestore_client import FirestoreWriter
    from dotenv import load_dotenv
    load_dotenv(os.path.join(ROOT, "backend", ".env"))
    fs = FirestoreWriter()
    if fs.available:
        fs.write_news("live", payload)
    print(f"Commons image pass complete — {n} articles illustrated")
