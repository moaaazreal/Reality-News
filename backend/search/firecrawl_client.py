"""Reality News — Firecrawl Client (content extraction)
Blueprint Section 9: scrape selected URLs into readable markdown, search fallback,
controlled crawl with strict limits. No paywall bypass, robots respected."""

import os
import time

import requests

FIRECRAWL_URL = "https://api.firecrawl.dev/v1"


class FirecrawlClient:
    def __init__(self):
        self.key = os.environ.get("FIRECRAWL_API_KEY", "")
        self.available = bool(self.key)

    def scrape(self, url, formats=("markdown",)):
        """Scrape one URL -> {markdown, metadata} or None."""
        if not self.available or not url:
            return None
        try:
            r = requests.post(f"{FIRECRAWL_URL}/scrape", timeout=45,
                              headers={"Authorization": f"Bearer {self.key}",
                                       "Content-Type": "application/json"},
                              json={"url": url, "formats": list(formats)})
            if r.status_code == 429:
                time.sleep(5)
                return None
            if not r.ok:
                return None
            data = r.json().get("data", {})
            return {
                "markdown": data.get("markdown") or "",
                "metadata": data.get("metadata") or {},
            }
        except Exception:
            return None

    def search(self, query, limit=5):
        """Search fallback when Tavily unavailable."""
        if not self.available:
            return []
        try:
            r = requests.post(f"{FIRECRAWL_URL}/search", timeout=40,
                              headers={"Authorization": f"Bearer {self.key}",
                                       "Content-Type": "application/json"},
                              json={"query": query, "limit": limit})
            if not r.ok:
                return []
            return [
                {"title": x.get("title", ""), "url": x.get("url", ""),
                 "content": (x.get("description") or x.get("markdown") or "")[:800]}
                for x in r.json().get("data", {}).get("web", []) or r.json().get("data", [])
                if isinstance(x, dict)
            ]
        except Exception:
            return []
