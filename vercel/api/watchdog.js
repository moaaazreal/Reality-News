// Reality News — Watchdog v1 (owner spec, Dec 2026)
// HOBBY-LEGAL hourly scheduler backstop:
//   24 once-per-day cron entries (vercel.json) invoke this endpoint every hour.
//   Each invocation checks: "did GitHub dispatch the pipeline recently?"
//   - a run is in_progress/queued  -> do nothing
//   - last run started < 5h ago    -> GitHub is on schedule -> do nothing
//   - last run started >= 5h ago   -> GitHub cron missed it -> dispatch NOW
//
// Free tier math: 24 function invocations/day (Hobby includes generous
// function usage), zero paid services. Concurrency group in the workflow
// prevents any duplicate run if timing drifts.
//
// Env: GITHUB_TOKEN, GITHUB_REPO, OWNER_DISPATCH_SECRET (manual calls)

export default async function handler(req, res) {
  const token = process.env.GITHUB_TOKEN;
  const repo = process.env.GITHUB_REPO;
  const ownerSecret = process.env.OWNER_DISPATCH_SECRET;

  if (!token || !repo) {
    return res.status(500).json({ error: "GITHUB_TOKEN / GITHUB_REPO not configured" });
  }
  const q = new URL(req.url, `https://${req.headers.host}`).searchParams;
  const secret = q.get("secret") || req.headers["x-dispatch-secret"] || "";
  const isCron = req.headers["x-vercel-cron"] !== undefined;
  if (!isCron && (!ownerSecret || secret !== ownerSecret)) {
    return res.status(401).json({ error: "Unauthorized watchdog call" });
  }

  const H = { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json" };
  const WINDOW_HOURS = 5; // schedule is 6h; 1h-early detection per owner spec
  const out = { checked_at: new Date().toISOString(), action: "none" };

  try {
    const r = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/live-news.yml/runs?per_page=5`,
      { headers: H }
    );
    if (!r.ok) return res.status(502).json({ ok: false, error: "runs list failed: " + r.status });
    const data = await r.json();
    const runs = data.workflow_runs || [];
    out.latest_run_status = runs.length ? runs[0].status : "none";
    out.latest_run_started = runs.length ? runs[0].run_started_at : "none";

    // 1) a run is already active — GitHub is working
    if (runs.some((x) => x.status === "in_progress" || x.status === "queued")) {
      out.action = "skip_running";
      return res.status(200).json(out);
    }

    // 2) last run within the 5h window — GitHub cron fired on time
    if (runs.length) {
      const started = new Date(runs[0].run_started_at).getTime();
      const ageH = (Date.now() - started) / 3600000;
      out.age_hours = Math.round(ageH * 10) / 10;
      if (ageH < WINDOW_HOURS) {
        out.action = "skip_on_schedule";
        return res.status(200).json(out);
      }
    }

    // 3) GitHub missed it — dispatch immediately
    const d = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/live-news.yml/dispatches`,
      {
        method: "POST",
        headers: { ...H, "Content-Type": "application/json" },
        body: JSON.stringify({ ref: "main" }),
      }
    );
    if (d.status === 204) {
      out.action = "dispatched_backup";
      out.dispatched_at = new Date().toISOString();
      return res.status(200).json(out);
    }
    out.action = "dispatch_failed";
    out.error = (await d.text()).slice(0, 200);
    return res.status(502).json(out);
  } catch (e) {
    return res.status(500).json({ ok: false, error: String(e).slice(0, 300) });
  }
}
