"""Reality News — Daily Validation (Blueprint 21.4, Jan 2027 archive-only)
Checks archive index/topics/events JSON structure + counts + safety rules.
(News checks removed with the news system — owner order.)"""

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


def main():
    print("Reality News — Archive Data Validation")

    idx = load("archive/index.json")
    if not idx:
        errors.append("archive/index.json missing")
    else:
        topics = idx.get("topics", [])
        events = idx.get("events", [])
        print(f"  archive topics: {len(topics)}")
        print(f"  archive events: {len(events)}")
        slugs = [t.get("slug") for t in topics]
        dups = len(slugs) - len(set(slugs))
        if dups:
            errors.append(f"archive/index.json: {dups} duplicate topic slugs")

    tdir = os.path.join(DATA, "archive", "topics")
    if os.path.isdir(tdir):
        files = [f for f in os.listdir(tdir) if f.endswith(".json")]
        bad = 0
        for f in files:
            try:
                with open(os.path.join(tdir, f), "r", encoding="utf-8") as fh:
                    t = json.load(fh)
                if not t.get("name") or not t.get("slug"):
                    bad += 1
            except Exception:
                bad += 1
        print(f"  topic files: {len(files)} ({bad} invalid)")
        if bad:
            warnings.append(f"{bad} invalid topic files")
        if idx and len(idx.get("topics", [])) and len(files) < len(idx.get("topics", [])) // 2:
            warnings.append("topic files far fewer than index topics")
    else:
        warnings.append("data/archive/topics/ missing")

    edir = os.path.join(DATA, "archive", "events")
    if os.path.isdir(edir):
        n = len([f for f in os.listdir(edir) if f.endswith(".json")])
        print(f"  event files: {n}")
    else:
        warnings.append("data/archive/events/ missing")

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
