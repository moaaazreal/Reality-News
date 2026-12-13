"""Reality News — News Fetchers (all providers + RSS + GDELT)
Common output format (normalized):
{
  "id": "<hash>", "title": str, "summary": str (provider desc or ""),
  "category": str (hint or "world"), "source": str, "url": str,
  "published_at": ISO str, "image": str|None, "image_attribution": str|None,
  "provider": str
}"""

import hashlib
import re
import xml.etree.ElementTree as ET

import requests

TIMEOUT = 20
UA = {"User-Agent": "RealityNews/1.0 (+https://reality-news.netlify.app)"}


def _mkid(url, title):
    return hashlib.sha1((url or title).encode("utf-8")).hexdigest()[:16]


def _mk(provider, title, url, source, summary="", category="world",
        published_at=None, image=None):
    title = (title or "").strip()
    if not title or not url:
        return None
    rec = {
        "id": _mkid(url, title),
        "title": title,
        "summary": re.sub(r"\s+", " ", (summary or "")).strip(),
        "category": category,
        "source": source,
        "url": url,
        "published_at": published_at,
        "image": image if image and image.startswith("http") else None,
        "image_attribution": source if image else None,
        "provider": provider,
        "ai_processed": False,
        "breaking": False,
        "importance": 0,
        "event": None,
    }
    # Pakistan hint marker: Pakistani outlets ALWAYS land in the Pakistan
    # section (owner rule) even when AI assigns a topical category later.
    if category == "pakistan":
        rec["cat_hint"] = "pakistan"
    return rec


def _get(url, **kw):
    r = requests.get(url, timeout=TIMEOUT, headers=UA, **kw)
    r.raise_for_status()
    return r


# ---------------- NewsAPI.org ----------------
def fetch_newsapi(key, categories=("world", "technology", "business", "sports", "science", "health")):
    out = []
    try:
        r = _get("https://newsapi.org/v2/top-headlines", params={
            "language": "en", "pageSize": 50, "apiKey": key})
        data = r.json()
        for a in data.get("articles", []):
            out.append(_mk("newsapi", a.get("title"), a.get("url"), (a.get("source") or {}).get("name", "NewsAPI"),
                           a.get("description"), "world", a.get("publishedAt"), a.get("urlToImage")))
        # Pakistan headlines
        r = _get("https://newsapi.org/v2/top-headlines", params={
            "country": "pk", "pageSize": 30, "apiKey": key})
        for a in r.json().get("articles", []):
            out.append(_mk("newsapi", a.get("title"), a.get("url"), (a.get("source") or {}).get("name", "NewsAPI"),
                           a.get("description"), "pakistan", a.get("publishedAt"), a.get("urlToImage")))
    except Exception:
        raise
    return [x for x in out if x]


# ---------------- World News API ----------------
def _domain_name(url):
    """Readable source name from the article URL (Dec 2026 fix: source_country
    was being used as the source — visitors saw country codes like 'cy'/'ge'/'ug'
    as publisher names)."""
    m = re.search(r"https?://([^/]+)", url or "")
    return (m.group(1).replace("www.", "") if m else "") or "WorldNewsAPI"


def fetch_worldnewsapi(key):
    r = _get("https://api.worldnewsapi.com/search-news", params={
        "api-key": key, "language": "en", "number": 50,
        "sort": "publish-time", "sort-direction": "desc"})
    out = []
    for a in r.json().get("news", []):
        out.append(_mk("worldnewsapi", a.get("title"), a.get("url"), _domain_name(a.get("url")),
                       a.get("summary") or a.get("text", "")[:300], "world",
                       a.get("publish_date"), (a.get("image") or None)))
    return [x for x in out if x]


