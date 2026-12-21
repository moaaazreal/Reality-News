"""Reality News — Tavily Client (web research discovery)
Blueprint Section 8: primary web search for live/article/archive research.
Basic search by default; advanced only for high-priority research.

Dec 21: key pool with rotation — TAVILY_API_KEY (original) + TAVILY_API_KEY_2,
TAVILY_API_KEY_3 (added Dec 21 alongside, owner: never replace old keys).
A key that returns 429/quota errors is skipped for the rest of the run."""

import os
import time

import requests

TAVILY_URL = "https://api.tavily.com/search"
TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"


class TavilyClient:
    def __init__(self):
        self.keys = [os.environ.get(f"TAVILY_API_KEY_{i}", "").strip()
                     for i in (1, 2, 3)]
        self.keys = [k for k in self.keys if k]
        self.key_idx = 0
        self._dead = set()  # keys that hit a hard quota/auth error
        self.available = bool(self.keys)

    @property
    def key(self):
        """Current active key (back-compat for code reading .key)."""
        return self.keys[self.key_idx % len(self.keys)] if self.keys else ""

    def _rotate(self):
        self.key_idx = (self.key_idx + 1) % len(self.keys)

    def search(self, query, advanced=False, max_results=5,
               days=None, include_domains=None, topic="general"):
        """Returns list of results: {title, url, content, score, published_date}."""
        if not self.available:
            return []
        payload = {
            "query": query,
            "search_depth": "advanced" if advanced else "basic",
            "max_results": max_results,
            "include_answer": False,
            "topic": topic,
        }
        if days:
            payload["days"] = days
        if include_domains:
            payload["include_domains"] = include_domains
        for _ in range(len(self.keys)):
            key = self.key
            if key in self._dead:
                self._rotate()
                continue
            payload["api_key"] = key
            try:
                r = requests.post(TAVILY_URL, json=payload, timeout=30)
                if r.status_code == 429 or r.status_code in (401, 403):
                    # quota/billing exhausted or auth-bad on this key — kill it
                    # for this run and rotate to the next immediately
                    self._dead.add(key)
                    self._rotate()
                    continue
                r.raise_for_status()
                return r.json().get("results", [])
            except Exception:
                self._rotate()
        return []

    def extract(self, urls):
        """Secondary extraction fallback (Firecrawl primary). Returns {url: raw_content}."""
        if not self.available or not urls:
            return {}
        for _ in range(len(self.keys)):
            key = self.key
            if key in self._dead:
                self._rotate()
                continue
            try:
                r = requests.post(TAVILY_EXTRACT_URL, timeout=40, json={
                    "api_key": key, "urls": urls})
                if r.status_code in (401, 403):
                    self._dead.add(key)
                    self._rotate()
                    continue
                if not r.ok:
                    return {}
                out = {}
                for item in r.json().get("results", []):
                    out[item.get("url")] = item.get("raw_content") or ""
                return out
            except Exception:
                self._rotate()
        return {}
