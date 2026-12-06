"""Reality News — Tavily Client (web research discovery)
Blueprint Section 8: primary web search for live/article/archive research.
Basic search by default; advanced only for high-priority research."""

import os
import time

import requests

TAVILY_URL = "https://api.tavily.com/search"
TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"


class TavilyClient:
    def __init__(self):
        self.key = os.environ.get("TAVILY_API_KEY", "")
        self.available = bool(self.key)

    def search(self, query, advanced=False, max_results=5,
               days=None, include_domains=None, topic="general"):
        """Returns list of results: {title, url, content, score, published_date}."""
        if not self.available:
            return []
        payload = {
            "api_key": self.key,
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
        try:
            r = requests.post(TAVILY_URL, json=payload, timeout=30)
            if r.status_code == 429:
                time.sleep(5)
                return []
            r.raise_for_status()
            return r.json().get("results", [])
        except Exception:
            return []

    def extract(self, urls):
        """Secondary extraction fallback (Firecrawl primary). Returns {url: raw_content}."""
        if not self.available or not urls:
            return {}
        try:
            r = requests.post(TAVILY_EXTRACT_URL, timeout=40, json={
                "api_key": self.key, "urls": urls})
            if not r.ok:
                return {}
            out = {}
            for item in r.json().get("results", []):
                out[item.get("url")] = item.get("raw_content") or ""
            return out
        except Exception:
            return {}
