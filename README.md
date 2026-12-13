# Reality News

**Live News. Historical Knowledge.**

Reality Corporation's independent digital news platform — Blueprint v7.0, production architecture.

## Production Architecture

```
GitHub Actions (schedule cron, every 4h)  ──▶  Python pipeline
                                                        │
        ┌───────────────────────────────────────────────┤
        ▼                    ▼                          ▼
   Firestore            Backblaze B2              data/ backup JSON
 (news + archive)        (images)               (commit to private repo)
        │
        ▼
   Netlify frontend (static HTML/CSS/JS) ── reads Firestore + B2 directly
        ▲
   Cloudflare (DNS/proxy protection in front of Netlify)
```

- **GitHub Actions** — `.github/workflows/live-news.yml`: the ONLY automated trigger (scheduled cron every 4 hours, PKT-aligned, plus manual `workflow_dispatch`). Fetches news from APIs/RSS, AI processes (weighted 3-provider lanes), generates full article details, uploads images to B2, writes everything to Firestore, and commits a JSON backup to this repo. (Vercel dispatcher/watchdog was permanently removed in Dec 2026 per owner decision.)
- **Netlify** — frontend only (publish dir: `frontend/`). No Python runs here; no auto-deploy on data updates.
- **Firebase Firestore** — primary data store (`news_data`, `article_details`, `archive_data`, `meta` collections). Frontend reads directly from Firestore.
- **Backblaze B2** — image storage (bucket `RealityNews`, private; 7-day download authorization tokens refreshed per run).
- **Cloudflare** — protection layer (proxy/CDN in front of the frontend domain).

## Local preview

`start-server.bat` — starts local server (port 8000), opens browser. Auto-runs the collector if no data exists yet.
`collect-news.bat` — manually refresh news + archive data.

## Backend (manual run)

```bash
cd backend
pip install -r requirements.txt
python live/main.py        # live news: collect → translate → AI → B2 → Firestore → JSON
python archive/main.py     # archive: GDELT discovery → Firestore → JSON
```

Secrets live in `backend/.env` (gitignored). For Firestore writes, generate a service account key and set `GOOGLE_APPLICATION_CREDENTIALS`.

## Deployment checklist

1. **GitHub repo** (`moaaazreal/Reality-News`): push this project; add Secrets — GROQ_API_KEY_1..4, GEMINI_API_KEY_1..4, OPENROUTER_API_KEY_1..4, NEWSAPI_KEY, APITUBE_KEY, NEWSDATA_KEY, WORLDNEWSAPI_KEY, TAVILY_API_KEY, FIRECRAWL_API_KEY, B2_KEY_ID, B2_APP_KEY, B2_BUCKET_NAME, B2_BUCKET_ID, B2_ARCHIVE_*, FIREBASE_SERVICE_ACCOUNT_JSON.
2. **Netlify**: deploy `frontend/` as publish dir (manual, code changes only).
3. **GitHub Actions**: scheduled workflow runs automatically every 4 hours — no dispatcher service needed.
4. **Firestore rules**: `firebase deploy --only firestore:rules` (public read on news_data/archive_data/meta).
5. **Cloudflare**: point the domain at Netlify via proxy.

## Features (fully active)

- Live/breaking/trending news, 16 categories, search, PWA + offline, smart IndexedDB loading with manifest versioning
- Archive: topics, timelines, years, decades, historical events
- Reality Auth sign-in UI with local accounts (SSO-ready via `RN_CONFIG.AUTH_URL`)
- My News / My Library / My Activity / Profile preferences
- Adsterra ads (labelled placements), dark/light themes (default light)
- All news stored in English (auto-translated)
