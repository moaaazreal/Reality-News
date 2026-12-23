"""Reality News — Archive System (main)
GDELT DOC 2.0 based historical discovery + topic encyclopedia stubs + events.
Resumable backfill: checkpoint file data/archive/checkpoints/checkpoint.json

Usage:  python backend/archive/main.py  [--topics slug1,slug2]"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

import requests

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, "backend", ".env"))

ARCHIVE_DIR = os.path.join(ROOT, "data", "archive")
CHECKPOINT = os.path.join(ARCHIVE_DIR, "checkpoints", "checkpoint.json")

GDELT_DOC = "https://api.gdeltproject.org/api/v2/doc/doc"

TOPIC_REGISTRY = [
    {"slug": "artificial-intelligence", "name": "Artificial Intelligence",
     "query": "artificial intelligence",
     "overview": "The development of machines capable of performing tasks that require human-like intelligence — from early symbolic AI to modern deep learning systems.",
     "timeline": [
         {"date": "1950", "title": "Turing Test proposed", "description": "Alan Turing publishes Computing Machinery and Intelligence, proposing the Turing Test."},
         {"date": "1956", "title": "Dartmouth Conference", "description": "The term Artificial Intelligence is coined at the Dartmouth Summer Research Project."},
         {"date": "1997", "title": "Deep Blue beats Kasparov", "description": "IBM Deep Blue defeats world chess champion Garry Kasparov."},
         {"date": "2012", "title": "AlexNet deep learning breakthrough", "description": "Deep neural networks transform computer vision."},
         {"date": "2017", "title": "Transformer architecture", "description": "Google publishes Attention Is All You Need."},
         {"date": "2022", "title": "ChatGPT launch", "description": "Conversational AI reaches mass adoption."},
         {"date": "2023", "title": "Multimodal models era", "description": "Large language models integrate text, image and audio capabilities."},
     ]},
    {"slug": "space-exploration", "name": "Space Exploration",
     "query": "space exploration NASA",
     "overview": "Humanity's journey beyond Earth — satellites, crewed missions, lunar and planetary exploration, and commercial spaceflight.",
     "timeline": [
         {"date": "1957", "title": "Sputnik 1", "description": "The first artificial satellite, launched by the USSR."},
         {"date": "1961", "title": "First human in space", "description": "Yuri Gagarin orbits Earth aboard Vostok 1."},
         {"date": "1969", "title": "Apollo 11 Moon landing", "description": "Neil Armstrong and Buzz Aldrin walk on the Moon."},
         {"date": "1998", "title": "ISS construction begins", "description": "The International Space Station's first module launches."},
         {"date": "2012", "title": "Curiosity lands on Mars", "description": "NASA's rover begins exploring Gale Crater."},
         {"date": "2021", "title": "James Webb Space Telescope", "description": "The most powerful space telescope launches."},
         {"date": "2023", "title": "Commercial spaceflight era", "description": "Private companies expand crewed and uncrewed missions."},
     ]},
    {"slug": "internet-history", "name": "Internet History",
     "query": "internet history ARPANET",
     "overview": "From ARPANET to the global web — the network that reshaped communication, commerce and society.",
     "timeline": [
         {"date": "1969", "title": "ARPANET's first message", "description": "The first nodes of ARPANET exchange data."},
         {"date": "1983", "title": "TCP/IP adoption", "description": "ARPANET switches to TCP/IP, the modern internet protocol."},
         {"date": "1991", "title": "World Wide Web goes public", "description": "Tim Berners-Lee releases the WWW."},
         {"date": "2004", "title": "Social media era", "description": "Facebook launches, reshaping online interaction."},
         {"date": "2007", "title": "Smartphone internet", "description": "The iPhone puts the web in every pocket."},
     ]},
    {"slug": "pakistan-history", "name": "Pakistan History",
     "query": "Pakistan history",
     "overview": "Key historical milestones of Pakistan — independence, constitutional development, and major national events.",
     "timeline": [
         {"date": "1947", "title": "Independence", "description": "Pakistan becomes an independent state on 14 August 1947."},
         {"date": "1956", "title": "First constitution", "description": "Pakistan adopts its first constitution, becoming the Islamic Republic."},
         {"date": "1973", "title": "Current constitution", "description": "The 1973 Constitution is adopted."},
         {"date": "1998", "title": "Nuclear tests", "description": "Pakistan conducts nuclear tests in Chagai."},
     ]},
    {"slug": "world-wars", "name": "World Wars",
     "query": "world war history",
     "overview": "The two global conflicts of the 20th century that reshaped the modern world order.",
     "timeline": [
         {"date": "1914", "title": "World War I begins", "description": "The assassination at Sarajevo triggers global war."},
         {"date": "1918", "title": "WWI ends", "description": "Armistice ends the Great War."},
         {"date": "1939", "title": "World War II begins", "description": "Germany invades Poland."},
         {"date": "1945", "title": "WWII ends", "description": "Victory in Europe and the Pacific; the UN is founded."},
     ]},
    {"slug": "climate-change", "name": "Climate Change",
     "query": "climate change global warming",
     "overview": "The science, politics and impacts of Earth's changing climate.",
     "timeline": [
         {"date": "1988", "title": "IPCC founded", "description": "The Intergovernmental Panel on Climate Change is established."},
         {"date": "1997", "title": "Kyoto Protocol", "description": "First major treaty on emission reductions."},
         {"date": "2015", "title": "Paris Agreement", "description": "Nearly every nation commits to limiting warming."},
     ]},
    {"slug": "scientific-discoveries", "name": "Scientific Discoveries",
     "query": "scientific discovery",
     "overview": "Breakthrough moments in science — from the double helix to gravitational waves.",
     "timeline": [
         {"date": "1953", "title": "DNA structure", "description": "Watson and Crick describe the double helix."},
         {"date": "1969", "title": "Apollo 11 samples", "description": "Moon rocks transform planetary science."},
         {"date": "2015", "title": "Gravitational waves detected", "description": "LIGO confirms Einstein's century-old prediction."},
     ]},
    {"slug": "technology-evolution", "name": "Technology Evolution",
     "query": "technology evolution computing",
     "overview": "The evolution of computing and consumer technology — mainframes to mobile to AI.",
     "timeline": [
         {"date": "1971", "title": "Intel 4004", "description": "The first commercial microprocessor."},
         {"date": "1981", "title": "IBM PC", "description": "Personal computing goes mainstream."},
         {"date": "1995", "title": "Windows 95", "description": "The GUI era accelerates."},
         {"date": "2010", "title": "Mobile-first world", "description": "Smartphones surpass PC sales."},
     ]},
]


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def gdelt_search(query, start, end, max_records=40):
    """GDELT DOC 2.0 artlist search — free, no key. Returns normalized records.
    Retries once on 429 (GDELT rate-limits bursts)."""
    params = {
        "query": f'{query} sourcelang:eng',
        "mode": "artlist",
        "maxrecords": max_records,
        "format": "json",
        "startdatetime": start,
        "enddatetime": end,
    }
    r = requests.get(GDELT_DOC, params=params, timeout=30,
                     headers={"User-Agent": "RealityNews/1.0"})
    if r.status_code == 429:
        time.sleep(60)  # owner rule: 60s before retry (was 30s)
        r = requests.get(GDELT_DOC, params=params, timeout=30,
                         headers={"User-Agent": "RealityNews/1.0"})
    r.raise_for_status()
    data = r.json()
    out = []
    for a in data.get("articles", []):
        out.append({
            "title": a.get("title", "").strip(),
            "url": a.get("url"),
            "source": a.get("domain", "GDELT"),
            "date": a.get("seendate", ""),
            "image": a.get("socialimage") or None,
        })
    return out


def load_checkpoint():
    if os.path.exists(CHECKPOINT):
        with open(CHECKPOINT, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_checkpoint(cp):
    os.makedirs(os.path.dirname(CHECKPOINT), exist_ok=True)
    with open(CHECKPOINT, "w", encoding="utf-8") as f:
        json.dump(cp, f, indent=1)


def backfill_topic(topic, cp):
    """GDELT DOC: pull recent-window records for a topic (resumable)."""
    slug = topic["slug"]
    # GDELT DOC 2.0 search window: last 3 months (times are YYYYMMDDHHMMSS)
    from datetime import timedelta
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=90)
    try:
        # topic.get("query") fallback: random-topics payloads carry no "query"
        # field — the old topic["query"] raised KeyError 'query' for every
        # random topic, killing the whole GDELT backfill for them (Dec 20).
        recs = gdelt_search(topic.get("query") or topic["name"],
                            start.strftime("%Y%m%d%H%M%S"),
                            end.strftime("%Y%m%d%H%M%S"))
    except Exception as e:
        print(f"  ✗ GDELT {slug}: {e}")
        return cp
    records = []
    for r in recs:
        if not r["title"] or not r["url"]:
            continue
        records.append({
            "title": r["title"],
            "source": r["source"],
            "url": r["url"],
            "date": r["date"][:8] if r["date"] else "",
            "image": r["image"],
        })
    cp[slug] = {
        "last_run": _now(),
        "window": "90d",
        "records": len(records),
        "status": "done" if records else "no_records",
    }
    # Feature 10 — topic image (Wikimedia Commons, licence-checked, B2 upload)
    topic_image = None
    try:
        from live.image_fallback import find_commons_image, _category_query
        from storage.b2_client import B2Client
        b2 = B2Client(role="archive")
        if b2.available:
            tok = b2.download_authorization()
            res = find_commons_image(topic["query"] or topic["name"],
                                     fallback_query=_category_query(topic.get("type")))
            if res:
                data, ext, attribution, _ = res
                up = b2.upload_image(data, ext, f"image/{ext}")
                if up:
                    topic_image = {"url": b2.image_url(up["key"], tok),
                                   "key": up["key"], "attribution": attribution}
    except Exception as e:
        print(f"  ✗ topic image: {str(e)[:80]}")

    # Save topic file
    os.makedirs(os.path.join(ARCHIVE_DIR, "topics"), exist_ok=True)
    payload = {
        "slug": slug,
        "name": topic["name"],
        "overview": topic["overview"],
        "introduction": topic["overview"],
        "timeline": topic.get("timeline", []),
        "key_dates": [{"date": t["date"], "event": t["title"]} for t in topic.get("timeline", [])],
        "recent_articles": records[:25],
        "source": "GDELT DOC 2.0 + Reality News topic registry",
    }
    if topic_image:
        payload["image"] = topic_image["url"]
        payload["image_attribution"] = topic_image["attribution"]
    with open(os.path.join(ARCHIVE_DIR, "topics", f"{slug}.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print(f"  ✓ topic {slug}: {len(records)} recent records" + (", image attached" if topic_image else ""))
    return cp


# ---------------- Feature 11 — 100 random topics per run ----------------

RANDOM_TOPICS_PROMPT = """Generate {n} DISTINCT encyclopedia topics for a news history archive.
Mix of: {mix}.
Exclude these already-covered names: {existing_hint}.
Return STRICT JSON array only:
[{{"name": "...", "type": "country|word|person|event|organization|technology",
   "origin": "who/when/where this originated — founding or first recorded use (1-2 lines)",
   "overview": "2-3 sentence historical overview",
   "timeline": [{{"date": "YYYY or YYYY-MM", "title": "milestone", "description": "1-2 lines"}}]}}]"""

RANDOM_MIX_POOL = [
    "world countries", "famous inventions", "ancient civilizations", "scientific discoveries",
    "internet history", "major wars", "space missions", "famous organizations",
    "medical breakthroughs", "sports history", "technology companies", "famous leaders",
    "economic systems", "architectural wonders", "literature movements", "music history",
    "communication history", "transportation history", "famous treaties", "revolutionary movements",
]

# ---------------- Dec 21 owner spec: 700-word deep archive standard ----------------
# Every archive topic must carry AT LEAST 700 words and a BROAD timeline (15-25
# major events spanning the topic's full history). AI keys only — news-resource
# APIs are never used for archive repopulation.

TOPIC_DEEP_PROMPT = """You are the senior encyclopedia editor of Reality News Archive.
Write a deep, publication-quality encyclopedia record about: "{name}" (type: {ttype}).

