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
        recs = gdelt_search(topic["query"],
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
    # Save topic file
    os.makedirs(os.path.join(ARCHIVE_DIR, "topics"), exist_ok=True)
    with open(os.path.join(ARCHIVE_DIR, "topics", f"{slug}.json"), "w", encoding="utf-8") as f:
        json.dump({
            "slug": slug,
            "name": topic["name"],
            "overview": topic["overview"],
            "introduction": topic["overview"],
            "timeline": topic.get("timeline", []),
            "key_dates": [{"date": t["date"], "event": t["title"]} for t in topic.get("timeline", [])],
            "recent_articles": records[:25],
            "source": "GDELT DOC 2.0 + Reality News topic registry",
        }, f, ensure_ascii=False, indent=1)
    print(f"  ✓ topic {slug}: {len(records)} recent records")
    return cp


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
            fs.write_archive_doc("event", slug, {
                "slug": slug, "title": record["name"], "date": "",
                "location": "Global", "description": record["overview"],
                "timeline": record["timeline"], "source": record["source"],
                "related": [],
            })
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

    topics = TOPIC_REGISTRY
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
            sleep_s = 8 if cp.get(topic["slug"], {}).get("status") == "done" else 15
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
    os.makedirs(os.path.join(ARCHIVE_DIR, "events"), exist_ok=True)
    for topic in topics:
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
        # Firestore: topic + event docs
        if tdata:
            fs.write_archive_doc("topic", topic["slug"], tdata)
        fs.write_archive_doc("event", topic["slug"], event_payload)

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
        "topics": [{"slug": t["slug"], "name": t["name"], "overview": t["overview"]} for t in topics],
        "years": years,
        "decades": decades,
        "events": events,
        "timelines": [{"slug": t["slug"], "title": t["name"]} for t in topics],
    }
    with open(os.path.join(ARCHIVE_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index_payload, f, ensure_ascii=False, indent=1)
    # Firestore: archive index
    fs.write_archive_index(index_payload)
    fs.write_pipeline_status({
        "last_archive_update": _now(),
        "archive_topics": len(topics),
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
