"""Reality News — Unified Web Research Manager
Blueprint Section 10: Tavily (discovery) -> URL selection -> Firecrawl (extraction)
-> source validation. Deduplication + quota-aware priority."""

import re

from search.firecrawl_client import FirecrawlClient
from search.quota_manager import QuotaManager
from search.tavily_client import TavilyClient


class ResearchManager:
    def __init__(self, allow_tavily=True):
        """Dec 21 owner rule: TAVILY KEYS ARE ARCHIVE-ONLY. The live-news
        pipeline (article_details) must pass allow_tavily=False so its research
        falls back to Firecrawl only; archive keyword-queue keeps full Tavily."""
        self.tavily = TavilyClient() if allow_tavily else None
        self.firecrawl = FirecrawlClient()
        self.quota = QuotaManager()
        self._seen_urls = set()

    def research(self, query, priority=3, max_sources=3, advanced=False, extract=True):
        """Returns {query, sources: [{url, title, content, domain}], engines_used}.
        priority: 1 (breaking) .. 7 (optional background)."""
        engines = []
        results = []

        # 1) Tavily search (primary discovery — archive only, see __init__)
        if self.tavily and self.tavily.available and self.quota.can_use("tavily", 2 if advanced else 1):
            results = self.tavily.search(query, advanced=advanced, max_results=max_sources + 2)
            self.quota.record("tavily", 2 if advanced else 1)
            if results:
                engines.append("tavily")

        # 2) Firecrawl search fallback
        if not results and self.firecrawl.available and self.quota.can_use("firecrawl"):
            raw = self.firecrawl.search(query, limit=max_sources)
            results = raw
            self.quota.record("firecrawl", 1)
            if results:
                engines.append("firecrawl-search")

        # 3) URL selection + dedup + validation
        selected = []
        for r in results:
            url = r.get("url") or ""
            if not url or url in self._seen_urls:
                continue
            if not self._valid_url(url):
                continue
            self._seen_urls.add(url)
            selected.append({
                "url": url,
                "title": (r.get("title") or "")[:200],
                "content": (r.get("content") or "")[:1200],
                "domain": self._domain(url),
            })
            if len(selected) >= max_sources:
                break

        # 4) Firecrawl extraction for top source (only high priority + quota allows)
        if extract and selected and priority <= 3 and self.firecrawl.available \
                and self.quota.can_use("firecrawl"):
            sc = self.firecrawl.scrape(selected[0]["url"])
            self.quota.record("firecrawl", 1)
            if sc and sc.get("markdown"):
                text = re.sub(r"\s+", " ", sc["markdown"])[:3000]
                selected[0]["content"] = text
                selected[0]["extracted"] = True
                engines.append("firecrawl-scrape")

        return {"query": query, "sources": selected, "engines_used": engines,
                "priority": priority}

    def _valid_url(self, url):
        if not url.startswith("http"):
            return False
        blocked = ("facebook.com", "twitter.com", "x.com/", "instagram.com", "tiktok.com")
        return not any(b in url for b in blocked)

    def _domain(self, url):
        m = re.search(r"https?://([^/]+)", url)
        return m.group(1).replace("www.", "") if m else ""
