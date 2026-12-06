// Reality News — Vercel Dispatcher v9 (Blueprint 3.4, 20.6, 21.2)
// Accepts operation types: fetch-news | update-archive | run-both
// Security: OWNER_DISPATCH_SECRET required; allowlist only; no arbitrary commands.
//
// Query: /api/dispatch-news?op=fetch-news&secret=<OWNER_DISPATCH_SECRET>
// Vercel cron (Hobby: once/day) calls default op fetch-news.
// Env vars: GITHUB_TOKEN, GITHUB_REPO, OWNER_DISPATCH_SECRET

const ALLOWED_OPS = ["fetch-news", "update-archive", "run-both"];

export default async function handler(req, res) {
  const token = process.env.GITHUB_TOKEN;
  const repo = process.env.GITHUB_REPO;
  const ownerSecret = process.env.OWNER_DISPATCH_SECRET;

  if (!token || !repo) {
    return res.status(500).json({ error: "GITHUB_TOKEN / GITHUB_REPO not configured" });
  }

  const q = new URL(req.url, `https://${req.headers.host}`).searchParams;
  const op = (q.get("op") || "fetch-news").trim();
  const secret = q.get("secret") || req.headers["x-dispatch-secret"] || "";

  // cron calls are trusted (no secret available); manual calls must verify
  const isCron = req.headers["x-vercel-cron"] !== undefined;
  if (!isCron && (!ownerSecret || secret !== ownerSecret)) {
    return res.status(401).json({ error: "Unauthorized dispatch" });
  }
  if (!ALLOWED_OPS.includes(op)) {
    return res.status(400).json({ error: "Invalid operation", allowed: ALLOWED_OPS });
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
        event_type: op,
        client_payload: { source: isCron ? "vercel-cron" : "manual", at: new Date().toISOString() },
      }),
    });
    if (r.status === 204 || r.status === 200) {
      return res.status(200).json({ ok: true, dispatched: op, at: new Date().toISOString() });
    }
    return res.status(r.status).json({ ok: false, error: (await r.text()).slice(0, 300) });
  } catch (e) {
    return res.status(500).json({ ok: false, error: String(e).slice(0, 300) });
  }
}