STRICT RULES:
- Use only well-established historical facts. NO fabricated dates, quotes or statistics.
- If a detail is uncertain, qualify it plainly — never invent.
- LENGTH REQUIREMENT (mandatory): the complete record must be AT LEAST 700 words.
- TIMELINE REQUIREMENT (mandatory): 15-25 MAJOR events spanning the topic's ENTIRE
  history, earliest origin to the present. Each entry: {{"date": "YYYY or YYYY-MM",
  "title": "milestone", "description": "1-2 full sentences"}}.
{context_block}
Return STRICT JSON only (no markdown):
{{
 "overview": "2-3 sentence summary",
 "introduction": "2-3 paragraph readable historical introduction (250+ words)",
 "history": "detailed narrative history across eras with turning points (200+ words)",
 "significance": "why this topic matters today — legacy, impact, current relevance (100+ words)",
 "timeline": [15-25 events as specified above],
 "key_events": [{{"title": "...", "date": "...", "description": "2-3 sentences"}} — 5-8 items],
 "related_topics": ["3-6 closely related encyclopedia topics, by name"],
 "coverage_status": "complete|limited"
}}"""


def _count_topic_words(rec):
    """Word count across every text field of an archive topic record."""
    parts = [str(rec.get(k) or "") for k in
             ("overview", "introduction", "history", "significance")]
    tl = " ".join("%s %s %s" % (t.get("date", ""), t.get("title", ""),
                                t.get("description", ""))
                  for t in (rec.get("timeline") or []))
    ke = " ".join("%s %s %s" % (e.get("title", ""), e.get("date", ""),
                                e.get("description", ""))
                  for e in (rec.get("key_events") or []))
    return len(re.findall(r"\S+", " ".join(parts) + " " + tl + " " + ke))


def deep_enrich_topic(name, ttype, providers, context_text=None, canonical=None):
    """Generate a 700+ word encyclopedia record with a broad timeline.
    Round-robins ALL provided provider instances (keys staggered across the
    16-key pool); one expansion retry if the first round comes back thin.
    Returns the record dict or None (caller keeps thin payload -> 'pending')."""
    context_block = ""
    if context_text:
        # Dec 21 owner chain: Wikipedia/Wikidata/Dictionary context (up to 6k
        # chars) is placed in front of the AI so it synthesizes from free
        # knowledge + Tavily material, meeting the 700-word standard.
        context_block = ("\nRESEARCH MATERIAL (free knowledge sources + web research — "
                         "prefer well-established facts):\n" + context_text[:6000] + "\n")
    canonical_block = ""
    if canonical:
        # Dec 23 fix (owner bug: 'fall of dakha' typo produced a Damascus record
        # because unrelated research material leaked in). The query resolves to
        # a canonical Wikipedia subject — the WHOLE record must be about it.
        canonical_block = (
            f"\nSUBJECT RULE (CRITICAL): the user query \"{name}\" resolves to the "
            f"established historical subject \"{canonical}\". Build the ENTIRE record "
            f"about \"{canonical}\" ONLY. Any research material about a different "
            f"subject must be IGNORED completely.\n")
    prompt = TOPIC_DEEP_PROMPT.format(name=name, ttype=(ttype or "topic"),
                                      context_block=canonical_block + context_block)
    note = ""
    first_call = True
    for round_no in range(2):
        for p in providers:
            if not first_call:
                # Owner rule (Dec 22): every provider call >=60s after the last
                time.sleep(60)
            first_call = False
            try:
                content = p._call(prompt + note, max_tokens=4000, temperature=0.35)
                content = re.sub(r"```(json)?", "", content).strip()
                m = re.search(r"\{.*\}", content, re.DOTALL)
                if not m:
                    continue
                rec = json.loads(m.group(0))
                words = _count_topic_words(rec)
                if words >= 700:
                    rec["word_count"] = words
                    rec["timeline_events"] = len(rec.get("timeline") or [])
                    rec["research_status"] = "complete"
                    return rec
                if words >= 550 and round_no == 1:
                    rec["word_count"] = words
                    rec["timeline_events"] = len(rec.get("timeline") or [])
                    rec["research_status"] = "limited"
                    return rec
                if round_no == 0:
                    note = ("\n\nIMPORTANT: your previous record was only ~%d words with %d "
                            "timeline events — REJECTED. Rewrite with AT LEAST 700 words total "
                            "(introduction 250+, history 200+, significance 100+) and 15-25 "
                            "timeline events covering the FULL history."
                            % (words, len(rec.get("timeline") or [])))
                    break  # next round with expansion note
            except Exception:
                continue
    return None


def build_provider_sets(n_workers):
    """Dec 23 owner rule: ARCHIVE ka sara kaam GEMINI keys pe (8 keys).
    (Groq/OpenRouter keys sirf news history-selection step ke liye hain —
    live/news_history_feed.py). Each worker's key_idx staggered so all 8
    Gemini keys share the load."""
    from ai.processor import GeminiProvider
    sets = []
    for w in range(max(1, n_workers)):
        trio = []
        try:
            p = GeminiProvider()
        except Exception:
            p = None
        if p and p.available and p.keys:
            p.key_idx = w % len(p.keys)
            trio.append(p)
        if trio:
            sets.append(trio)
    return sets


def _slugify(name):
    import re
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60]


def image_backfill_pass(fs, force=False, max_topics=None):
    """Dec 23 owner spec: EVERY archive topic carries an image.
    Walks all data/archive/topics/*.json; for each topic missing an image
    (or ALL topics when force=True — e.g. after a bucket purge) fetches a
    licence-checked Wikimedia Commons image, uploads it to the ARCHIVE bucket
    and stamps image + attribution on the local file AND the Firestore doc."""
    from live.image_fallback import find_commons_image, _category_query
    from storage.b2_client import B2Client

    tdir = os.path.join(ARCHIVE_DIR, "topics")
    os.makedirs(tdir, exist_ok=True)
    b2 = B2Client(role="archive")
    if not b2.available:
        print("  x image backfill: archive B2 not configured — skipped")
        return 0
    tok = b2.download_authorization()

    targets, scanned = [], 0
    for fn in sorted(os.listdir(tdir)):
        if not fn.endswith(".json"):
            continue
        try:
            tp = json.load(open(os.path.join(tdir, fn), encoding="utf-8"))
        except Exception:
            continue
        scanned += 1
        if force or not tp.get("image") or not str(tp.get("image")).startswith("http"):
            targets.append((fn, tp))
    if max_topics:
        targets = targets[:max_topics]
    if not targets:
        print(f"  OK image backfill: all {scanned} topics already carry images")
        return 0
    print(f"\n[Images] attaching images to {len(targets)} of {scanned} topics...")

    done, failed = 0, 0
    for i, (fn, tp) in enumerate(targets, 1):
        slug = tp.get("slug") or fn[:-5]
        name = tp.get("name") or slug
        try:
            res = find_commons_image(name, fallback_query=_category_query(tp.get("category") or tp.get("type")))
            if not res:
                failed += 1
                print(f"    - {i}/{len(targets)} {name[:50]}: no Commons result")
                time.sleep(1)
                continue
            data, ext, attribution, _ = res
            up = b2.upload_image(data, ext, f"image/{ext}")
            if not up:
                failed += 1
                continue
            tp["image"] = b2.image_url(up["key"], tok)
            tp["image_key"] = up["key"]
            tp["image_attribution"] = attribution
            with open(os.path.join(tdir, fn), "w", encoding="utf-8") as f:
                json.dump(tp, f, ensure_ascii=False, indent=1)
            if fs.available:
                fs.write_archive_doc("topic", slug, tp)
            done += 1
            if i % 20 == 0 or i == len(targets):
                print(f"    ... {i}/{len(targets)} done ({done} attached, {failed} failed)")
        except Exception as e:
            failed += 1
            print(f"    x {name[:50]}: {str(e)[:80]}")
        time.sleep(1)  # Commons API courtesy
    print(f"  OK image backfill complete: {done} attached, {failed} failed")
    return done


def _topic_year_tags(tp):
    """Dec 23 owner spec: EVERY topic gets year + decade tags so year/decade
    pages can build real records. Years are mined from event_date, the
    timeline entry dates and key_dates (4-digit years, 1500-2100)."""
    import re as _re
    years = set()
    for src in ([tp.get("event_date")] +
                [t.get("date", "") for t in (tp.get("timeline") or [])] +
                [k.get("date", "") for k in (tp.get("key_dates") or [])] +
                [d.get("date", "") for d in (tp.get("key_dates") or [])] +
                [str(tp.get("event_date") or "")]):
        if not src:
            continue
        for m in _re.finditer(r"\b(1[5-9]\d{2}|20[0-9]\d|2100)\b", str(src)):
            years.add(int(m.group(1)))
    if not years and tp.get("origin") == "news-selection":
        # news stubs without a mined year get the current year (enrichment
        # will fill the timeline and re-tag on the next publish pass)
        years.add(datetime.now().year)
    decades = sorted({(y // 10) * 10 for y in years})
    return sorted(years), [f"{d}s" for d in decades]


def random_topics_pass(fs, count=20, b2=None):
    """Feature 11 — discover NEW random topics with full detail + images.
    User keyword queue is processed separately BEFORE this (never mixed)."""
    import random
    import re as _re
    print(f"\n[Random Topics] generating {count} new archive topics (AI + images)...")
    try:
        from ai.processor import _is_english
        from live.image_fallback import find_commons_image, _category_query
        from storage.b2_client import B2Client
        from search.knowledge import knowledge_fetch
        if b2 is None:
            b2 = B2Client(role="archive")
    except Exception as e:
        print(f"  ✗ random topics setup failed: {e}")
        return []

    # Dec 23 owner rule: random topics are archive work -> GEMINI keys only
    # (rotation across all 8 Gemini keys).
    from ai.processor import GeminiProvider
    providers = [p for p in (GeminiProvider(),) if p.available]
    if not providers:
        print("  ✗ no AI providers — random topics skipped")
        return []
    prov_idx = {"i": 0}

    def next_provider():
        p = providers[prov_idx["i"] % len(providers)]
        prov_idx["i"] += 1
        return p

    def parse_repair(content):
        """Parse AI JSON; if truncated, repair by trimming to last complete object."""
        import re as _re
        content = _re.sub(r"```(json)?", "", content).strip()
        m = _re.search(r"\[.*\]", content, _re.DOTALL)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
        # repair: cut to last complete object and close the array
        m = _re.search(r"\[.*", content, _re.DOTALL)
        if m:
            frag = m.group(0)
            last = frag.rfind("}")
            if last > 0:
                try:
                    return json.loads(frag[:last + 1] + "]")
                except Exception:
                    return None
        return None

    # existing slugs (never duplicate)
    existing = set()
    tdir = os.path.join(ARCHIVE_DIR, "topics")
    os.makedirs(tdir, exist_ok=True)
    for fn in os.listdir(tdir):
        if fn.endswith(".json"):
            existing.add(fn[:-5])
    existing.update(t.get("slug") for t in TOPIC_REGISTRY)
    existing.update(load_checkpoint().keys())

    # backfill: topics created earlier WITHOUT an image (e.g. created on a
    # network where Commons was blocked) get an image on subsequent runs
    try:
        import json as _json
        tok0 = b2.download_authorization() if b2.available else None
        if tok0:
            patched = 0
            for fn in os.listdir(tdir):
                if patched >= 5:
                    break
                if not fn.endswith(".json"):
                    continue
                try:
                    tp = _json.load(open(os.path.join(tdir, fn), encoding="utf-8"))
                except Exception:
                    continue
                if tp.get("image"):
                    continue
                res = find_commons_image(tp.get("name") or fn[:-5],
                                         fallback_query=_category_query(tp.get("type")))
                if res:
                    data, ext, attribution, _ = res
                    up = b2.upload_image(data, ext, f"image/{ext}")
                    if up:
                        tp["image"] = b2.image_url(up["key"], tok0)
                        tp["image_attribution"] = attribution
                        _json.dump(tp, open(os.path.join(tdir, fn), "w", encoding="utf-8"),
                                   ensure_ascii=False, indent=1)
                        fs.write_archive_doc("topic", tp.get("slug", fn[:-5]),
                                             {"slug": tp.get("slug"), "image": tp["image"],
                                              "image_attribution": attribution})
                        patched += 1
            if patched:
                print(f"  ✓ topic images backfilled: {patched}")
    except Exception as e:
        print(f"  ✗ image backfill: {str(e)[:80]}")

    made = []
    attempts = 0
    max_attempts = 80
    per_call = 3  # small JSON = reliable parse, fits token budget
    cooldown_hits = 0

    def _report_random_progress(detail):
        """Live phase report -> meta/pipeline_status (owner Live Monitor).
        Fire-and-forget: monitoring must NEVER break the archive pipeline."""
        try:
            fs.write_pipeline_status({
                "phase": 8, "phase_name": "Random Topics (archive)",
                "phase_detail": str(detail)[:160],
                "phase_updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "run_kind": "archive",
            })
        except Exception:
            pass

    _report_random_progress(f"0/{count} topics — engine started")
    while len(made) < count and attempts < max_attempts:
        attempts += 1
        prov = next_provider()
        mix = ", ".join(random.sample(RANDOM_MIX_POOL, 3))
        hint = ", ".join(random.sample(sorted(existing), 12)) if len(existing) > 12 else "various"
        try:
            content = prov._call(RANDOM_TOPICS_PROMPT.format(
                n=per_call, mix=mix, existing_hint=hint[:400]), max_tokens=3000, temperature=0.8)
        except Exception as e:
            cooldown_hits += 1
            if cooldown_hits % 6 == 1:
                print(f"  … batch {attempts}: {prov.name} rate-limited ({str(e)[:40]}) — rotating provider")
                _report_random_progress(f"batch {attempts}: {prov.name} rate-limited — rotating")
            time.sleep(5)  # provider rotation handles quota; short pause only
            continue
        items = parse_repair(content)
        if not items:
            print(f"  ✗ batch {attempts}: unparseable JSON even after repair ({prov.name})")
            time.sleep(5)
            continue
        fresh = 0
        for it in items:
            if len(made) >= count:
                break
            name = (it.get("name") or "").strip()
            if not name or not _is_english(name):
                continue
            slug = _slugify(name)
            if not slug or slug in existing:
                continue
            existing.add(slug)
            # Dec 21 owner chain: FREE knowledge FIRST (Wikipedia/Wikidata/
            # Dictionary) -> then AI synthesizes the 700-word record from it.
            kb = knowledge_fetch(name)
            rec = deep_enrich_topic(name, it.get("type"), providers,
                                    context_text=kb.get("block") or None)
            tl_src = (rec or {}).get("timeline") or it.get("timeline") or []
            payload = {
                "slug": slug,
                "name": name,
                "type": (it.get("type") or "topic"),
                "origin": (it.get("origin") or "").strip(),
                "overview": (rec or {}).get("overview") or (it.get("overview") or "").strip(),
                "introduction": (rec or {}).get("introduction") or (it.get("overview") or "").strip(),
                "history": (rec or {}).get("history", ""),
                "significance": (rec or {}).get("significance", ""),
                "timeline": [{"date": t.get("date", ""), "title": t.get("title", ""),
                              "description": t.get("description", "")} for t in tl_src],
                "key_dates": [{"date": t.get("date", ""), "event": t.get("title", "")} for t in tl_src],
                "key_events": (rec or {}).get("key_events", []),
                "related_topics": (rec or {}).get("related_topics", []),
                "word_count": (rec or {}).get("word_count") or 0,
                "research_status": (rec or {}).get("research_status", "pending"),
                "recent_articles": [],
                "source": "AI discovery engine (random topics pass — deep 700-word enrichment)"
                          if rec else "AI discovery engine (random topics pass)",
            }
            if kb.get("found"):
                payload["knowledge_sources"] = kb.get("urls", [])
                payload["attribution"] = "Contains content synthesized with knowledge from Wikipedia/Wikidata — CC BY-SA"
            if not payload["word_count"]:
                payload["word_count"] = _count_topic_words(payload)
            # Feature 10 — image for every archive topic (archive bucket)
            try:
                res = find_commons_image(name, fallback_query=_category_query(it.get("type")))
                if res and b2.available:
                    data, ext, attribution, _ = res
                    tok = b2.download_authorization()
                    up = b2.upload_image(data, ext, f"image/{ext}")
                    if up:
                        payload["image"] = b2.image_url(up["key"], tok)
                        payload["image_attribution"] = attribution
            except Exception:
                pass
            with open(os.path.join(tdir, f"{slug}.json"), "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=1)
            made.append({"slug": slug, "name": name, "overview": payload["overview"],
                         "type": payload["type"], "payload": payload})
            fresh += 1
        print(f"  ✓ batch {attempts} ({prov.name}): +{fresh} topics (total {len(made)}/{count})")
        _report_random_progress(f"{len(made)}/{count} topics (batch {attempts}, {prov.name})")
        if len(made) < count:
            time.sleep(60)  # per-key rule: 60s between every AI request (was 30s)
    print(f"  ✓ random topics created: {len(made)}")
    _report_random_progress(f"{len(made)}/{count} topics — pass complete, writing to Firestore")
    # Firestore: each as archive doc (FULL payload — deep fields included)
    for t in made:
        try:
            fs.write_archive_doc("topics", t["slug"],
                                 t.get("payload") or {"slug": t["slug"], "name": t["name"],
                                                      "overview": t["overview"], "random_topic": True})
        except Exception:
            pass
    return made


def reupdate_existing_topics(fs, count=40, n_workers=4):
    """Dec 21 owner spec: bring EVERY existing archive topic up to the 700-word
    deep standard (broader timelines, history + significance). Thinnest topics
    first; a bounded batch per run so 16 AI keys handle it without rate-limit
    storms. Registry topics without a local file get a base file created so
    they are enriched too. Preserves image / attribution / recent_articles.
    Chain per owner: free knowledge (Wikipedia/Wikidata) FIRST, then AI."""
    from concurrent.futures import ThreadPoolExecutor
    from search.knowledge import knowledge_fetch
    tdir = os.path.join(ARCHIVE_DIR, "topics")
    os.makedirs(tdir, exist_ok=True)

    # registry topics without a file -> create base records so they queue up
    for t in TOPIC_REGISTRY:
        fp = os.path.join(tdir, t["slug"] + ".json")
        if not os.path.exists(fp):
            base = {"slug": t["slug"], "name": t["name"], "type": "topic",
                    "overview": t.get("overview", ""),
                    "introduction": t.get("overview", ""),
                    "timeline": t.get("timeline", []),
                    "key_dates": [{"date": e.get("date", ""), "event": e.get("title", "")}
                                  for e in t.get("timeline", [])],
                    "source": "Reality News topic registry"}
            json.dump(base, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    candidates = []
    for fn in os.listdir(tdir):
        if not fn.endswith(".json"):
            continue
        try:
            tp = json.load(open(os.path.join(tdir, fn), encoding="utf-8"))
        except Exception:
            continue
        w = _count_topic_words(tp)
        if w >= 700 and tp.get("history") and (tp.get("timeline") or []):
            continue  # already at the deep standard
        candidates.append((w, fn, tp))
    candidates.sort(key=lambda x: x[0])  # thinnest first
    batch = candidates[:count]
    if not batch:
        print("  ✓ all existing topics already meet the 700-word standard")
        return 0
    print(f"\n[Re-Update] {len(batch)} of {len(candidates)} thin topics -> 700-word "
          f"deep standard ({n_workers} workers, all AI keys)")

    provider_sets = build_provider_sets(n_workers)
    if not provider_sets:
        print("  ✗ no AI providers — re-update skipped")
        return 0

    done = {"n": 0}
    lock = __import__("threading").Lock()

    def _report(detail):
        try:
            fs.write_pipeline_status({
                "phase": 7, "phase_name": "Topic Re-Update (archive)",
                "phase_detail": str(detail)[:160],
                "phase_updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "run_kind": "archive",
            })
        except Exception:
            pass

    def _work(item):
        w, fn, tp = item
        slug = tp.get("slug") or fn[:-5]
        try:
            kb = knowledge_fetch(tp.get("name") or slug)  # free sources first
            rec = deep_enrich_topic(tp.get("name") or slug, tp.get("type"),
                                    provider_sets[w % len(provider_sets)],
                                    context_text=kb.get("block") or None)
        except Exception:
            rec, kb = None, {"found": False}
        if not rec:
            return False
        merged = dict(tp)
        merged.update({
            "overview": rec.get("overview") or tp.get("overview", ""),
            "introduction": rec.get("introduction") or tp.get("introduction", ""),
            "history": rec.get("history", ""),
            "significance": rec.get("significance", ""),
            "timeline": [{"date": t.get("date", ""), "title": t.get("title", ""),
                          "description": t.get("description", "")}
                         for t in (rec.get("timeline") or tp.get("timeline") or [])],
            "key_dates": [{"date": t.get("date", ""), "event": t.get("title", "")}
                          for t in (rec.get("timeline") or tp.get("timeline") or [])],
            "key_events": rec.get("key_events") or tp.get("key_events", []),
            "related_topics": rec.get("related_topics") or tp.get("related_topics", []),
            "word_count": rec.get("word_count", 0),
            "timeline_events": rec.get("timeline_events", len(rec.get("timeline") or [])),
            "research_status": rec.get("research_status", "complete"),
            "updated_at": _now(),
            "source": tp.get("source") or "Reality News Archive — deep enrichment",
        })
        # never lose existing rich assets
        for k in ("image", "image_attribution", "recent_articles", "requested_keyword"):
            if tp.get(k):
                merged[k] = tp[k]
        if kb.get("found"):
            merged["knowledge_sources"] = kb.get("urls", [])
            merged["attribution"] = "Contains content synthesized with knowledge from Wikipedia/Wikidata — CC BY-SA"
        try:
            with open(os.path.join(tdir, fn), "w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=1)
            fs.write_archive_doc("topic" if not merged.get("random_topic") else "topics",
                                 slug, merged)
        except Exception:
            pass
        with lock:
            done["n"] += 1
            if done["n"] % 5 == 0 or done["n"] == len(batch):
                print(f"  ✓ re-enriched {done['n']}/{len(batch)} (latest: {slug} — "
                      f"{merged.get('word_count')} words, {merged.get('timeline_events')} timeline events)")
                _report(f"{done['n']}/{len(batch)} topics re-enriched")
        return True

    with ThreadPoolExecutor(max_workers=min(n_workers, len(provider_sets))) as ex:
        list(ex.map(_work, [(i, fn, tp) for i, (w, fn, tp) in enumerate(batch)]))
    print(f"  ✓ re-update pass complete: {done['n']}/{len(batch)} topics upgraded")
    return done["n"]


def process_keyword_queue(fs, max_keywords=3):
    """Blueprint Section 14: hourly keyword queue processing.
    Batch snapshot -> research -> build topic records -> publish -> clear ONLY
    the processed snapshot entries (new entries submitted mid-run are preserved)."""
    import hashlib
    from search.web_research import ResearchManager
    from ai.processor import GeminiProvider  # Dec 23: archive work = Gemini keys only

    if not fs.available:
        print("  keyword queue: Firestore not configured — skipped")
        return 0

    pending = fs.db.collection("archive_search_queue").where("status", "==", "pending").limit(max_keywords).get()
    if not pending:
        print("  keyword queue: empty")
        return 0

    batch_id = "batch_" + time.strftime("%Y%m%d%H%M%S")
    snapshot = [(d.id, d.to_dict()) for d in pending]
    print(f"  keyword queue: processing batch {batch_id} ({len(snapshot)} keywords)")

    providers = [p for p in (GeminiProvider(),) if p.available]
    research = ResearchManager()
    processed_ids = []

    for doc_id, data in snapshot:
        keyword = (data.get("keyword") or "").strip()
        if not keyword:
            processed_ids.append(doc_id)
            continue
        try:
            # 1) FREE knowledge sources FIRST (owner chain: Wikipedia/Wikidata/
            #    Dictionary) — no quota, instant, well-established facts
            from search.knowledge import knowledge_fetch
            kb = knowledge_fetch(keyword)
            context_text = kb.get("block") or ""
            # Dec 23 fix: canonical subject (e.g. 'fall of dakha' -> 'Pakistani
            # Instrument of Surrender') — anchors the AI AND the dedupe slug so
            # misspellings/variants merge into one record instead of drifting.
            canonical = kb.get("title") or None
            # 2) Tavily web research SECOND (quota-backed, adds current context)
            res = research.research(f"history of {keyword}", priority=4, max_sources=3,
                                    advanced=False, extract=False)
            sources_text = "\n".join(f"- [{s['domain']}] {s['title']}: {s['content'][:400]}"
                                     for s in res.get("sources", []))
            if sources_text:
                context_text = (context_text + "\n\nWeb research:\n" + sources_text).strip()
            # 3) AI synthesizes the 700-word record with all knowledge in front
            rec = deep_enrich_topic(keyword, "topic", providers, context_text=context_text or None,
                                    canonical=canonical)
            if not rec:
                fs.db.collection("archive_search_queue").document(doc_id).update(
                    {"attempts": (data.get("attempts") or 0) + 1, "last_error": "ai-failed"})
                continue
            # slug: canonical title first (variants dedupe), raw keyword fallback
            slug_basis = (canonical or keyword).lower()
            slug = "user-" + hashlib.sha1(slug_basis.encode()).hexdigest()[:10]
            kw_list = [keyword.lower()] + ([canonical.lower()] if canonical and canonical.lower() != keyword.lower() else [])
            tl_src = rec.get("timeline") or []
            record = {
                "slug": slug, "name": rec.get("name", keyword)[:120],
                "overview": rec.get("overview", ""),
                "introduction": rec.get("introduction", ""),
                "history": rec.get("history", ""),
                "significance": rec.get("significance", ""),
                "key_dates": rec.get("important_dates", [{"date": t.get("date", ""), "event": t.get("title", "")} for t in tl_src]),
                "timeline": [{"date": t.get("date", ""), "title": t.get("title", ""), "description": t.get("description", "")} for t in tl_src],
                "key_events": rec.get("key_events", []),
                "related_topics": rec.get("related_topics", []),
                "word_count": rec.get("word_count", 0),
                "timeline_events": rec.get("timeline_events", len(tl_src)),
                "related_events": rec.get("key_events", []),
                "recent_articles": [], "keywords": kw_list,
                "sources": [s["url"] for s in res.get("sources", [])] + (kb.get("urls") or []),
                "attribution": ("Contains content synthesized with knowledge from Wikipedia/Wikidata — CC BY-SA"
                                if kb.get("found") else ""),
                "source": "Reality News Research Engine (Wikipedia/Wikidata + Tavily/Firecrawl + AI)",
                "research_status": rec.get("research_status", "complete"),
                "requested_keyword": keyword,
                "created_at": _now(), "updated_at": _now(),
            }
            # local + Firestore
            os.makedirs(os.path.join(ARCHIVE_DIR, "topics"), exist_ok=True)
            with open(os.path.join(ARCHIVE_DIR, "topics", f"{slug}.json"), "w", encoding="utf-8") as f:
                json.dump(record, f, ensure_ascii=False, indent=1)
            fs.write_archive_doc("topic", slug, record)
            # NOTE: synthetic per-topic "event" docs removed (owner: they looked like
            # duplicate topics in Firestore) — events only from real multi-source clusters
            processed_ids.append(doc_id)
            print(f"  ✓ keyword processed: '{keyword}' -> {slug}")
        except Exception as e:
            fs.db.collection("archive_search_queue").document(doc_id).update(
                {"attempts": (data.get("attempts") or 0) + 1, "last_error": str(e)[:150]})
            print(f"  ✗ keyword failed: '{keyword}': {str(e)[:80]}")

    # clear ONLY processed snapshot docs — new entries submitted mid-run survive (14.5)
    for doc_id in processed_ids:
        try:
            fs.db.collection("archive_search_queue").document(doc_id).delete()
        except Exception:
            pass
    return len(processed_ids)


def import_news_candidates(fs, max_items=12):
    """Dec 23 archive-only redesign: import stories selected by the news
    feeder (live/news_history_feed.py) from the `archive_news_queue` collection
    as THIN topic stubs. The Re-Update pass (thinnest-first) enriches them to
    the 700-word deep standard in the SAME run with GEMINI keys.
    Processed docs are deleted so a story is never imported twice."""
    import hashlib
    if not fs.available:
        print("  news candidates: Firestore not configured — skipped")
        return 0
    try:
        pending = fs.db.collection("archive_news_queue").where(
            "status", "==", "pending").limit(max_items).get()
    except Exception as e:
        print(f"  ✗ news candidates read failed: {str(e)[:120]}")
        return 0
    pending = list(pending)
    if not pending:
        print("  news candidates: none pending")
        return 0
    print(f"  [News -> History] importing {len(pending)} selected stories as archive stubs")
    tdir = os.path.join(ARCHIVE_DIR, "topics")
    os.makedirs(tdir, exist_ok=True)
    done_ids = []
    for d in pending:
        data = d.to_dict() or {}
        title = (data.get("title") or "").strip()
        if not title:
            done_ids.append(d.id)
            continue
        try:
            slug = _slugify(title) or ("news-" + hashlib.sha1(title.lower().encode()).hexdigest()[:10])
            fp = os.path.join(tdir, slug + ".json")
            if os.path.exists(fp):
                done_ids.append(d.id)  # already in the archive (dedupe)
                print(f"    - skip (exists): {title[:60]}")
                continue
            why = (data.get("why") or "").strip()
            stub = {
                "slug": slug, "name": title[:120], "type": "topic",
                "overview": why or "Historical record generated from today's news — enrichment pending.",
                "introduction": why or "Historical record generated from today's news — enrichment pending.",
                "origin": "news-selection",
                "category": (data.get("category") or "war-politics"),
                "event_date": data.get("event_date", ""),
                "source_headlines": data.get("source_headlines", [])[:5],
                "timeline": [], "key_dates": [], "key_events": [],
                "related_topics": [], "sources": [],
                "source": "Reality News history selection (from today's news)",
                "research_status": "pending",
                "requested_keyword": title.lower(),
                "created_at": _now(), "updated_at": _now(),
            }
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(stub, f, ensure_ascii=False, indent=1)
            fs.write_archive_doc("topic", slug, stub)
            done_ids.append(d.id)
            print(f"    + stub created: {title[:60]} -> {slug}")
        except Exception as e:
            print(f"    x import failed ({title[:40]}): {str(e)[:100]}")
    for doc_id in done_ids:
        try:
            fs.db.collection("archive_news_queue").document(doc_id).delete()
        except Exception:
            pass
    return len(done_ids)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topics", help="comma-separated slugs (default: all)")
    ap.add_argument("--skip-gdelt", action="store_true", help="skip GDELT backfill (queue processing only)")
    ap.add_argument("--skip-random", action="store_true", help="skip random-topics pass")
    ap.add_argument("--skip-reupdate", action="store_true", help="skip 700-word re-update pass")
    ap.add_argument("--random-count", type=int, default=50,
                    help="new random topics per run (Dec 22 owner spec: 20)")
    ap.add_argument("--reupdate-count", type=int, default=40,
                    help="how many thin topics to re-enrich per run (default: 40)")
    ap.add_argument("--reupdate-workers", type=int, default=4,
                    help="parallel re-update workers (default: 4; raise for mass backfills)")
    ap.add_argument("--clear-buckets", action="store_true",
                    help="ONE-OFF owner order: purge BOTH B2 buckets (news + archive) before anything else")
    ap.add_argument("--image-force", action="store_true",
                    help="re-fetch images for ALL topics (after a bucket purge), not just imageless ones")
    args = ap.parse_args()

    print("=" * 60)
    print("REALITY NEWS — Archive Discovery v9.0 (GDELT + Research Engine)")
    print("=" * 60)

    from firebase.firestore_client import FirestoreWriter
    fs = FirestoreWriter()

    # Dec 23 owner ORDER (--clear-buckets): purge BOTH B2 buckets first.
    # ONE-OFF manual operation via workflow_dispatch — scheduled runs never
    # pass this flag. After a purge, --image-force re-images every topic.
    if args.clear_buckets:
        print("\n[!] OWNER ORDER: clearing BOTH B2 buckets (news + archive)...")
        try:
            from storage.b2_client import B2Client
            n1 = B2Client(role="news").purge_bucket()
            print(f"  news bucket: deleted={n1.get('deleted', 0)} {n1.get('error', '')}")
            n2 = B2Client(role="archive").purge_bucket()
            print(f"  archive bucket: deleted={n2.get('deleted', 0)} {n2.get('error', '')}")
        except Exception as e:
            print(f"  ✗ bucket purge failed: {str(e)[:140]}")

    # hourly keyword queue processing FIRST (blueprint 14.4)
    try:
        process_keyword_queue(fs)
    except Exception as e:
        print(f"  ✗ keyword queue: {str(e)[:120]}")

    # Dec 23 archive-only redesign: import today's historically-significant
    # news (selected by the feeder via Groq/OpenRouter) as thin stubs BEFORE
    # the re-update pass so they are enriched thinnest-first in this same run.
    try:
        import_news_candidates(fs)
    except Exception as e:
        print(f"  ✗ news candidates import: {str(e)[:120]}")

    # Dec 21 owner spec — priority order: (1) re-update EXISTING topics to the
    # 700-word deep standard, (2) then 50 fresh random topics per run.
    reupdated = 0
    if not args.skip_reupdate:
        try:
            reupdated = reupdate_existing_topics(fs, count=args.reupdate_count,
                                                 n_workers=args.reupdate_workers)
        except Exception as e:
            print(f"  ✗ re-update: {str(e)[:120]}")

    # Feature 11 — 20 random topics per run (Dec 22 owner spec: 50 -> 20 so the
    # re-update pass gets the bulk of the 6-hour window for 700-word upgrades)
    random_topics = []
    if not args.skip_random:
        try:
            random_topics = random_topics_pass(fs, count=args.random_count)
        except Exception as e:
            print(f"  ✗ random topics: {str(e)[:120]}")

    topics = list(TOPIC_REGISTRY) + random_topics
    if args.topics:
        slugs = set(args.topics.split(","))
        topics = [t for t in topics if t["slug"] in slugs]

    cp = load_checkpoint()
    events = []

    # Dec 23 owner spec: EVERY topic carries an image. After GDELT/random
    # created anything new, backfill missing images (force re-fetches ALL
    # after a bucket purge). Runs before the index/tagging publish pass.
    try:
        image_backfill_pass(fs, force=args.image_force or args.clear_buckets)
    except Exception as e:
        print(f"  ✗ image backfill: {str(e)[:140]}")

    if not args.skip_gdelt:
        for i, topic in enumerate(topics, 1):
            print(f"\n[{i}/{len(topics)}] Topic: {topic['name']}")
            cp = backfill_topic(topic, cp)
            save_checkpoint(cp)
            sleep_s = 60  # GDELT burst rate-limit — 60s gap between topic requests (was 30s)
            # synthetic event record from latest timeline entry + recent articles
            recent = cp.get(topic["slug"], {}).get("records", 0)
            events.append({
                "slug": topic["slug"],
                "title": topic["name"],
                "date": topic.get("timeline", [{}])[-1].get("date", ""),
                "description": topic["overview"],
                "source": "GDELT DOC 2.0 / Reality News topic registry",
                "records": recent,
            })
            time.sleep(sleep_s)  # rate-limit courtesy

    # Event pages: write each topic as an event file too (fallback to registry if GDELT failed)
    # Index accumulation fix (Dec 20): the old code built the index from ONLY
    # this run's topics (registry + fresh randoms ~37) and OVERWROTE the
    # Firestore index doc — hundreds of previously published topics vanished
    # from the searchable index every run (owner saw "<100 records for weeks").
    # Now: merge registry + this run + ALL accumulated data/archive/topics/*.json
    # files (committed by the backup step each run), deduped by slug.
    acc_slugs = {t["slug"] for t in topics}
    index_topics = list(topics)
    all_topics_dir = os.path.join(ARCHIVE_DIR, "topics")
    if os.path.isdir(all_topics_dir):
        for fn in sorted(os.listdir(all_topics_dir)):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(all_topics_dir, fn), "r", encoding="utf-8") as f:
                    acc_data = json.load(f)
                acc_slug = acc_data.get("slug") or fn[:-5]
                if acc_slug in acc_slugs:
                    continue
                acc_slugs.add(acc_slug)
                index_topics.append({"slug": acc_slug,
                                     "name": acc_data.get("name", acc_slug),
                                     "overview": acc_data.get("overview", ""),
                                     "timeline": acc_data.get("timeline", [])})
            except Exception:
                continue
    print(f"\n[index] accumulated topics for index: {len(index_topics)} "
          f"(registry+run: {len(topics)}, restored from files: {len(index_topics) - len(topics)})")

    os.makedirs(os.path.join(ARCHIVE_DIR, "events"), exist_ok=True)
    # Dec 23: year/decade tag map for the extended index (1700 -> 2026)
    tag_years, tag_decades = {}, {}
    for topic in index_topics:
        tpath = os.path.join(ARCHIVE_DIR, "topics", f"{topic['slug']}.json")
        if os.path.exists(tpath):
            with open(tpath, "r", encoding="utf-8") as f:
                tdata = json.load(f)
            source = tdata.get("source", "")
            # Dec 23 owner spec: stamp year + decade tags on EVERY topic doc
            # (Firestore + local) so year/decade pages build real records
            yrs, decs = _topic_year_tags(tdata)
            if yrs != tdata.get("years") or decs != tdata.get("decades"):
                tdata["years"], tdata["decades"] = yrs, decs
                try:
                    with open(tpath, "w", encoding="utf-8") as f:
                        json.dump(tdata, f, ensure_ascii=False, indent=1)
                except Exception:
                    pass
            for y in yrs:
                tag_years.setdefault(y, []).append(topic["slug"])
            for dc in decs:
                tag_decades.setdefault(dc, []).append(topic["slug"])
            timeline = tdata.get("timeline", [])
        else:
            timeline = topic.get("timeline", [])
            source = "Reality News topic registry"
            tdata = None
        event_payload = {
            "slug": topic["slug"],
            "title": topic["name"],
            "date": topic.get("timeline", [{}])[-1].get("date", ""),
            "location": "Global",
            "description": topic["overview"],
            "timeline": timeline,
            "source": source,
            "related": [],
        }
        with open(os.path.join(ARCHIVE_DIR, "events", f"{topic['slug']}.json"), "w", encoding="utf-8") as f:
            json.dump(event_payload, f, ensure_ascii=False, indent=1)
        # Firestore: topic doc only (synthetic event docs removed — owner decision)
        if tdata:
            fs.write_archive_doc("topic", topic["slug"], tdata)

    # Archive index
    # Dec 23 owner spec: FULL range — decades from the 1700s, years from 1700,
    # both ending at the current year, with REAL record counts from topic tags
    current_year = datetime.now().year
    decade_overviews = {
        "2020s": "Pandemic recovery, AI revolution, climate action and shifting geopolitics.",
        "2010s": "Smartphone era, social media dominance, rise of streaming and data-driven politics.",
        "2000s": "Internet mainstreaming, war on terror, global financial crisis.",
        "1990s": "Post-Cold War order, world wide web, globalization acceleration.",
        "1980s": "Cold War endgame, computing revolution, economic liberalization.",
        "1970s": "Oil crises, détente, and the personal computer's birth.",
        "1960s": "Space race, decolonization, counterculture and the Cold War's peak.",
        "1950s": "Post-war reconstruction, Korean War, television and the nuclear age.",
        "1940s": "World War II, partition of India, founding of the United Nations.",
        "1930s": "Great Depression, rise of totalitarianism, run-up to WWII.",
        "1920s": "Roaring Twenties, League of Nations, radio and cinema boom.",
        "1910s": "World War I, Russian Revolution, collapse of old empires.",
        "1900s": "Industrial age at its peak, early flight, Boxer Rebellion.",
        "1800s": "Industrial revolution spreads, colonial expansion, printing press era.",
        "1700s": "Enlightenment, American and French revolutions, steam engine.",
    }
    years = [{"year": y, "records": len(tag_years.get(y, []))}
             for y in range(1700, current_year + 1)]
    decades = []
    for d in range(1700, current_year + 1, 10):
        dlabel = f"{d}s"
        decades.append({
            "decade": dlabel,
            "overview": decade_overviews.get(dlabel,
                "Historical records and events from the " + dlabel + "."),
            "records": len(tag_decades.get(dlabel, [])),
            "slugs": tag_decades.get(dlabel, [])[:80],
        })
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    # Dec 21: archive coverage stats — surfaced on the archive index page
    stat_words, stat_enriched, stat_tl = 0, 0, 0
    if os.path.isdir(all_topics_dir):
        for fn in os.listdir(all_topics_dir):
            if not fn.endswith(".json"):
                continue
            try:
                sp = json.load(open(os.path.join(all_topics_dir, fn), encoding="utf-8"))
            except Exception:
                continue
            w = sp.get("word_count") or _count_topic_words(sp)
            stat_words += w
            if w >= 700 and sp.get("history"):
                stat_enriched += 1
            stat_tl += len(sp.get("timeline") or [])
    stats_payload = {
        "topics": len(index_topics),
        "enriched_700w": stat_enriched,
        "total_words": stat_words,
        "avg_words": round(stat_words / max(1, len(index_topics))),
        "timeline_events": stat_tl,
        "reupdated_this_run": reupdated,
    }
    # Dec 23: slug -> tags inverse map so index topic entries carry their
    # year/decade tags (year.html / decade.html filter client-side)
    slug_tags = {}
    for y, sl in tag_years.items():
        for s in sl:
            slug_tags.setdefault(s, {"years": [], "decades": []})["years"].append(y)
    for dc, sl in tag_decades.items():
        for s in sl:
            slug_tags.setdefault(s, {"years": [], "decades": []})["decades"].append(dc)
    index_payload = {
        "version": datetime.now(timezone.utc).strftime("%Y%m%d.%H%M"),
        "updated_at": _now(),
        "source_note": "Reality News Archive — sources: GDELT DOC 2.0, Reality News topic registry. Not a complete worldwide newspaper database; per-record source coverage preserved.",
        "topics": [{"slug": t["slug"], "name": t["name"], "overview": t["overview"],
                    "years": slug_tags.get(t["slug"], {}).get("years", []),
                    "decades": slug_tags.get(t["slug"], {}).get("decades", [])}
                   for t in index_topics],
        "years": years,
        "decades": decades,
        "events": [],  # synthetic per-topic events removed (owner decision) — real event clusters only
        "timelines": [{"slug": t["slug"], "title": t["name"]} for t in index_topics],
        "stats": stats_payload,
    }
    with open(os.path.join(ARCHIVE_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index_payload, f, ensure_ascii=False, indent=1)
    # Firestore: archive index
    fs.write_archive_index(index_payload)
    fs.write_pipeline_status({
        "last_archive_update": _now(),
        "archive_topics": len(index_topics),
        "source": "archive-pipeline",
    })
    print("\n✓ Archive published — data/archive/ + Firestore updated.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
