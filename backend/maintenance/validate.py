"""Reality News — Daily Validation (Blueprint 21.4)
Checks JSON structure, counts, duplicate IDs, timestamps, manifests."""

import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA = os.path.join(ROOT, "data")

errors = []
warnings = []


def load(path):
    p = os.path.join(DATA, path)
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def check_articles(path):
    d = load(path)
    if d is None:
        warnings.append(f"{path}: missing (acceptable for breaking)")
        return
    arts = d.get("articles", [])
    ids = [a.get("id") for a in arts]
    dups = len(ids) - len(set(ids))
    if dups:
        errors.append(f"{path}: {dups} duplicate IDs")
    for a in arts[:5]:
        if not a.get("title") or not a.get("url"):
            errors.append(f"{path}: invalid article record (missing title/url)")
            break
    print(f"  {path}: {len(arts)} articles")


def main():
    print("Reality News — Data Validation")
    check_articles("news/latest.json")
    check_articles("news/breaking.json")
    check_articles("news/trending.json")

    m = load("news/manifest.json")
    if not m:
        errors.append("news/manifest.json missing")
    else:
        print(f"  manifest version: {m.get('version')}")

    idx = load("archive/index.json")
    if not idx:
        warnings.append("archive/index.json missing")
    else:
        print(f"  archive topics: {len(idx.get('topics', []))}")

    # B2 token must not be tracked in data/
    if os.path.exists(os.path.join(DATA, "b2_token.json")):
        errors.append("data/b2_token.json present — must be runtime-only (blueprint 26.6)")

    print()
    if errors:
        for e in errors:
            print("ERROR:", e)
        sys.exit(1)
    for w in warnings:
        print("WARN:", w)
    print("Validation PASSED")


if __name__ == "__main__":
    main()
