"""Reality News — Processing: normalization validation, deduplication, retention."""

import re
from datetime import datetime, timedelta, timezone


def _is_english(text):
    """Shared language detection (stopword-based) — same logic as ai.processor."""
    from ai.processor import _is_english as _detect
    return _detect(text)


def normalize(articles):
    """Validate + clean raw articles. Non-English records are flagged for
    translation (dropped later if translation fails)."""
    valid = []
    seen_ids = set()
    for a in articles:
        if not a or not a.get("title") or not a.get("url"):
            continue
        if not _is_english(a["title"]):
            a["needs_translation"] = True
        if not a.get("published_at"):
            a["published_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        a["title"] = re.sub(r"\s+", " ", a["title"]).strip()[:200]
        if a["url"].startswith("http") and a["id"] not in seen_ids:
            seen_ids.add(a["id"])
            valid.append(a)
    return valid


def _tokens(s):
    return set(re.findall(r"[a-z]{3,}", (s or "").lower())) - {
        "the", "and", "for", "with", "from", "that", "this", "have", "has",
        "will", "after", "over", "into", "says", "new", "are", "was", "were",
    }


def deduplicate(articles):
    """Remove duplicates by URL and fuzzy title similarity."""
    out = []
    seen_urls = set()
    seen_tokens = []  # (token_set, article)
    for a in articles:
        url = a["url"].split("?")[0].lower()
        if url in seen_urls:
            continue
        toks = _tokens(a["title"])
        dup = False
        for prev_toks, _prev in seen_tokens:
            if not toks or not prev_toks:
                continue
            inter = len(toks & prev_toks)
            union = len(toks | prev_toks)
            if union and inter / union >= 0.62:
                dup = True
                break
        if dup:
            continue
        seen_urls.add(url)
        seen_tokens.append((toks, a))
        out.append(a)
    return out


def retain(articles, max_count=200, max_age_days=4, per_source_cap=40, pakistan_min=30):
    """Published-set selection (owner rules, Dec 2026):
    1. PAKISTANI OUTLETS GUARANTEED — at least `pakistan_min` slots go to
       Pakistani articles (cat_hint or Pakistani source name), so high-volume
       foreign feeds can never empty the Pakistan section again
       (Dec 13: Reuters Tech alone took 87/120 slots, Pakistan = 0).
    2. EVERY CATEGORY GUARANTEED — each valid category gets at least 1 slot
       whenever such articles exist in the collected pool.
    3. NO SOURCE FLOOD — a single source may occupy at most `per_source_cap`
       slots (Reuters' 100-item RSS previously flooded the whole set).
    Remaining slots: newest-first. All articles must be within max_age_days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    def parse(a):
        try:
            d = datetime.fromisoformat(a["published_at"].replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d
        except Exception:
            return datetime.now(timezone.utc)
    fresh = [a for a in articles if parse(a) >= cutoff]
    fresh.sort(key=parse, reverse=True)
    # NOTE: no early return when the pool is small — the diversity guarantees
    # below (Pakistan minimum, per-category minimum, per-source cap) apply
    # unconditionally, not only when the pool exceeds max_count.

    pak_source_keys = ("dawn", "tribune", "the nation", "nation", "business recorder",
                       "brecorder", "urdupoint", "qaumi awaz", "daily pakistan",
                       "google news pk", "gnews-pk", "dailypakistan")

    def is_pakistani(a):
        if a.get("cat_hint") == "pakistan" or a.get("category") == "pakistan":
            return True
        src = (a.get("source") or "").lower()
        return any(k in src for k in pak_source_keys)

    chosen, chosen_ids, src_count = [], set(), {}

    def take(a):
        chosen.append(a)
        chosen_ids.add(a["id"])
        src_count[a["source"]] = src_count.get(a["source"], 0) + 1

    def cap_ok(a):
        return src_count.get(a["source"], 0) < per_source_cap

    # 1) Pakistani guarantee (freshest Pakistani articles first)
    for a in fresh:
        if sum(1 for c in chosen if is_pakistani(c)) >= pakistan_min:
            break
        if a["id"] not in chosen_ids and is_pakistani(a) and cap_ok(a):
            take(a)

    # 2) every category at least one article (when available)
    try:
        from ai.processor import VALID_CATEGORIES
    except Exception:
        VALID_CATEGORIES = []
    have_cats = {c.get("category") for c in chosen}
    for cat in VALID_CATEGORIES:
        if cat in have_cats:
            continue
        for a in fresh:
            if a["id"] not in chosen_ids and a.get("category") == cat and cap_ok(a):
                take(a)
                break

    # 3) fill remaining slots, newest-first, respecting the per-source cap.
    # (No overflow beyond the cap: a diverse 150-article set is worth more to
    # the owner than a flooded 200-article set — Pakistan/categories stay visible.)
    for a in fresh:
        if len(chosen) >= max_count:
            break
        if a["id"] not in chosen_ids and cap_ok(a):
            take(a)

    chosen.sort(key=parse, reverse=True)
    return chosen
