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
        time.sleep(30)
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


def _slugify(name):
    import re
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:60]


def random_topics_pass(fs, count=100, b2=None):
    """Feature 11 — discover 100 NEW random topics with full detail + images.
    User keyword queue is processed separately BEFORE this (never mixed)."""
    import random
    import re as _re
    print(f"\n[Random Topics] generating {count} new archive topics (AI + images)...")
    try:
        from ai.processor import GroqProvider, _is_english
        from live.image_fallback import find_commons_image, _category_query
        from storage.b2_client import B2Client
        if b2 is None:
            b2 = B2Client(role="archive")
    except Exception as e:
        print(f"  ✗ random topics setup failed: {e}")
        return []

    # Provider pool with rotation: details phase may exhaust one provider's
    # quota — random topics spread across ALL 3 providers (4 keys each).
    from ai.processor import GeminiProvider, OpenRouterProvider
    providers = [p for p in (GroqProvider(), GeminiProvider(), OpenRouterProvider()) if p.available]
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
            timeline = it.get("timeline") or []
            payload = {
                "slug": slug,
                "name": name,
                "type": (it.get("type") or "topic"),
                "origin": (it.get("origin") or "").strip(),
                "overview": (it.get("overview") or "").strip(),
                "introduction": (it.get("overview") or "").strip(),
                "timeline": [{"date": t.get("date", ""), "title": t.get("title", ""),
                              "description": t.get("description", "")} for t in timeline],
                "key_dates": [{"date": t.get("date", ""), "event": t.get("title", "")} for t in timeline],
                "recent_articles": [],
                "source": "AI discovery engine (random topics pass)",
            }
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
                         "type": payload["type"]})
            fresh += 1
        print(f"  ✓ batch {attempts} ({prov.name}): +{fresh} topics (total {len(made)}/{count})")
        _report_random_progress(f"{len(made)}/{count} topics (batch {attempts}, {prov.name})")
        if len(made) < count:
            time.sleep(30)  # per-key rule: 30s between every AI request
    print(f"  ✓ random topics created: {len(made)}")
    _report_random_progress(f"{len(made)}/{count} topics — pass complete, writing to Firestore")
    # Firestore: each as archive doc
    for t in made:
        try:
            fs.write_archive_doc("topics", t["slug"],
                                 {"slug": t["slug"], "name": t["name"],
                                  "overview": t["overview"], "random_topic": True})
        except Exception:
            pass
    return made


