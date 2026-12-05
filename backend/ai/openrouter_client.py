"""Reality News — OpenRouter Client (translation + summary polish)
Flow: Groq generates the raw summary -> OpenRouter improves it and converts
everything to English. 2 API keys with rotation on 429/errors."""

import json
import os
import re

import requests

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
KEY_ENVS = ["OPENROUTER_API_KEY_1", "OPENROUTER_API_KEY_2"]

# Free + fast + lightweight; fallback is the alternate free model
MODELS = ["google/gemma-4-31b-it:free", "google/gemma-4-26b-a4b-it:free"]


class OpenRouterClient:
    def __init__(self, model=MODELS[0], fallback_model=MODELS[1]):
        self.keys = [os.environ.get(k) for k in KEY_ENVS if os.environ.get(k)]
        self.key_idx = 0
        self.model = model
        self.fallback_model = fallback_model
        self.available = bool(self.keys)

    def _chat(self, messages, max_tokens=400):
        if not self.available:
            raise RuntimeError("No OpenRouter keys configured")
        last_err = None
        for attempt in range(len(self.keys)):
            key = self.keys[self.key_idx]
            model = self.model if attempt == 0 else self.fallback_model
            try:
                r = requests.post(OPENROUTER_URL, timeout=45, headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                }, json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": 0.1,
                })
                if r.status_code in (429, 401, 403):
                    self.key_idx = (self.key_idx + 1) % len(self.keys)
                    last_err = f"HTTP {r.status_code}"
                    continue
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"]
            except requests.RequestException as e:
                last_err = str(e)
                self.key_idx = (self.key_idx + 1) % len(self.keys)
        raise RuntimeError(f"OpenRouter unavailable: {last_err}")

    def _parse_json(self, content):
        content = re.sub(r"```(json)?", "", content).strip()
        return json.loads(content)

    def improve_summary(self, title, summary):
        """Polish an existing (Groq-generated) summary: clear, natural,
        newspaper-style English. Meaning preserved."""
        prompt = f"""Rewrite this news summary in clean, natural newspaper English.
Rules: preserve exact meaning, no new facts, 3-4 sentences maximum.
Return STRICT JSON only: {{"summary": "..."}}

TITLE: {title}
SUMMARY: {summary[:900]}"""
        try:
            data = self._parse_json(self._chat([{"role": "user", "content": prompt}]))
            s = (data.get("summary") or "").strip()
            return s if s else None
        except Exception:
            return None

    def to_english(self, title, summary=""):
        """Convert a non-English headline/summary to English. Returns (title_en, summary_en) or None."""
        prompt = f"""Translate this news headline and summary into English.
Rules: preserve the exact meaning, no added facts, natural newspaper-style English.
Return STRICT JSON only: {{"title": "...", "summary": "..."}}

HEADLINE: {title}
SUMMARY: {summary[:800]}"""
        try:
            data = self._parse_json(self._chat([{"role": "user", "content": prompt}]))
            t = (data.get("title") or "").strip()
            if not t:
                return None
            return (t, (data.get("summary") or "").strip())
        except Exception:
            return None
