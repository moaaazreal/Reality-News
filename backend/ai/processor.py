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
            keys=[os.environ.get(f"GROQ_API_KEY_{i}") for i in (1, 2, 3, 4)],
            models=["openai/gpt-oss-20b", "openai/gpt-oss-120b"],
        )


class OpenRouterProvider(_Provider):
    name = "openrouter"
    url = OPENROUTER_URL

    def __init__(self):
        import os
        super().__init__(
            keys=[os.environ.get(f"OPENROUTER_API_KEY_{i}") for i in (1, 2, 3, 4)],
            models=["google/gemma-4-31b-it:free", "google/gemma-4-26b-a4b-it:free"],
        )


class GeminiProvider(_Provider):
    name = "gemini"
    url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

    def __init__(self):
        import os
        super().__init__(
            # keys 1-4 (original pool) + 5-8 (new keys added Dec 21 alongside,
            # owner: never replace old keys — extend the pool)
            keys=[os.environ.get(f"GEMINI_API_KEY_{i}") for i in (1, 2, 3, 4, 5, 6, 7, 8)],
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


class KeyLane:
    """One provider lane: single-key shards working in parallel, 60s per key
    between requests (owner rule, Dec 22: raised from 30s). Failed batches
    spill to the shared pool."""

    KEY_SLEEP = 60  # seconds after every request on a key (owner rule: 1 min)

    def __init__(self, provider_cls, name, weight, share, lock, stats):
        self.provider_cls = provider_cls
        self.name = name
        self.weight = weight
        self.lock = lock
        self.stats = stats
        self.queue = []
        self.total = 0

    def add(self, articles):
        self.queue.extend(articles)
        self.total = len(self.queue)

    def build_shards(self):
        """One single-key provider per key — each worker owns its key."""
        proto = self.provider_cls()
        shards = [_Shard(proto, k) for k in proto.keys]
        return [s for s in shards if s.available]

    def run(self, progress_cb=None, deadline=None):
        shards = self.build_shards()
        if not shards:
            return self.queue  # everything spills to fallback
        q = {"items": list(self.queue), "failed": []}
        ql = threading.Lock()

        def worker(shard):
            while True:
                # HARD TIME BUDGET (Dec 2026 fix): scheduled runs were killed at
                # the job timeout after hanging 3h in the AI phase. When the
                # budget is gone, stop pulling batches; leftover items stay in
                # q["items"] and fall through to the keyword-categorize fallback.
                if deadline is not None and time.time() > deadline:
                    return
                with ql:
                    if not q["items"]:
                        return
                    batch = q["items"][:BATCH_SIZE]
                    q["items"] = q["items"][BATCH_SIZE:]
                try:
                    self._process_with(shard, batch)
                    with self.lock:
                        self.stats["ai_by_provider"][self.name] = \
                            self.stats["ai_by_provider"].get(self.name, 0) + len(batch)
                except Exception:
                    with ql:
                        q["failed"].extend(batch)
                time.sleep(self.KEY_SLEEP)  # 60s per key between requests
                if progress_cb:
                    progress_cb()

        threads = [threading.Thread(target=worker, args=(s,), daemon=True) for s in shards]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return q["failed"] + q["items"]

    def _process_with(self, shard, batch):
        """translate (if needed) + summarize on a single-key shard."""
        if any(not _is_english(a["title"]) for a in batch):
            items = self._call_shard(shard, lambda p: p.translate_batch(batch))
            if items:
                self._apply(batch, items, translate=True)
        items = self._call_shard(shard, lambda p: p.summarize_batch(batch))
        if items:
            self._apply(batch, items, translate=False)

    def _call_shard(self, shard, fn):
        try:
            _, items = fn(shard)
            return items
        except ProviderDown:
            raise
        except Exception:
            raise ProviderDown("lane error")

    def _apply(self, batch, items, translate=False):
        for it in items:
            try:
                a = batch[int(it.get("i", -1))]
            except Exception:
                continue
            if translate:
                t = (it.get("title") or "").strip()
                if t:
                    if not a.get("title_ur"):  # R6: keep original Urdu/other title
                        a["title_ur"] = a.get("title")
                    a["title"] = t
                    if it.get("summary"):
                        a["summary"] = it["summary"]
                    a["translated"] = True
                    with self.lock:
                        self.stats["translated"] += 1
            else:
                if it.get("summary"):
                    a["summary"] = it["summary"]
                cat = (it.get("category") or "world").lower()
                a["category"] = cat if cat in VALID_CATEGORIES else "world"
                if a.get("cat_hint") == "pakistan":
                    a["category"] = "pakistan"  # Pakistani outlet hint wins
                a["event"] = it.get("event") or None
                try:
                    a["importance"] = max(1, min(10, int(it.get("importance", 5))))
                except Exception:
                    a["importance"] = 5
                a["ai_processed"] = True


class _Shard(_Provider):
    """Single-key provider instance (one worker owns it)."""

    def __init__(self, proto, key):
        self.name = proto.name
        self.url = proto.url
        self.keys = [key]
        self.models = proto.models
        self.key_idx = 0
        self.model_idx = 0
        self.available = bool(key)
        self.cooldown_until = 0
        self.lock = threading.Lock()


class WeightedAI:
    """v2 AI engine (owner spec): 12 keys, 3 parallel lanes, weighted 50/30/20,
    60s per key between requests (Dec 22: raised from 30s), per-provider stats,
    spillover fallback."""

    WEIGHTS = [("gemini", GeminiProvider, 0.5), ("groq", GroqProvider, 0.3),
               ("openrouter", OpenRouterProvider, 0.2)]

    def __init__(self):
        self.stats = {"summarized": 0, "translated": 0, "failed": 0,
                      "ai_by_provider": {"gemini": 0, "groq": 0, "openrouter": 0}}
        self.lock = threading.Lock()
        self.providers = [p for p in (GroqProvider(), GeminiProvider(), OpenRouterProvider()) if p.available]
        self.lanes = [KeyLane(cls, name, weight, 0, self.lock, self.stats)
                      for name, cls, weight in self.WEIGHTS if cls().available]

    def _split(self, articles):
        """Sticky pattern per 10: 5 gemini, 3 groq, 2 openrouter."""
        buckets = {name: [] for name, _, _ in self.WEIGHTS}
        pattern = ["gemini"] * 5 + ["groq"] * 3 + ["openrouter"] * 2
        for i, a in enumerate(articles):
            buckets[pattern[i % 10]].append(a)
        # scale pattern if any lane missing (its share spills to others)
        for lane in self.lanes:
            lane.add(buckets[lane.name])
        spill = [a for name, _, _ in self.WEIGHTS if name not in [l.name for l in self.lanes]
                 for a in buckets[name]]
        return spill

    def process(self, articles, progress_cb=None, deadline=None):
        total = len(articles)
        spill = self._split(articles)
        failed = []
        for lane in self.lanes:
            failed.extend(lane.run(progress_cb=progress_cb, deadline=deadline))
        failed.extend(spill)
        # fallback: leftover articles → any available provider (existing failover).
        # Dec 2026 fix: when the AI time budget is exhausted, do NOT retry through
        # the spill pool (it re-attempted every failed batch up to 12+ more times,
        # which is what pushed the phase past the job timeout) — keyword fallback instead.
        if failed and (deadline is None or time.time() < deadline):
            print(f"  AI spillover: {len(failed)} articles via fallback provider pool")
            dp = DualProviderAI()
            if dp.providers:
                failed = dp.process_all(failed, deadline=deadline)
        elif failed:
            print(f"  AI time budget exhausted — {len(failed)} articles use keyword fallback")
        with self.lock:
            self.stats["failed"] = sum(1 for a in articles if not a.get("ai_processed"))
        # keyword fallback for anything still unprocessed
        for a in articles:
            if not a.get("ai_processed"):
                a["category"] = _categorize_fallback(a["title"], a.get("summary"))
                if a.get("cat_hint") == "pakistan":
                    a["category"] = "pakistan"
                a.setdefault("importance", 5)
        return articles


class DualProviderAI:
    """Batched + parallel dual-provider processing."""

    def __init__(self):
        self.providers = [p for p in (GroqProvider(), GeminiProvider(), OpenRouterProvider()) if p.available]
        self.stats = {"summarized": 0, "translated": 0, "failed": 0}
        self.lock = threading.Lock()

    def _try_providers(self, task, arts, max_rounds=5, deadline=None):
        """Run a batch task on providers until one succeeds."""
        for round_no in range(max_rounds):
            if deadline is not None and time.time() > deadline:
                return None, None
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
                if deadline is not None and time.time() > deadline:
                    return None, None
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
            if a.get("cat_hint") == "pakistan":
                a["category"] = "pakistan"  # Pakistani outlet hint wins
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
                if not a.get("title_ur"):  # R6: preserve original title
                    a["title_ur"] = a.get("title")
                a["title"] = t
                if it.get("summary"):
                    a["summary"] = it["summary"]
                a["translated"] = True
                with self.lock:
                    self.stats["translated"] += 1

    def process_batch(self, batch, deadline=None):
        """Process one batch: translate (if needed) + summarize, both failover-safe."""
        # translation pass for non-English batches
        if any(not _is_english(a["title"]) for a in batch):
            _, items = self._try_providers(
                lambda p, b: p.translate_batch(b), batch, deadline=deadline)
            if items:
                self._apply_translation(batch, items)

        # summary pass
        _, items = self._try_providers(
            lambda p, b: p.summarize_batch(b), batch, deadline=deadline)
        if items:
            self._apply_summary(batch, items)
        else:
            with self.lock:
                self.stats["failed"] += len(batch)
        return batch

    def process_all(self, articles, progress_cb=None, deadline=None):
        total = len(articles)
        batches = [articles[i:i + BATCH_SIZE] for i in range(0, total, BATCH_SIZE)]
        done = 0
        with ThreadPoolExecutor(max_workers=WORKERS) as ex:
            futures = {ex.submit(self.process_batch, b, deadline): b for b in batches}
            for fut in as_completed(futures):
                done += len(futures[fut])
                if progress_cb:
                    progress_cb(done, total, dict(self.stats))
        # keyword fallback for anything the AI could not process
        for a in articles:
            if not a.get("ai_processed"):
                a["category"] = _categorize_fallback(a["title"], a.get("summary"))
                if a.get("cat_hint") == "pakistan":
                    a["category"] = "pakistan"
                a.setdefault("importance", 5)
        return articles
