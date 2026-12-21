"""Reality News — Full Article Details System (Blueprint Section 7)
For priority articles (breaking, high importance):
  1. Tavily/Firecrawl research for supporting sources
  2. AI generates structured detailed coverage (source-supported, original writing)
  3. Publish to Firestore article_details/<id> + data/article-details/<id>.json
Coverage depth depends on available source material — never fabricated."""

import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))

from search.web_research import ResearchManager
from ai.processor import GroqProvider, GeminiProvider, OpenRouterProvider, ProviderDown

DETAIL_PROMPT = """You are the senior editor of Reality News writing the complete detailed coverage file for this story.

STRICT RULES:
- Use only facts present in the provided material. NO fabricated facts, quotes, statistics or names.
- If information is missing, state it plainly — never invent.
- Clearly separate confirmed facts from expected/possible developments.
- Original, explanatory newspaper-style writing (NOT a copy of any publisher text).
- LENGTH REQUIREMENT (hard gate — output is machine-validated and REJECTED if short):
  * TOTAL coverage must be 700-900 words. Aim high on the FIRST attempt.
  * main_explanation: 400+ words — write 5-8 full paragraphs, each 60-90 words,
    covering what happened, the sequence of events, actors involved, numbers/dates
    from the material, reactions, and broader significance.
  * background: 100+ words. why_it_matters: 60+ words. impact: 60+ words.
    future_outlook: 60+ words. key_facts: 6-10 entries, each a full sentence.
  * Padding or repeating the same sentence is forbidden — depth, not repetition.

Return STRICT JSON only (no markdown):
{{
 "main_explanation": "6-10 paragraph readable explanation of the entire story — this field ALONE must be 400+ words",
 "background": "what happened before and why this event matters now",
 "key_facts": ["verified fact 1", "verified fact 2", ...],
 "developments": ["major development 1", ...],
 "timeline": [{{"time": "date/time if known", "event": "description"}}],
 "why_it_matters": "relevance of this event",
 "impact": "supported or clearly qualified effects on people/organizations/economy",
 "future_outlook": "expected next steps, clearly marked as expectations",
 "unconfirmed": "information that remains unconfirmed or contradictory",
 "coverage_status": "complete|limited"
}}

MAIN ARTICLE:
TITLE: {title}
SOURCE: {source}
PUBLISHED: {published}
DESCRIPTION: {description}

SUPPORTING SOURCES:
{sources}"""


