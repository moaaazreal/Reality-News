"""Reality News — Research Quota Manager
Blueprint Section 10.6: track Tavily/Firecrawl monthly credit usage, enforce
priorities, stop providers at quota limits. Runtime-only state (not committed)."""

import json
import os
import time
from datetime import datetime, timezone

STATE_PATH = os.path.join(os.path.dirname(__file__), "..", "..", ".secrets", "research_quota.json")

FREE_LIMITS = {
    "tavily": 1000,     # monthly credits (basic=1, advanced=2)
    "firecrawl": 1000,  # monthly credits (~1 per page scrape)
}


def _month_key():
    return datetime.now(timezone.utc).strftime("%Y-%m")


class QuotaManager:
    def __init__(self):
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        self.state = self._load()

    def _load(self):
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("month") == _month_key():
                return d
        except Exception:
            pass
        return {"month": _month_key(), "tavily": {"used": 0}, "firecrawl": {"used": 0}}

    def _save(self):
        try:
            with open(STATE_PATH, "w", encoding="utf-8") as f:
                json.dump(self.state, f)
        except Exception:
            pass

    def remaining(self, provider):
        used = self.state.get(provider, {}).get("used", 0)
        return max(0, FREE_LIMITS.get(provider, 0) - used)

    def can_use(self, provider, cost=1):
        return self.remaining(provider) >= cost

    def record(self, provider, cost=1):
        p = self.state.setdefault(provider, {"used": 0})
        p["used"] += cost
        p["last_use"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self._save()

    def status(self):
        return {
            "tavily": {"used": self.state["tavily"]["used"], "limit": FREE_LIMITS["tavily"],
                       "remaining": self.remaining("tavily")},
            "firecrawl": {"used": self.state["firecrawl"]["used"], "limit": FREE_LIMITS["firecrawl"],
                          "remaining": self.remaining("firecrawl")},
        }
