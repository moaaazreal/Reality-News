"""Reality News — Dual-Provider AI Processor (FAST, batched)
Two interchangeable AI providers: Groq + OpenRouter.
- BATCHED: 4 articles per AI call (5x fewer requests)
- PARALLEL: 4 worker threads
- AUTO-FAILOVER: Groq stalled -> OpenRouter takes over, and vice versa
- Keeps retrying until every article is processed"""

import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

VALID_CATEGORIES = [
    "world", "pakistan", "politics", "technology", "ai", "business", "economy",
    "science", "space", "health", "environment", "sports", "education",
    "entertainment", "gaming", "security",
]
BATCH_SIZE = 4
WORKERS = 4


class ProviderDown(Exception):
    pass


_ENGLISH_STOPWORDS = {
    "the", "of", "in", "to", "for", "on", "with", "and", "as", "at", "is", "are",
    "was", "were", "after", "over", "from", "by", "an", "be", "has", "have", "had",
    "will", "would", "could", "new", "amid", "ahead", "against", "during", "into",
    "out", "up", "down", "off", "about", "than", "then", "now", "how", "why",
    "what", "when", "who", "which", "this", "that", "these", "those", "its", "it",
}


def _is_english(text):
    """Detect English titles: Latin script + enough English stopwords.
    Catches Spanish/French/etc. (Latin script but no English stopwords)."""
    if not text:
        return False
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    letters = sum(1 for ch in text if ch.isalpha())
    if letters == 0 or latin / max(letters, 1) < 0.85:
        return False
    words = re.findall(r"[a-zA-Z']+", text.lower())
    if not words:
        return False
    stop_hits = sum(1 for w in words if w in _ENGLISH_STOPWORDS)
    # short headlines (<4 words) accept if pure Latin; longer need >=1 stopword
    # (headline-ese without stopwords goes through AI translation — harmless)
    if len(words) <= 3:
        return True
    return stop_hits >= 1


SUMMARIZE_PROMPT = """Analyze these {n} news articles. Return STRICT JSON array only, one object per article:
[{{"i": 0, "summary": "2-3 line factual summary in simple English based ONLY on the given text", "category": "one of: {cats}", "event": "event name in 2-5 words or null", "importance": <1-10 int, major international/national impact = 8-10>}}, ...]

Rules: no added facts. If unsure use category "world".
LANGUAGE SAFETY (mandatory): family-friendly professional newspaper English.
Never output explicit, adult, sexual, or profane wording — describe such
matters neutrally and softly (e.g. "assault", "adult-content", "unclothed").
ARTICLES:
{articles}"""

TRANSLATE_PROMPT = """Translate these {n} news headlines+summaries into English. Return STRICT JSON array only:
[{{"i": 0, "title": "English headline", "summary": "English summary"}}, ...]
Rules: preserve exact meaning, no added facts, natural newspaper-style English.
LANGUAGE SAFETY (mandatory): keep output family-friendly — replace explicit,
adult, sexual, or profane wording with neutral professional phrasing.
ARTICLES:
{articles}"""


class _Provider:
    name = "base"

    def __init__(self, keys, models):
        self.keys = [k for k in keys if k]
        self.models = [m for m in models if m]
        self.key_idx = 0
        self.model_idx = 0
        self.available = bool(self.keys and self.models)
        self.cooldown_until = 0
        self.lock = threading.Lock()

    def _call(self, prompt, max_tokens=700, temperature=0.2):
        if not self.available:
            raise ProviderDown("no keys")
        with self.lock:
            if time.time() < self.cooldown_until:
                raise ProviderDown("cooldown")
        last_err = None
        for _ in range(len(self.keys) * 2):
            with self.lock:
                key = self.keys[self.key_idx]
                model = self.models[self.model_idx]
            try:
                r = requests.post(self.url, timeout=40, headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                }, json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                })
                if r.status_code == 429:
                    last_err = "429"
                    with self.lock:
                        self.key_idx = (self.key_idx + 1) % len(self.keys)
                    time.sleep(2)
                    continue
                if r.status_code in (401, 403, 404):
                    last_err = f"HTTP {r.status_code}"
                    with self.lock:
                        self.key_idx = (self.key_idx + 1) % len(self.keys)
                        self.model_idx = (self.model_idx + 1) % len(self.models)
                    continue
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except requests.RequestException as e:
                last_err = str(e)[:100]
                with self.lock:
                    self.key_idx = (self.key_idx + 1) % len(self.keys)
        with self.lock:
            self.cooldown_until = time.time() + 45
        raise ProviderDown(last_err or "all keys failed")

    def _parse(self, content):
        content = re.sub(r"```(json)?", "", content).strip()
        m = re.search(r"\[.*\]", content, re.DOTALL)
        if m:
            return json.loads(m.group(0))
        return json.loads(content)

    # ---- batch tasks ----
    def summarize_batch(self, arts):
        listing = "\n\n".join(
            f'[i={i}] SOURCE: {a.get("source","")} | TITLE: {a["title"]}\nTEXT: {(a.get("summary") or a["title"])[:600]}'
            for i, a in enumerate(arts))
        content = self._call(SUMMARIZE_PROMPT.format(
            n=len(arts), cats=", ".join(VALID_CATEGORIES), articles=listing), max_tokens=750)
        return self._parse(content)

    def translate_batch(self, arts):
        listing = "\n\n".join(
            f'[i={i}] TITLE: {a["title"]}\nSUMMARY: {(a.get("summary") or "")[:500]}'
            for i, a in enumerate(arts))
        content = self._call(TRANSLATE_PROMPT.format(n=len(arts), articles=listing), max_tokens=700)
        return self._parse(content)


