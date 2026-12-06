"""Reality News — Weekly Maintenance (Blueprint 21.4)
Review stale files, token expiry, backup presence."""

import json
import os
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA = os.path.join(ROOT, "data")


def main():
    print("Reality News — Weekly Maintenance Review")
    # 1. token expiry review (runtime location)
    tok_path = os.path.join(ROOT, ".secrets", "b2_token.json")
    if os.path.exists(tok_path):
        with open(tok_path, "r", encoding="utf-8") as f:
            tok = json.load(f)
        exp = tok.get("expires_at", 0)
        days_left = (exp - time.time()) / 86400
        state = "OK" if days_left > 2 else "EXPIRING SOON — next pipeline run refreshes"
        print(f"  B2 download token: {days_left:.1f} days left ({state})")
    else:
        print("  B2 download token: not present (next run generates)")

    # 2. backup presence
    for f in ["news/latest.json", "news/breaking.json", "news/trending.json",
              "news/sections.json", "news/manifest.json", "pipeline-status.json"]:
        p = os.path.join(DATA, f)
        age_h = (time.time() - os.path.getmtime(p)) / 3600 if os.path.exists(p) else -1
        print(f"  backup {f}: {'missing!' if age_h < 0 else f'{age_h:.1f}h old'}")

    # 3. checkpoint review
    cp = os.path.join(DATA, "archive", "checkpoints", "checkpoint.json")
    print(f"  archive checkpoint: {'present' if os.path.exists(cp) else 'missing'}")

    print("\nMaintenance review complete.")


if __name__ == "__main__":
    main()