def process_keyword_queue(fs, max_keywords=3):
    """Blueprint Section 14: hourly keyword queue processing.
    Batch snapshot -> research -> build topic records -> publish -> clear ONLY
    the processed snapshot entries (new entries submitted mid-run are preserved)."""
    import hashlib
    from search.web_research import ResearchManager
    from ai.processor import GroqProvider, GeminiProvider, OpenRouterProvider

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

    providers = [p for p in (GroqProvider(), GeminiProvider(), OpenRouterProvider()) if p.available]
    research = ResearchManager()
    processed_ids = []

    for doc_id, data in snapshot:
        keyword = (data.get("keyword") or "").strip()
        if not keyword:
            processed_ids.append(doc_id)
            continue
        try:
            # 1) research
            res = research.research(f"history of {keyword}", priority=4, max_sources=3,
                                    advanced=False, extract=False)
            sources_text = "\n".join(f"- [{s['domain']}] {s['title']}: {s['content'][:400]}"
                                     for s in res.get("sources", []))
            # 2) AI historical topic record
            rec = None
            prompt = f"""Create a historical topic record for Reality News Archive about: "{keyword}"
Use ONLY the provided research material and well-established historical facts. No fabrication.
Return STRICT JSON: {{"name": "...", "overview": "2-3 sentence overview", "introduction": "1-2 paragraph historical introduction",
"important_dates": [{{"date": "...", "event": "..."}}], "timeline": [{{"date": "...", "title": "...", "description": "..."}}],
"key_events": [{{"title": "...", "description": "..."}}]}}
RESEARCH MATERIAL:
{sources_text[:3000]}"""
            import re as _re
            for p in providers:
                try:
                    content = _re.sub(r"```(json)?", "", p._call(prompt, max_tokens=1200, temperature=0.3)).strip()
                    m = _re.search(r"\{.*\}", content, _re.DOTALL)
                    if m:
                        rec = json.loads(m.group(0))
                        break
                except Exception:
                    continue
            if not rec:
                fs.db.collection("archive_search_queue").document(doc_id).update(
                    {"attempts": (data.get("attempts") or 0) + 1, "last_error": "ai-failed"})
                continue
            slug = "user-" + hashlib.sha1(keyword.lower().encode()).hexdigest()[:10]
            record = {
                "slug": slug, "name": rec.get("name", keyword)[:120],
                "overview": rec.get("overview", ""), "introduction": rec.get("introduction", ""),
                "key_dates": rec.get("important_dates", []),
                "timeline": rec.get("timeline", []),
                "related_events": rec.get("key_events", []),
                "recent_articles": [], "keywords": [keyword.lower()],
                "sources": [s["url"] for s in res.get("sources", [])],
                "source": "Reality News Research Engine (Tavily/Firecrawl + AI)",
                "research_status": "published", "requested_keyword": keyword,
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topics", help="comma-separated slugs (default: all)")
    ap.add_argument("--skip-gdelt", action="store_true", help="skip GDELT backfill (queue processing only)")
    ap.add_argument("--skip-random", action="store_true", help="skip 100-random-topics pass")
    args = ap.parse_args()

    print("=" * 60)
    print("REALITY NEWS — Archive Discovery v9.0 (GDELT + Research Engine)")
    print("=" * 60)

    from firebase.firestore_client import FirestoreWriter
    fs = FirestoreWriter()

    # hourly keyword queue processing FIRST (blueprint 14.4)
    try:
        process_keyword_queue(fs)
    except Exception as e:
        print(f"  ✗ keyword queue: {str(e)[:120]}")

    # Feature 11 — 100 random topics per run (user queue is separate, processed above)
    random_topics = []
    if not args.skip_random:
        try:
            random_topics = random_topics_pass(fs, count=100)
        except Exception as e:
            print(f"  ✗ random topics: {str(e)[:120]}")

    topics = list(TOPIC_REGISTRY) + random_topics
    if args.topics:
        slugs = set(args.topics.split(","))
        topics = [t for t in topics if t["slug"] in slugs]

    cp = load_checkpoint()
    events = []

    if not args.skip_gdelt:
        for i, topic in enumerate(topics, 1):
            print(f"\n[{i}/{len(topics)}] Topic: {topic['name']}")
            cp = backfill_topic(topic, cp)
            save_checkpoint(cp)
            sleep_s = 30  # GDELT burst rate-limit — 30s gap between topic requests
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
    for topic in index_topics:
        tpath = os.path.join(ARCHIVE_DIR, "topics", f"{topic['slug']}.json")
        if os.path.exists(tpath):
            with open(tpath, "r", encoding="utf-8") as f:
                tdata = json.load(f)
            timeline = tdata.get("timeline", [])
            source = tdata.get("source", "")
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
    current_year = datetime.now().year
    years = [{"year": y, "records": 0} for y in range(current_year, current_year - 6, -1)]
    decades = [
        {"decade": "2020s", "overview": "Pandemic recovery, AI revolution, climate action and shifting geopolitics."},
        {"decade": "2010s", "overview": "Smartphone era, social media dominance, rise of streaming and data-driven politics."},
        {"decade": "2000s", "overview": "Internet mainstreaming, war on terror, global financial crisis."},
        {"decade": "1990s", "overview": "Post-Cold War order, world wide web, globalization acceleration."},
        {"decade": "1980s", "overview": "Cold War endgame, computing revolution, economic liberalization."},
        {"decade": "1970s", "overview": "Oil crises, détente, and the personal computer's birth."},
    ]
    os.makedirs(ARCHIVE_DIR, exist_ok=True)
    index_payload = {
        "version": datetime.now(timezone.utc).strftime("%Y%m%d.%H%M"),
        "updated_at": _now(),
        "source_note": "Reality News Archive — sources: GDELT DOC 2.0, Reality News topic registry. Not a complete worldwide newspaper database; per-record source coverage preserved.",
        "topics": [{"slug": t["slug"], "name": t["name"], "overview": t["overview"]} for t in index_topics],
        "years": years,
        "decades": decades,
        "events": [],  # synthetic per-topic events removed (owner decision) — real event clusters only
        "timelines": [{"slug": t["slug"], "title": t["name"]} for t in index_topics],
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