# ---------------- APITube ----------------
def fetch_apitube(key):
    out = []
    for topic, cat in [("technology", "technology"), ("artificial-intelligence", "ai"),
                       ("business-finance", "business")]:
        try:
            r = _get("https://api.apitube.io/v1/news/everything", params={
                "api_key": key, "limit": 25,
                "topic_category.id": topic})
            for a in r.json().get("results", []):
                out.append(_mk("apitube", a.get("title"), a.get("url"),
                               (a.get("source") or {}).get("name", "APITube"),
                               a.get("description"), cat,
                               a.get("published_at"), a.get("image_url")))
        except Exception:
            continue
    return [x for x in out if x]


# ---------------- NewsData.io ----------------
def fetch_newsdata(key):
    r = _get("https://newsdata.io/api/1/latest", params={
        "apikey": key, "language": "english", "size": 30,
        "country": "pk,us,gb,in"})
    out = []
    for a in r.json().get("results", []):
        pub = a.get("pubDate")
        out.append(_mk("newsdata", a.get("title"), a.get("link"),
                       a.get("source_id", "NewsData"), a.get("description"),
                       "pakistan" if "pk" in (a.get("country") or []) else "world",
                       pub, (a.get("image_url") or None)))
    return [x for x in out if x]


# ---------------- FreeNewsAPI ----------------
def fetch_freenewsapi(key):
    out = []
    for cat, hint in [("world", "world"), ("technology", "technology"), ("business", "business")]:
        try:
            r = _get("https://freenewsapi.com/api/v1/search", params={
                "api_key": key, "q": cat, "language": "en", "sort": "publish-time:desc", "limit": 25})
            for a in r.json().get("news", []):
                out.append(_mk("freenewsapi", a.get("title"), a.get("link"),
                               a.get("source", "FreeNewsAPI"), a.get("snippet") or a.get("description"),
                               hint, a.get("published_at") or a.get("pubDate"), a.get("image")))
        except Exception:
            continue
    return [x for x in out if x]


# ---------------- RSS feeds ----------------
def fetch_rss(feed):
    """Minimal RSS 2.0 + Atom parser (no external feed lib needed).
    Atom support added Dec 9 (vox etc. return <feed><entry> format)."""
    out = []
    try:
        r = _get(feed["url"])
        root = ET.fromstring(r.content)
        seen = set()

        def clean(html):
            return re.sub(r"<[^>]+>", "", html or "")[:300]

        def add(pid, title, link, desc, pub, media):
            title = (title or "").strip()
            link = (link or "").strip()
            if not title or not link or (title, link) in seen:
                return
            seen.add((title, link))
            out.append(_mk(pid, title, link, feed["name"], clean(desc),
                           feed.get("category_hint", "world"), pub, media))

        # RSS 2.0: <item>
        for item in root.iter("item"):
            enc = item.find("{http://search.yahoo.com/mrss/}content")
            add("rss:" + feed["id"], item.findtext("title"), item.findtext("link"),
                item.findtext("description"), item.findtext("pubDate"),
                enc.get("url") if enc is not None else None)

        # Atom: <entry> (link is an attribute, not text)
        for item in root.iter("{http://www.w3.org/2005/Atom}entry"):
            link = None
            for l in item.findall("{http://www.w3.org/2005/Atom}link"):
                if l.get("rel") in (None, "alternate"):
                    link = l.get("href")
                    break
            media = None
            enc = item.find("{http://search.yahoo.com/mrss/}content")
            if enc is not None:
                media = enc.get("url")
            add("rss:" + feed["id"],
                item.findtext("{http://www.w3.org/2005/Atom}title"), link,
                item.findtext("{http://www.w3.org/2005/Atom}summary") or
                item.findtext("{http://www.w3.org/2005/Atom}content"),
                item.findtext("{http://www.w3.org/2005/Atom}updated"), media)
    except Exception:
        return []
    return [x for x in out if x]


FETCHERS = {
    "newsapi": fetch_newsapi,
    "worldnewsapi": fetch_worldnewsapi,
    "apitube": fetch_apitube,
    "newsdata": fetch_newsdata,
    "freenewsapi": fetch_freenewsapi,
}
