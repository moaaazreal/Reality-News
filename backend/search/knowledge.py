"""Reality News — Free Knowledge Sources (Wikipedia / Wikidata / Dictionary)
Dec 21 owner decision: ALL archive record generation fetches FREE knowledge
FIRST (Wikipedia full extract + Wikidata structured dates + dictionary for
single-word queries), then Tavily, then AI synthesizes the final 700-word
record with that knowledge in front of it. No API keys needed, no daily quota
— only Wikimedia politeness rules (identify via User-Agent, keep low RPS).

ATTRIBUTION (owner accepted): Wikipedia/Wikidata text is CC BY-SA — every
record built with this knowledge carries attribution, and the frontend
"instant reference" card links the source article."""

import json
import re

import requests

UA = {"User-Agent": "RealityNews/1.0 (archive research pipeline)"}
WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_REST = "https://en.wikipedia.org/api/rest_v1"
WIKIDATA_ENTITY = "https://www.wikidata.org/wiki/Special:EntityData"
DICT_API = "https://api.dictionaryapi.dev/api/v2/entries/en"


def wiki_find_title(query):
    """Best matching Wikipedia article title (opensearch — handles fuzzy/typos)."""
    if not query:
        return None
    try:
        r = requests.get(WIKI_API, params={
            "action": "opensearch", "search": query[:120], "limit": 1,
            "namespace": 0, "format": "json", "redirects": "resolve"},
            headers=UA, timeout=15)
        data = r.json()
        titles = data[1] if isinstance(data, list) and len(data) > 1 else []
        return titles[0] if titles else None
    except Exception:
        return None


def wiki_extract(title=None, query=None, max_chars=6000):
    """Full plain-text article extract — well-established facts for the AI to
    synthesize from. Returns {title, extract, url} or None."""
    if not title:
        title = wiki_find_title(query or "")
        if not title:
            return None
    try:
        r = requests.get(WIKI_API, params={
            "action": "query", "prop": "extracts", "explaintext": 1,
            "titles": title, "format": "json", "redirects": 1},
            headers=UA, timeout=20)
        pages = (r.json().get("query") or {}).get("pages") or {}
        for _, pg in pages.items():
            ext = pg.get("extract")
            if ext and len(ext) > 200:
                return {"title": title,
                        "extract": re.sub(r"\n{3,}", "\n\n", ext)[:max_chars],
                        "url": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_")}
    except Exception:
        pass
    return None


def wiki_summary(title=None, query=None):
    """Instant 2-4 sentence summary (REST summary endpoint)."""
    if not title:
        title = wiki_find_title(query or "")
        if not title:
            return None
    try:
        r = requests.get(WIKI_REST + "/page/summary/" +
                         requests.utils.quote(title.replace(" ", "_")),
                         headers=UA, timeout=15)
        d = r.json()
        if d.get("extract"):
            return {"title": d.get("title", title), "summary": d["extract"],
                    "url": (d.get("content_urls") or {}).get("desktop", {}).get("page", "")}
    except Exception:
        pass
    return None


def wikidata_dates(title=None, query=None):
    """Entity description + structured key dates (inception, dissolved, birth,
    start-of-period) from Wikidata — gold for building accurate timelines."""
    if not title:
        title = wiki_find_title(query or "")
        if not title:
            return None
    try:
        r = requests.get(WIKI_API, params={
            "action": "query", "prop": "pageprops", "wikidata": 1,
            "titles": title, "format": "json", "redirects": 1},
            headers=UA, timeout=15)
        pages = (r.json().get("query") or {}).get("pages") or {}
        qid = None
        for _, pg in pages.items():
            qid = (pg.get("pageprops") or {}).get("wikidata_item")
        if not qid:
            return None
        r2 = requests.get(WIKIDATA_ENTITY + "/" + qid + ".json",
                          headers=UA, timeout=20)
        ent = (r2.json().get("entities") or {}).get(qid) or {}
        desc = ((ent.get("descriptions") or {}).get("en") or {}).get("value", "")
        claims = ent.get("claims") or {}
        dates = {}
        for prop in ("P571", "P576", "P569", "P579", "P580"):
            # inception, dissolved/abolished, birth, start time
            for c in claims.get(prop, [])[:1]:
                dv = (((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {})
                t = dv.get("time", "")
                if t and len(t) > 4:
                    dates[prop] = t.lstrip("+-")[:10]
        if desc or dates:
            return {"qid": qid, "description": desc, "dates": dates}
    except Exception:
        pass
    return None


def dictionary_lookup(word):
    """Single-word queries: meaning + origin from the Free Dictionary API."""
    if not word or " " in word.strip():
        return None
    try:
        r = requests.get(DICT_API + "/" + requests.utils.quote(word.strip()),
                         headers=UA, timeout=15)
        if r.status_code != 200:
            return None
        d = r.json()
        e = d[0] if isinstance(d, list) and d else {}
        meaning = ((e.get("meanings") or [{}])[0].get("definitions") or [{}])[0].get("definition", "")
        if not meaning:
            return None
        return {"word": e.get("word", word), "phonetic": e.get("phonetic", ""),
                "meaning": meaning, "origin": e.get("origin", ""),
                "url": "https://dictionaryapi.dev"}
    except Exception:
        pass
    return None


def knowledge_fetch(query):
    """Owner chain STEP 1 — combined free-knowledge fetch.
    Returns {found, block, urls}: `block` is prompt-ready context (with
    attribution note) handed to Tavily/AI steps; `urls` are source links
    stored with the record for the reader."""
    parts, urls = [], []
    word = (query or "").strip()
    if not word:
        return {"found": False, "block": "", "urls": [], "title": None}
    canonical_title = None
    ex = wiki_extract(query=word)
    if ex:
        parts.append("Wikipedia — " + ex["title"] + ":\n" + ex["extract"])
        urls.append(ex["url"])
        canonical_title = ex["title"]  # Dec 23 fix: canonical subject the query resolves to
    wd = wikidata_dates(query=word)
    if wd and (wd.get("description") or wd.get("dates")):
        seg = "Wikidata — " + (wd.get("description") or "")
        if wd.get("dates"):
            seg += " | structured key dates: " + json.dumps(wd["dates"])
        parts.append(seg)
    if " " not in word:
        dl = dictionary_lookup(word)
        if dl:
            seg = "Dictionary — " + dl["word"] + (dl.get("phonetic") or "") + ": " + dl["meaning"]
            if dl.get("origin"):
                seg += " | word origin: " + dl["origin"]
            parts.append(seg)
    if not parts:
        return {"found": False, "block": "", "urls": [], "title": None}
    block = "\n\n".join(parts) + "\n\nATTRIBUTION: portions of this context come from Wikipedia/Wikidata (CC BY-SA)."
    return {"found": True, "block": block[:9000], "urls": urls[:3], "title": canonical_title}