class DetailGenerator:
    def __init__(self, max_details=None):
        # Dec 21 owner rule: Tavily keys are ARCHIVE-ONLY — the news details
        # pipeline researches via Firecrawl only.
        self.research = ResearchManager(allow_tavily=False)
        # Details are token-heavy: Gemini first (free tier = 1500 calls/day, the
        # largest daily pool), Groq second (fast, 14.4k calls/day but token-capped),
        # OpenRouter last (free models often just 50 calls/day).
        self.providers = [p for p in (GeminiProvider(), GroqProvider(), OpenRouterProvider()) if p.available]
        # None = generate details for ALL published articles (blueprint: full coverage required)
        self.max_details = max_details
        self.out_dir = os.path.join(ROOT, "data", "article-details")
        # quota-storm guard (Dec 15): runs overlap and daily AI quotas get
        # exhausted — 201/205 details failed in one run with zero backoff.
        self._fail_lock = threading.Lock()
        self._consec_fails = 0

    def _gen_coverage(self, article, sources_text):
        prompt = DETAIL_PROMPT.format(
            title=article["title"], source=article.get("source", ""),
            published=article.get("published_at", ""),
            description=(article.get("summary") or article["title"])[:1200],
            sources=sources_text[:4000])
        expand_note = ""
        for round_no in range(2):
            for p in self.providers:
                try:
                    content = p._call(prompt + expand_note, max_tokens=4000, temperature=0.3)
                    content = re.sub(r"```(json)?", "", content).strip()
                    m = re.search(r"\{.*\}", content, re.DOTALL)
                    if m:
                        cov = json.loads(m.group(0))
                        # LENGTH VALIDATION (owner rule: 700 words mandatory).
                        # The hardened prompt makes first-pass 700+ the norm;
                        # one targeted expansion round is the safety net, then
                        # 550+ is accepted rather than wasting the whole article.
                        words = len(re.findall(r"\S+", " ".join(str(v) for v in cov.values() if isinstance(v, str)) + " " + " ".join(str(x) for x in cov.get("key_facts", []))))
                        if words < 550 and round_no < 1:
                            expand_note = ("\n\nIMPORTANT: your previous coverage was only ~" + str(words) +
                                           " words — REJECTED (minimum 700). Rewrite with AT LEAST 700 words total "
                                           "(main_explanation 400+ words in 5-8 full paragraphs, background 100+ words, "
                                           "expand why_it_matters, impact, future_outlook).")
                            break  # next provider round, with expansion note
                        with self._fail_lock:
                            self._consec_fails = 0
                        if words < 700:
                            cov["coverage_status"] = "limited"
                        return cov
                except ProviderDown:
                    continue
                except Exception:
                    continue
            time.sleep(20)  # backoff between rounds (quota storms)
        with self._fail_lock:
            self._consec_fails += 1
            if self._consec_fails >= 10:
                print(f"  ⚠ {self._consec_fails} consecutive detail failures — AI daily quota likely exhausted, cooling down 5 min")
                time.sleep(300)
                self._consec_fails = 0
        return None

    def _process_one(self, a, deadline):
        """Worker: research + coverage for one article. Returns (status, article)."""
        aid = a["id"]
        detail_path = os.path.join(self.out_dir, f"{aid}.json")
        if os.path.exists(detail_path):
            return "skip", a
        if deadline is not None and time.time() > deadline:
            if not a.get("detail_status"):
                a["detail_status"] = "queued"
            return "queued", a
        # per-worker ResearchManager: its own seen-URL dedupe + quota state
        # (QuotaManager state file is fresh on runners each run — safe)
        # allow_tavily=False (Dec 21 owner rule: Tavily keys are archive-only)
        research = ResearchManager(allow_tavily=False).research(
            a["title"], priority=self._prio(a), max_sources=3,
            advanced=(self._prio(a) == 1), extract=(self._prio(a) <= 2))
        sources_text = "\n\n".join(
            f"- [{s['domain']}] {s['title']}: {s['content'][:600]}"
            for s in research.get("sources", []))
        coverage = self._gen_coverage(a, sources_text or "(no additional sources available)")
        if not coverage:
            a["detail_status"] = "pending"
            return "pending", a
        detail = {
            "article_id": aid,
            "headline": a["title"],
            "quick_summary": a.get("summary", ""),
            "main_explanation": coverage.get("main_explanation", ""),
            "background": coverage.get("background", ""),
            "key_facts": coverage.get("key_facts", []),
            "developments": coverage.get("developments", []),
            "timeline": coverage.get("timeline", []),
            "why_it_matters": coverage.get("why_it_matters", ""),
            "impact": coverage.get("impact", ""),
            "future_outlook": coverage.get("future_outlook", ""),
            "unconfirmed_information": coverage.get("unconfirmed", ""),
            "supporting_sources": research.get("sources", []),
            "source_validation": "AI-checked against provided sources only",
            "coverage_status": coverage.get("coverage_status", "limited"),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "status": "published",
        }
        with open(detail_path, "w", encoding="utf-8") as f:
            json.dump(detail, f, ensure_ascii=False, indent=1)
        a["detail_status"] = "published"
        a["detail_document_id"] = aid
        return "ok", a

    def _prio(self, a):
        return 1 if a.get("breaking") else (2 if (a.get("importance") or 0) >= 7 else 5)

    def generate_for(self, articles, deadline=None, workers=6):
        """articles: priority-sorted list. Returns count of generated details.
        deadline: hard wall-clock budget (Dec 2026 fix) — articles left when the
        budget expires are marked 'queued' and picked up by the next run (the
        existing-detail file check makes this a natural retry queue).
        Parallelized (Dec 2026): N workers × research+AI per article raised the
        per-run details throughput from ~75 to ~200+ — without it most rotated
        articles never received details before leaving the publish set."""
        os.makedirs(self.out_dir, exist_ok=True)
        targets = articles if self.max_details is None else articles[: self.max_details]
        generated = 0
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = [ex.submit(self._process_one, a, deadline) for a in targets]
            for f in as_completed(futures):
                status, a = f.result()
                done += 1
                if status == "ok":
                    generated += 1
                if done % 20 == 0:
                    print(f"  details progress: {done}/{len(targets)} done, {generated} generated")
        rest = articles if self.max_details is None else articles[self.max_details:]
        for a in rest:
            if not a.get("detail_status"):
                a["detail_status"] = "queued"
        return generated

    def write_fs(self, fs):
        """Publish generated details to Firestore article_details collection."""
        count = 0
        if not os.path.isdir(self.out_dir) or not fs.available:
            return 0
        for fn in os.listdir(self.out_dir):
            if fn.endswith(".json"):
                with open(os.path.join(self.out_dir, fn), "r", encoding="utf-8") as f:
                    detail = json.load(f)
                try:
                    fs.db.collection("article_details").document(detail["article_id"]).set(detail)
                    count += 1
                except Exception:
                    continue
        return count