class GroqProvider(_Provider):
    name = "groq"
    url = GROQ_URL

    def __init__(self):
        import os
        super().__init__(
            keys=[os.environ.get(f"GROQ_API_KEY_{i}") for i in (1, 2, 3)],
            models=["openai/gpt-oss-20b", "openai/gpt-oss-120b"],
        )


class OpenRouterProvider(_Provider):
    name = "openrouter"
    url = OPENROUTER_URL

    def __init__(self):
        import os
        super().__init__(
            keys=[os.environ.get("OPENROUTER_API_KEY_1"), os.environ.get("OPENROUTER_API_KEY_2")],
            models=["google/gemma-4-31b-it:free", "google/gemma-4-26b-a4b-it:free"],
        )


class GeminiProvider(_Provider):
    name = "gemini"
    url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

    def __init__(self):
        import os
        super().__init__(
            keys=[os.environ.get("GEMINI_API_KEY_1"), os.environ.get("GEMINI_API_KEY_2")],
            models=["gemini-flash-lite-latest", "gemini-3.1-flash-lite"],
        )


def _categorize_fallback(title, summary):
    """Keyword-based category when AI unavailable (cheap, instant)."""
    text = (title + " " + (summary or "")).lower()
    import os
    sys_p = os.path.join(os.path.dirname(__file__), "..", "config")
    try:
        with open(os.path.join(sys_p, "settings.json"), encoding="utf-8") as f:
            kmap = json.load(f).get("keyword_map", {})
    except Exception:
        kmap = {}
    scores = {c: sum(1 for kw in kws if kw in text) for c, kws in kmap.items()}
    if not scores:
        return "world"
    return max(scores, key=scores.get)


class DualProviderAI:
    """Batched + parallel dual-provider processing."""

    def __init__(self):
        self.providers = [p for p in (GroqProvider(), GeminiProvider(), OpenRouterProvider()) if p.available]
        self.stats = {"summarized": 0, "translated": 0, "failed": 0}
        self.lock = threading.Lock()

    def _try_providers(self, task, arts, max_rounds=5):
        """Run a batch task on providers until one succeeds."""
        for round_no in range(max_rounds):
            for p in self.providers:
                try:
                    result = task(p, arts)
                    if result:
                        return p.name, result
                except ProviderDown:
                    continue
                except Exception:
                    continue
            if round_no < max_rounds - 1:
                time.sleep(12)
        return None, None

    def _apply_summary(self, arts, items):
        for it in items:
            try:
                a = arts[int(it.get("i", -1))]
            except Exception:
                continue
            if it.get("summary"):
                a["summary"] = it["summary"]
            cat = (it.get("category") or "world").lower()
            a["category"] = cat if cat in VALID_CATEGORIES else "world"
            a["event"] = it.get("event") or None
            try:
                a["importance"] = max(1, min(10, int(it.get("importance", 5))))
            except Exception:
                a["importance"] = 5
            a["ai_processed"] = True
            with self.lock:
                self.stats["summarized"] += 1

    def _apply_translation(self, arts, items):
        for it in items:
            try:
                a = arts[int(it.get("i", -1))]
            except Exception:
                continue
            t = (it.get("title") or "").strip()
            if t:
                a["title"] = t
                if it.get("summary"):
                    a["summary"] = it["summary"]
                a["translated"] = True
                with self.lock:
                    self.stats["translated"] += 1

    def process_batch(self, batch):
        """Process one batch: translate (if needed) + summarize, both failover-safe."""
        # translation pass for non-English batches
        if any(not _is_english(a["title"]) for a in batch):
            _, items = self._try_providers(
                lambda p, b: p.translate_batch(b), batch)
            if items:
                self._apply_translation(batch, items)

        # summary pass
        _, items = self._try_providers(
            lambda p, b: p.summarize_batch(b), batch)
        if items:
            self._apply_summary(batch, items)
        else:
            with self.lock:
                self.stats["failed"] += len(batch)
        return batch

    def process_all(self, articles, progress_cb=None):
        total = len(articles)
        batches = [articles[i:i + BATCH_SIZE] for i in range(0, total, BATCH_SIZE)]
        done = 0
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futures = {ex.submit(self.process_batch, b): b for b in batches}
            for fut in as_completed(futures):
                done += len(futures[fut])
                if progress_cb:
                    progress_cb(done, total, dict(self.stats))
        # keyword fallback for anything the AI could not process
        for a in articles:
            if not a.get("ai_processed"):
                a["category"] = _categorize_fallback(a["title"], a.get("summary"))
                a.setdefault("importance", 5)
        return articles
