"""Dec 23 owner redesign — Reality News is now a LIVING HISTORY ARCHIVE.

News is only raw material. This module runs the SELECTION step: which of
today's collected stories deserve a permanent historical record?

Owner key assignment:
- Selection (this step) = GROQ + OPENROUTER keys
- Archive enrichment (700-word records, timelines) = GEMINI keys (archive/main.py)

The selected items are written to the `archive_news_queue` Firestore collection
as pending docs; archive/main.py imports them as topic stubs in the same run
and the Re-Update pass (thinnest-first) brings them to the 700-word standard.
"""
import json
import re
import time


HISTORY_SELECT_PROMPT = """You are the history editor of Reality News, a living history archive.
Below are today's news headlines. Decide which ones deserve a PERMANENT historical
record on the site.

SELECT a headline ONLY if it is likely to matter to historians, such as:
- wars, major military operations, peace treaties, diplomatic breakthroughs
- national elections, government collapses, coups, major laws/constitutions
- large disasters (earthquakes, floods, pandemics), major industrial accidents
- deaths or milestones of globally significant figures
- historic firsts in science, technology, space, sports or culture
- major economic shifts (market crashes, currency collapses, landmark deals)

REJECT routine news: crime reports, celebrity gossip, sports match results that
are not historic firsts, minor politics, daily market moves, lifestyle stories.

Return ONLY a JSON array (max {max_items} items, fewer is fine). Each item:
{{"title": "<clean encyclopedia-style topic name, e.g. 'Assad Regime Collapse (2024)'>",
"why": "<1 sentence: why historians will care>",
"category": "<one of: war-politics|disaster|science-tech|economy|culture|sports>",
"event_date": "<ISO date or year if known, else ''>"}}

HEADLINES:
{headlines}"""


def _parse_json_array(content):
    content = re.sub(r"```(json)?", "", content or "").strip()
    m = re.search(r"\[.*\]", content, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        # repair: trim to last complete object and close the array
        frag = m.group(0)
        last = frag.rfind("}")
        if last > 0:
            try:
                return json.loads(frag[:last + 1] + "]")
            except Exception:
                return None
    return None


def select_historical(articles, max_items=10):
    """Owner rule Dec 23: selection runs on GROQ + OPENROUTER keys only.
    Returns a list of {title, why, category, event_date, sources} dicts."""
    from ai.processor import GroqProvider, OpenRouterProvider

    providers = [p for p in (GroqProvider(), OpenRouterProvider()) if p.available]
    if not providers:
        print("  ✗ history selection: no Groq/OpenRouter providers available")
        return []

    lines = []
    for a in articles[:120]:  # compact headline sheet
        src = (a.get("source") or a.get("domain") or "").strip()
        lines.append(f"- {a.get('title', '')[:140]} [{src}]")
    if not lines:
        return []

    prompt = HISTORY_SELECT_PROMPT.format(
        max_items=max_items, headlines="\n".join(lines))
    picked, used_provider = [], None
    for p in providers:
        try:
            content = p._call(prompt, max_tokens=1600, temperature=0.2)
            arr = _parse_json_array(content)
            if arr:
                picked = [x for x in arr if isinstance(x, dict) and (x.get("title") or "").strip()][:max_items]
                used_provider = p.name
                break
        except Exception as e:
            print(f"  ✗ history selection via {p.name}: {str(e)[:100]}")
        time.sleep(60)  # owner rule: >=60s between provider calls

    # attach source article titles (for research context later)
    by_title = {a.get("title", "")[:140].lower(): a for a in articles[:120]}
    for item in picked:
        t = (item.get("title") or "").lower()
        matches = [a for k, a in by_title.items()
                   if any(w in k for w in t.split()[:4] if len(w) > 3)]
        item["sources"] = sorted({(a.get("source") or "") for a in matches[:5]})[:5]
        item["source_headlines"] = [a.get("title", "") for a in matches[:5]]
    print(f"  ✓ history selection: {len(picked)} candidates via {used_provider or 'none'}")
    return picked


def write_candidates(fs, picked):
    """Write selected items as pending docs in archive_news_queue.
    Dedupe by slug-basis so the same story is not queued twice."""
    import hashlib
    if not fs.available or not picked:
        return 0
    written = 0
    for item in picked:
        title = (item.get("title") or "").strip()
        if not title:
            continue
        basis = title.lower()
        doc_id = "news-" + hashlib.sha1(basis.encode()).hexdigest()[:12]
        payload = {
            "title": title[:120],
            "why": (item.get("why") or "")[:300],
            "category": (item.get("category") or "war-politics")[:40],
            "event_date": (item.get("event_date") or "")[:20],
            "source_headlines": item.get("source_headlines", [])[:5],
            "status": "pending",
            "origin": "news-selection",
            "queued_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        try:
            fs.db.collection("archive_news_queue").document(doc_id).set(payload, merge=False)
            written += 1
        except Exception as e:
            print(f"  ✗ candidate write failed ({title[:40]}): {str(e)[:100]}")
    return written
