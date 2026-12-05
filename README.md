# Reality News

**Live News. Historical Knowledge.**

Reality Corporation's independent digital news platform — Blueprint v7.0, production architecture.

## Production Architecture

```
Vercel (cron, every 2h)  ──▶  GitHub Actions  ──▶  Python pipeline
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

- **Netlify** — frontend only (publish dir: `frontend/`). No Python runs here.
- **Vercel** — invisible cron dispatcher (`vercel/`): every 2 hours sends `repository_dispatch: fetch-news` to GitHub.
- **GitHub Actions** — `.github/workflows/update-news.yml`: fetches news from APIs, translates non-English stories via Groq, AI summarizes, uploads images to B2, writes everything to Firestore, and commits a JSON backup to this private repo.
- **Firebase Firestore** — primary data store (`news_data`, `archive_data`, `meta` collections). Frontend reads directly from Firestore.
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

1. **GitHub repo** (`moaaazreal/Reality-News`, private): push this project; add Secrets — GROQ_API_KEY_1..3, NEWSAPI_KEY, APITUBE_KEY, NEWSDATA_KEY, FREENEWSAPI_KEY, WORLDNEWSAPI_KEY, B2_KEY_ID, B2_APP_KEY, B2_BUCKET_NAME, B2_BUCKET_ID, FIREBASE_SERVICE_ACCOUNT_JSON.
2. **Netlify**: deploy `frontend/` as publish dir.
3. **Vercel**: deploy `vercel/` folder; set env vars GITHUB_TOKEN + GITHUB_REPO. Note: Vercel Hobby plan limits crons to once per day — the GitHub Actions schedule backup (every 2h) covers this.
4. **Firestore rules**: `firebase deploy --only firestore:rules` (public read on news_data/archive_data/meta).
5. **Cloudflare**: point the domain at Netlify via proxy.

## Features (fully active)

- Live/breaking/trending news, 16 categories, search, PWA + offline, smart IndexedDB loading with manifest versioning
- Archive: topics, timelines, years, decades, historical events
- Reality Auth sign-in UI with local accounts (SSO-ready via `RN_CONFIG.AUTH_URL`)
- My News / My Library / My Activity / Profile preferences
- Adsterra ads (labelled placements), dark/light themes (default light)
- All news stored in English (auto-translated)
