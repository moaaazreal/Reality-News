"""Reality News — Provider Manager
Decides: which provider available, rate-limited, failed; provider failover."""

import json
import os
import time

CONFIG_DIR = os.path.join(os.path.dirname(__file__), "..", "config")

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_providers():
    return load_json(os.path.join(CONFIG_DIR, "providers.json"))

def load_settings():
    return load_json(os.path.join(CONFIG_DIR, "settings.json"))

class ProviderManager:
    """Tracks provider health across a run; skips failing providers on retry."""

    def __init__(self):
        self.config = load_providers()
        self.status = {}  # provider_id -> {ok, failed, error, articles}

    def enabled(self):
        return [p for p in self.config.get("providers", []) if p.get("enabled")]

    def rss_feeds(self):
        return self.config.get("rss_feeds", [])

    @staticmethod
    def _sanitize_error(err):
        """Never store API keys in error strings (owner security rule)."""
        import re as _re
        if not err:
            return None
        return _re.sub(r"(apikey|api_key|key)=[A-Za-z0-9_\-]{8,}", r"\1=***", str(err))[:200]

    def record(self, pid, ok, count=0, error=None):
        self.status[pid] = {"ok": ok, "articles": count, "error": self._sanitize_error(error), "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    def report(self):
        return {"providers": self.status}

    def keys_for(self, pid):
        env = {
            "newsapi": "NEWSAPI_KEY",
            "worldnewsapi": "WORLDNEWSAPI_KEY",
            "apitube": "APITUBE_KEY",
            "newsdata": "NEWSDATA_KEY",
            "freenewsapi": "FREENEWSAPI_KEY",
        }
        k = os.environ.get(env.get(pid, ""), "")
        return k if k else None
