// Reality News — Vercel Cron Dispatcher
// Every 2 hours: sends a repository_dispatch command to GitHub,
// which runs the news pipeline (fetch → translate → Firestore + B2 + backup).
// Required Vercel env vars: GITHUB_TOKEN (PAT with repo scope), GITHUB_REPO (e.g. moaaazreal/Reality-News)

export default async function handler(req, res) {
  const token = process.env.GITHUB_TOKEN;
  const repo = process.env.GITHUB_REPO;

  if (!token || !repo) {
    return res.status(500).json({ error: "GITHUB_TOKEN / GITHUB_REPO not configured" });
  }

  try {
    const r = await fetch(`https://api.github.com/repos/${repo}/dispatches`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        event_type: "fetch-news",
        client_payload: { source: "vercel-cron", at: new Date().toISOString() },
      }),
    });

    if (r.status === 204 || r.status === 200) {
      return res.status(200).json({ ok: true, dispatched: true, at: new Date().toISOString() });
    }
    const text = await r.text();
    return res.status(r.status).json({ ok: false, error: text.slice(0, 300) });
  } catch (e) {
    return res.status(500).json({ ok: false, error: String(e).slice(0, 300) });
  }
}
