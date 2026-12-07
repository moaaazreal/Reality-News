"""Reality News — Content Safety Filter (owner requirement, Dec 2026)
NO adult/abusive/explicit wording anywhere on the site. AI prompts instruct
family-friendly phrasing, and this module does a final pass: any flagged
term is replaced with its milder professional equivalent before publishing.
Failure of this filter must never crash the pipeline."""

import re

# Strong → mild professional replacement map (kept professional, not gratuitous).
# Extend as needed; matching is case-insensitive whole-word.
REPLACEMENTS = {
    # explicit sexual terms
    "porn": "adult-content",
    "pornography": "adult-content",
    "pornographic": "adult-content",
    "xxx": "adult-rated",
    "sex tape": "inappropriate recording",
    "nude": "unclothed",
    "nudes": "inappropriate images",
    "naked": "unclothed",
    "explicit": "graphic",
    "sexual assault": "assault",
    "sexual abuse": "abuse",
    "rape": "assault",
    "raped": "assaulted",
    "prostitute": "sex-worker (alleged)",
    "prostitution": "alleged solicitation",
    "brothel": "illegal establishment",
    "orgy": "gathering scandal",
    "explicit photos": "inappropriate images",
    "leaked photos": "unauthorised images",
    # violence-adjacent softening
    "brutally murdered": "killed",
    "brutally killed": "killed",
    "massacre": "mass killing",
    "slaughtered": "killed",
    "beheaded": "killed",
    "execution-style": "targeted",
    "gore": "graphic aftermath",
    # profanity (blocked outright, replaced)
    "fuck": "f-word",
    "fucking": "freaking",
    "shit": "mess",
    "bullshit": "nonsense",
    "bitch": "disputed figure",
    "asshole": "controversial figure",
    "bastard": "controversial figure",
    "damn": "darn",
    "bastards": "controversial figures",
    "whore": "disputed figure",
    "slut": "disputed figure",
    "dick": "f-word",
    "cock": "f-word",
    "pussy": "f-word",
    "cunt": "f-word",
}

# Words that should never appear at all — article title gets rewritten politely
HARD_BLOCK = {"cunt", "pussy"}


def _build_pattern(word):
    return re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE)


def clean_text(text):
    """Apply replacement map to a text field. Returns (clean_text, hits)."""
    if not text or not isinstance(text, str):
        return text, 0
    hits = 0
    out = text
    for word, mild in REPLACEMENTS.items():
        pat = _build_pattern(word)
        matches = pat.findall(out)
        if matches:
            hits += len(matches)
            out = pat.sub(mild, out)
    return out, hits


def clean_article(article):
    """Clean one article dict in place. Returns hit count."""
    total = 0
    for field in ("title", "summary", "event"):
        cleaned, n = clean_text(article.get(field))
        if n:
            article[field] = cleaned
            total += n
    # detail fields if present (full coverage A-Z)
    for field in ("detail_main", "detail", "full_details", "overview"):
        if isinstance(article.get(field), dict):
            for k, v in list(article[field].items()):
                if isinstance(v, str):
                    cleaned, n = clean_text(v)
                    if n:
                        article[field][k] = cleaned
                        total += n
        elif isinstance(article.get(field), str):
            cleaned, n = clean_text(article[field])
            if n:
                article[field] = cleaned
                total += n
    return total


def filter_articles(articles):
    """Final safety pass over a list. Returns (articles, total_hits)."""
    total = 0
    for a in articles or []:
        total += clean_article(a)
    return articles, total
