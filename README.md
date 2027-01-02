# Reality News

**History in the Making.**

Reality Corporation's living history archive — archive-only era (Jan 2027).

## Production Architecture

```
GitHub Actions (4 scheduled runs/day, 6h timeout)  ──▶  Python archive pipeline
        │
        ├── Groq + OpenRouter  ── topic DISCOVERY (50 new topics per run)
        ├── Gemini             ── detail ENRICHMENT (700-word records)
        ├── Wikimedia Commons  ── licence-checked images
        │
        ├──▶  Firestore  (archive_data, meta, archive_search_queue)
        ├──▶  Backblaze B2 (RealityNewsArchive bucket — never auto-deleted)
        └──▶  data/ backup JSON (committed back to this repo)

Netlify frontend (static HTML/CSS/JS) ── reads Firestore + B2 directly
Cloudflare (DNS/proxy protection in front of Netlify)
```

- **GitHub Actions** — `.github/workflows/archive-pipeline.yml`: the ONLY automated
  trigger. 4 runs/day (PKT 00:00 / 06:00 / 12:00 / 18:00 → UTC 19 / 01 / 07 / 13),
  `timeout-minutes: 360`, **50 random topics per run**. Per-run work: search-queue
  keywords → re-update thin topics → 50 new random topics (discovery on
  **Groq + OpenRouter**, enrichment on **Gemini**) → image backfill + URL refresh →
  index/year/decade publish → JSON backup commit.
- **Netlify** — frontend only (publish dir: `frontend/`). Deploys only on CODE changes.
- **Firebase Firestore** — primary data store (`archive_data`, `meta`,
  `archive_search_queue`). The frontend reads directly from Firestore.
- **Backblaze B2** — image storage (private buckets; 7-day download tokens are
  rebuilt with every run so image URLs never go dead). Images are NEVER deleted.
- **Cloudflare** — protection layer in front of the frontend domain.

## Repository layout (cleaned Jan 2027)

```
backend/            archive pipeline (Python)
  archive/main.py   — the whole pipeline
  ai/processor.py   — Groq / OpenRouter / Gemini providers
  search/           — Tavily + Firecrawl web research (keyword queue)
  storage/b2_client.py — B2 upload / URL refresh / one-off purge
  firebase/firestore_client.py
frontend/           static site (Netlify publish dir)
data/               JSON backup of the archive (auto-committed by runs)
```

## Manual run

```bash
pip install -r backend/requirements.txt
python backend/archive/main.py              # full pipeline
python backend/archive/main.py --skip-random --skip-reupdate   # queue + publish only
python backend/archive/main.py --clear-buckets --image-force   # ONE-OFF bucket reset
```

Secrets live in `backend/.env` (gitignored) or GitHub repo Secrets.

## GitHub repo Secrets

GROQ_API_KEY_1..4, OPENROUTER_API_KEY_1..4, GEMINI_API_KEY_1..8,
TAVILY_API_KEY(+_2/_3), FIRECRAWL_API_KEY, B2_KEY_ID, B2_APP_KEY,
B2_BUCKET_NAME, B2_BUCKET_ID, B2_ARCHIVE_KEY_ID, B2_ARCHIVE_APP_KEY,
B2_ARCHIVE_BUCKET_NAME, B2_ARCHIVE_BUCKET_ID, FIREBASE_SERVICE_ACCOUNT_JSON.

(The news-provider keys — NEWSAPI_KEY, APITUBE_KEY, NEWSDATA_KEY,
FREENEWSAPI_KEY, WORLDNEWSAPI_KEY — are no longer used; the full provider
list with keys is archived in `Desktop/plans/reality news providers full list.txt`.)

## Frontend features

- Archive: topics, events, timelines, years & decades (1700 → today)
- ONE shared search function (homepage + REALIGORA): instant filter, and
  not-found topics join the pipeline research queue (Turnstile-protected)
- Firebase loading states: favicon-in-ring spinner everywhere data loads
- Adsterra ads: native banner + display banners in content and above the
  footer. Popunder & social bar are permanently disabled (owner decision).
- Anti-adblock popup: fires only on confirmed blocking (two-round bait probe
  + network probe — no false positives); full-viewport, blurred page behind,
  single "Reload Page" option.
- Reality Auth sign-in (SSO-ready), PWA + offline, dark/light themes
