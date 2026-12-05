"""Reality News — Groq AI Client (key rotation + AI processing)
Capabilities: summary generation, categorization, event extraction, importance scoring.
Safety rules: no unsupported facts, preserve meaning, fallback to original metadata on failure."""

import json
import os
import re
import time

import requests

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

KEY_ENVS = ["GROQ_API_KEY_1", "GROQ_API_KEY_2", "GROQ_API_KEY_3"]

VALID_CATEGORIES = [
    "world", "pakistan", "politics", "technology", "ai", "business", "economy",
    "science", "space", "health", "environment", "sports", "education",
    "entertainment", "gaming", "security",
]


class GroqClient:
    def __init__(self, model="openai/gpt-oss-20b", fallback_model="openai/gpt-oss-120b", temperature=0.2):
        self.keys = [os.environ.get(k) for k in KEY_ENVS if os.environ.get(k)]
        self.key_idx = 0
        self.model = model
        self.fallback_model = fallback_model
        self.temperature = temperature
        self.available = bool(self.keys)

    def _chat(self, messages, max_tokens=350):
        if not self.available:
            raise RuntimeError("No Groq keys configured")
        last_err = None
        for attempt in range(len(self.keys)):
            key = self.keys[self.key_idx]
            try:
                r = requests.post(GROQ_URL, timeout=30, headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                }, json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": self.temperature,
                    "max_tokens": max_tokens,
                })
                if r.status_code == 429 or r.status_code == 401:
                    # rate-limited / invalid key -> rotate
                    self.key_idx = (self.key_idx + 1) % len(self.keys)
                    last_err = f"HTTP {r.status_code}"
                    continue
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except requests.RequestException as e:
                last_err = str(e)
                self.key_idx = (self.key_idx + 1) % len(self.keys)
        raise RuntimeError(f"Groq unavailable (all keys): {last_err}")

    def translate_to_english(self, title, summary=""):
        """Translate a non-English headline/summary to English. Returns (title_en, summary_en) or None."""
        prompt = f"""Translate this news headline and summary into English.
Rules: Preserve the exact meaning. Do NOT add facts. Natural newspaper-style English.
Return STRICT JSON only: {{"title": "...", "summary": "..."}}

HEADLINE: {title}
SUMMARY: {summary[:800]}"""
        try:
            content = self._chat([{"role": "user", "content": prompt}], max_tokens=400)
            content = re.sub(r"```(json)?", "", content).strip()
            data = json.loads(content)
            t = (data.get("title") or "").strip()
            if not t:
                return None
            return (t, (data.get("summary") or "").strip())
        except Exception:
            return None

    def process_article(self, title, text, source_hint=""):
        """Returns dict: {summary, category, event, importance} or None on failure."""
        prompt = f"""You are a news processing assistant for Reality News.
Analyze this news article and return STRICT JSON only (no markdown):
{{"summary": "3-4 line factual summary in simple English based ONLY on the given text",
  "category": "one of: {', '.join(VALID_CATEGORIES)}",
  "event": "central event name in 2-5 words, or null",
  "importance": <integer 1-10, major international/national impact = 8-10>}}

Rules: Do NOT add facts not present in the text. Do NOT change the meaning. If unsure about category use "world".

SOURCE: {source_hint}
TITLE: {title}
TEXT: {text[:1200]}"""
        try:
            content = self._chat([{"role": "user", "content": prompt}])
            content = re.sub(r"```(json)?", "", content).strip()
            data = json.loads(content)
            cat = data.get("category", "world").lower()
            if cat not in VALID_CATEGORIES:
                cat = "world"
            imp = data.get("importance", 5)
            try:
                imp = max(1, min(10, int(imp)))
            except Exception:
                imp = 5
            return {
                "summary": (data.get("summary") or "").strip(),
                "category": cat,
                "event": data.get("event") or None,
                "importance": imp,
            }
        except Exception:
            return None


def keyword_categorize(title, summary, settings):
    """Fallback categorizer without AI."""
    text = (title + " " + summary).lower()
    scores = {}
    for cat, kws in settings.get("keyword_map", {}).items():
        s = sum(1 for kw in kws if kw in text)
        if s:
            scores[cat] = s
    if not scores:
        return "world"
    # Pakistan boost: national keywords dominate
    return max(scores, key=scores.get)
