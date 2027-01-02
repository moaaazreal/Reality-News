/* Reality News — Archive frontend renderer
   Pages: index / topics / years / search / topic / year / decade / timeline / timelines / events / event
   On-demand caching: archive_index pehle, topics/events view par download + IndexedDB save. */

document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;
  if (!page || !page.startsWith("archive")) return;
  const $ = (id) => document.getElementById(id);
  const U = RN_UI, A = RN_API, C = window.RN_CONFIG;

  async function getIndex() {
    try {
      const idx = await A.load("archive/index.json");
      await RN_DB.put("archive_index", "current", idx);
      return idx;
    } catch (e) {
      const c = await RN_DB.get("archive_index", "current");
      if (c) return c.value;
      return { topics: [], years: [], decades: [], events: [], timelines: [] };
    }
  }

  /* ===== missing-keyword queue (blueprint 14.1–14.6) + Turnstile bot gate =====
     Not-found searches join archive_search_queue after human verification.
     Next-cycle timer uses Pakistan Standard Time; 00:00 shows processing state. */
  let arcTurnstileToken = "";
  window.arcTurnstileDone = (token) => { arcTurnstileToken = token; };
  function loadTurnstileScript() {
    return new Promise((resolve) => {
      if (window.turnstile) return resolve();
      const s = document.createElement("script");
      s.src = "https://challenges.cloudflare.com/turnstile/v0/api.js";
      s.async = true;
      s.onload = () => resolve();
      s.onerror = () => resolve();
      document.head.appendChild(s);
    });
  }
  async function renderArcTurnstile(container, onDone) {
    /* Dec 22 fix: only ONE widget per page session — re-rendering on every
       keystroke stacked multiple "Verifying…" boxes (owner report). */
    if (arcTurnstileToken) { onDone(); return; }
    if (renderArcTurnstile._busy) return;
    renderArcTurnstile._busy = true;
    const CF = (window.RN_CONFIG.CLOUDFLARE) || {};
    if (!CF.TURNSTILE_ENABLED || !CF.TURNSTILE_SITE_KEY) { renderArcTurnstile._busy = false; onDone(); return; }
    await loadTurnstileScript();
    if (!window.turnstile) { renderArcTurnstile._busy = false; onDone(); return; }
    const el = document.createElement("div");
    container.appendChild(el);
    window.turnstile.render(el, {
      sitekey: CF.TURNSTILE_SITE_KEY, theme: "light", callback: (t) => {
        renderArcTurnstile._busy = false; arcTurnstileToken = t; onDone();
      },
    });
  }
  async function queueMissingKeyword(q, opts = {}) {
    const CF = (window.RN_CONFIG.CLOUDFLARE) || {};
    const turnstileOn = CF.TURNSTILE_ENABLED && CF.TURNSTILE_SITE_KEY;
    const norm = q.trim().toLowerCase().replace(/\s+/g, " ");
    let hash = 5381;
    for (let i = 0; i < norm.length; i++) hash = ((hash << 5) + hash + norm.charCodeAt(i)) >>> 0;
    const docId = "kw_" + hash.toString(16);
    const pkTime = new Date(new Date().setMinutes(60, 0, 0) + 5 * 3600000).toISOString().slice(11, 16);
    const wrap = document.createElement("div");
    wrap.className = "empty-state";
    wrap.innerHTML = '<div class="icon">🏛</div>' +
      (opts.skipHeading ? "" : '<h3>Sorry, this topic is not available in our Archive yet.</h3>') +
      '<div id="arc-instant-holder"></div>' +
      '<p>Your search has been recorded and will be processed during the next scheduled Archive update (every 4 hours, Pakistan time).</p>' +
      (turnstileOn ? '<div id="arc-turnstile-note" class="muted small">Complete the human verification box to submit this topic to the research queue.</div>' +
        '<div id="arc-turnstile-holder" style="display:inline-block;margin-top:8px"></div>' : "");
    /* queue write happens right away for non-turnstile mode; gated when turnstile is on */
    const writeQueue = async () => {
      try {
        const existing = await A.fsGet("archive_search_queue", docId);
        return existing ? true : await A.fsCreate("archive_search_queue", docId,
          { keyword: norm, request_count: 1, status: "pending", ...(arcTurnstileToken ? { turnstile_token: arcTurnstileToken } : {}) });
      } catch (e) { return false; }
    };
    /* Dec 21 INSTANT REFERENCE (owner): free knowledge FIRST — fetch a live
       Wikipedia summary/extract straight from the browser (CORS allowed, no
       key, no quota) so the visitor sees real content immediately instead of
       an empty "not available" state. The full 700-word Reality News record
       is still queued for the next scheduled pipeline run. */
    const renderInstantReference = async () => {
      const holder = document.getElementById("arc-instant-holder");
      if (!holder) return;
      try {
        const API = "https://en.wikipedia.org";
        const sr = await fetch(API + "/w/api.php?action=opensearch&search=" +
          encodeURIComponent(norm) + "&limit=1&namespace=0&format=json&origin=*").then((r) => r.json());
        const title = sr && sr[1] && sr[1][0];
        if (!title) return;
        const sum = await fetch(API + "/api/rest_v1/page/summary/" +
          encodeURIComponent(String(title).replace(/ /g, "_"))).then((r) => r.json());
        if (!sum || !sum.extract) return;
        let extract = String(sum.extract);
        try {
          const ex = await fetch(API + "/w/api.php?action=query&prop=extracts&explaintext=1" +
            "&exintro=1&titles=" + encodeURIComponent(String(title)) + "&format=json&origin=*").then((r) => r.json());
          const pages = ex && ex.query && ex.query.pages;
          if (pages) {
            const pk = Object.keys(pages)[0];
            if (pages[pk] && pages[pk].extract && pages[pk].extract.length > extract.length) {
              extract = String(pages[pk].extract);
            }
          }
        } catch (e2) { /* summary is enough */ }
        holder.innerHTML = '<div class="context-box" style="margin:12px 0"><h3>⚡ Instant Reference</h3>' +
          '<p style="color:var(--text-2)">' + U.esc(extract.slice(0, 1200)) + (extract.length > 1200 ? "…" : "") + "</p>" +
          '<p class="muted small">Reference content from <a href="' +
          (sum.content_urls && sum.content_urls.desktop ? sum.content_urls.desktop.page : "#") +
          '" target="_blank" rel="noopener">' + U.esc(String(title)) + " — Wikipedia</a> (CC BY-SA). " +
          "Your full Reality News archive record is being prepared by the research pipeline.</p></div>";
      } catch (e) { /* instant reference is best-effort */ }
    };
    setTimeout(() => {
      renderInstantReference();
      if (turnstileOn) {
        /* CRITICAL FIX (Dec 21): render the Turnstile widget only AFTER the
           caller has attached wrap to the DOM (a widget rendered into a
           detached node dies on innerHTML re-insertion — the callback never
           fires and the queue write never happens). */
        const holder = document.getElementById("arc-turnstile-holder");
        if (holder) renderArcTurnstile(holder, async () => {
          const note = document.getElementById("arc-turnstile-note");
          if (note) note.textContent = "✅ Verified — added to the research queue.";
          await writeQueue();
        });
      }
    }, 150);
    /* non-turnstile mode: queue write right away; turnstile mode: write is
       gated behind human verification (see deferred render above) */
    const queued = turnstileOn ? true : await writeQueue();
    const now = new Date();
    const next = new Date(now.getTime()); next.setMinutes(0, 0, 0); next.setHours(next.getHours() + 1);
    const msLeft = next - now;
    const hh = String(Math.floor(msLeft / 3600000)).padStart(2, "0");
    const mm = String(Math.floor((msLeft % 3600000) / 60000)).padStart(2, "0");
    const ss = String(Math.floor((msLeft % 60000) / 1000)).padStart(2, "0");
    const processing = mm === "59" && ss >= 50;
    const box = document.createElement("div");
    box.innerHTML = (turnstileOn ? "" : '<p>Your search has been ' + (queued ? "<b>added to our research queue</b>" : "recorded") + ".</p>") +
      (processing
        ? '<p style="color:var(--breaking)">⏳ We are processing previous queries. Please wait — this may take a few minutes.</p>'
        : '<p style="font-family:var(--font-head);font-size:18px">⏱ Next update in <b id="kw-timer">' + hh + ":" + mm + ":" + ss + "</b> (PKT ~" + pkTime + ")</p>");
    wrap.appendChild(box);
    return wrap.outerHTML;
  }

  /* ===== shared zero-result + research-queue flow (Jan 2027) =====
     ONE function used by EVERY archive search surface (homepage live
     search, REALIGORA filter, archive search page): when nothing matches,
     offer to add the topic to the pipeline research queue. */
  function renderZeroResultInto(q, container) {
    container.innerHTML =
      '<div class="result-count">0 historical records found</div>' +
      '<div class="empty-state" data-rn-zero-box><div class="icon">🏛</div>' +
      '<h3>Sorry, this topic is not available in our Archive yet.</h3>' +
      '<p>Add it to the research queue — the pipeline will prepare a full record during the next scheduled archive update.</p>' +
      '<button class="btn primary" data-rn-queue-btn>➕ Add "' + U.esc(q) + '" to research queue</button></div>' +
      '<div data-rn-queue-slot></div>';
    const btn = container.querySelector("[data-rn-queue-btn]");
    if (!btn) return;
    btn.onclick = async () => {
      btn.disabled = true;
      btn.textContent = "⏳ Preparing verification…";
      const zero = container.querySelector("[data-rn-zero-box]");
      if (zero) zero.remove();
      const slot = container.querySelector("[data-rn-queue-slot]");
      if (!slot) return;
      /* never leave the button stuck on "Preparing…" — 15s cap + error UI */
      let html = null;
      try {
        html = await Promise.race([
          queueMissingKeyword(q),
          new Promise((res) => setTimeout(() => res(null), 15000)),
        ]);
      } catch (e) { html = null; }
      if (html) { slot.innerHTML = html; return; }
      slot.innerHTML = '<div class="empty-state"><div class="icon">⚠</div>' +
        '<h3>Could not prepare the verification</h3>' +
        '<p>Check your connection and try again.</p>' +
        '<button class="btn primary" data-rn-queue-retry>↻ Try again</button></div>';
      const retry = container.querySelector("[data-rn-queue-retry]");
      if (retry) retry.onclick = () => { slot.innerHTML = ""; btn.onclick({}); };
    };
  }

  /* expose the keyword-queue flow so ANY archive page can reuse it */
  window.RN_ARC = { queueMissingKeyword, renderZeroResultInto };

  /* ===== archive index (Dec 22 owner spec: 10 topics + View All, live
     on-page search — NO separate search page navigation) ===== */
  if (page === "archive-index" || page === "archive-home") {
    /* archive-home = the site HOMEPAGE (Dec 23 archive-only redesign) — same
       sections, but links are relative to the site root, not /archive/ */
    const LP = page === "archive-home" ? "archive/" : "";

    getIndex().then((idx) => {
      const topics = idx.topics && idx.topics.length ? idx.topics : C.ARCHIVE_TOPICS;
      const years = idx.years || [];
      const decades = idx.decades || [];
      const events = idx.events || [];
      const st = idx.stats;

      /* hero stats chips */
      if (st) $("arch-stats").innerHTML =
        '<span class="stat-chip">📚 <b>' + (st.topics || topics.length) + '</b> topics</span>' +
        '<span class="stat-chip">✅ <b>' + (st.enriched_700w || 0) + '</b> fully enriched</span>' +
        '<span class="stat-chip">🗓 <b>' + (st.timeline_events || 0) + '</b> timeline events</span>' +
        '<span class="stat-chip">✍️ <b>' + Number(st.total_words || 0).toLocaleString() + '</b> words</span>';

      /* featured: ONLY 10 topic cards (full list lives on topics.html) */
      $("arch-topics").innerHTML = topics.slice(0, 10).map((t) =>
        '<a class="arch-topic-card" href="' + LP + 'topic.html?slug=' + encodeURIComponent(t.slug) + '">' +
        '<h3>' + U.esc(t.name) + '</h3>' +
        '<p>' + U.esc(t.overview || "Encyclopedia entry") + '</p>' +
        '<span class="open">Read Topic →</span></a>').join("");

      /* Dec 23: years are now 1700-2026 (300+) — too many for the index page;
         the full grouped browser lives on years.html. Decades section below. */
      $("arch-decades").innerHTML = decades.length ?
        decades.map((d) => '<a class="decade-card" href="' + LP + 'decade.html?d=' + encodeURIComponent(d.decade) + '"><h3>' + U.esc(d.decade) + "</h3><p>" + U.esc(d.overview || "Decade overview") + "</p></a>").join("")
        : '<div class="empty-state">Decade pages are being backfilled.</div>';

      $("arch-events").innerHTML = events.length ?
        '<div class="grid grid-3">' + events.slice(0, 6).map((e) =>
          '<div class="card"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "Historical") + "</span></div>" +
          '<h3 class="card-title"><a href="' + LP + 'event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
          '<p class="card-summary">' + U.esc(e.description || "") + "</p></div></div>").join("") + "</div>"
        : '<div class="empty-state">Historical events are being discovered — available soon.</div>';

      /* Dec 23 archive-only redesign: "From Today's News -> History" strip
         (homepage only) — reads news_data/history_feed written by the feeder */
      if (page === "archive-home") {
        A.fsGet("news_data", "history_feed").then((feed) => {
          const items = (feed && feed.items) || [];
          const sec = $("feed-section");
          if (!sec) return;
          if (!items.length) return;
          const catLabel = { "war-politics": "War & Politics", "disaster": "Disaster",
            "science-tech": "Science & Tech", "economy": "Economy",
            "culture": "Culture", "sports": "Sports" };
          sec.hidden = false;
          const note = $("feed-note");
          if (note) note.textContent = feed.note ||
            "Selected by the history editor from today's headlines. Full records appear once enrichment completes.";
          $("feed-grid").innerHTML = items.map((it) =>
            '<a class="feed-card" href="' + LP + 'topic.html?slug=' + encodeURIComponent(it.slug) + '">' +
            '<span class="badge cat">' + U.esc(catLabel[it.category] || "History") + "</span>" +
            "<h3>" + U.esc(it.title) + "</h3>" +
            "<p>" + U.esc(it.why || "") + "</p>" +
            (it.event_date ? "<small>📅 " + U.esc(it.event_date) + "</small>" : "") +
            "</a>").join("");
        }).catch(() => {});
      }

      /* live on-page search: typing filters archive right here — no navigation.
         Dec 22 fix: stale-guard (only the LATEST keystroke renders) + the
         research-queue / Turnstile flow is gated behind an explicit button so
         fast typing never stacks multiple verification boxes. */
      const resultsEl = $("arch-search-results"), mainEl = $("arch-main");
      const body = $("arch-search-body"), title = $("arch-search-title");
      let tmr = null, searchSeq = 0;

      const showDefault = () => {
        resultsEl.hidden = true; mainEl.hidden = false;
        $("arch-q").value = "";
      };
      $("arch-search-clear").addEventListener("click", showDefault);

      const topicCard = (t) =>
        '<div class="card"><div class="card-body"><div class="card-meta"><span class="badge cat">Topic</span></div>' +
        '<h3 class="card-title"><a href="' + LP + 'topic.html?slug=' + encodeURIComponent(t.slug) + '">' + U.esc(t.name) + "</a></h3>" +
        '<p class="card-summary">' + U.esc(t.overview || "") + "</p>" +
        '<div class="card-actions"><a class="chip-btn" href="' + LP + 'topic.html?slug=' + encodeURIComponent(t.slug) + '">Open Topic →</a></div></div></div>';

      const eventRow = (e) =>
        '<div class="row-item"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "Historical") + "</span></div>" +
        '<h3 class="card-title"><a href="' + LP + 'event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
        '<p class="card-summary">' + U.esc(e.description || "") + "</p>" +
        '<div class="card-actions"><a class="chip-btn" href="' + LP + 'event.html?slug=' + encodeURIComponent(e.slug) + '">Open Event →</a></div></div></div>';

      const doSearch = async (raw) => {
        const q = String(raw || "").trim().toLowerCase();
        if (q.length < 2) return showDefault();
        const seq = ++searchSeq;
        mainEl.hidden = true; resultsEl.hidden = false;
        title.textContent = 'Search — "' + q + '"';
        body.innerHTML = '<div class="empty-state"><div class="icon">🔎</div><h3>Searching the archive…</h3></div>';

        const thits = topics.filter((t) =>
          (t.name + " " + (t.overview || "")).toLowerCase().includes(q));
        const hits = events.filter((e) =>
          (e.title + " " + (e.description || "") + " " + (e.date || "")).toLowerCase().includes(q));
        const total = thits.length + hits.length;

        if (seq !== searchSeq) return; /* a newer keystroke superseded this search */

        if (!total) {
          /* shared zero-result state + research-queue flow (same function
             REALIGORA and the archive search page use) */
          renderZeroResultInto(q, body);
          return;
        }
        body.innerHTML =
          '<div class="result-count"><b>' + total + '</b> historical records found — ' +
          thits.length + ' topics · ' + hits.length + ' events</div>' +
          (thits.length ?
            '<div class="section-head"><h2>📚 Encyclopedia Topics (' + thits.length + ')</h2></div>' +
            '<div class="grid grid-3">' + thits.slice(0, 12).map(topicCard).join("") + "</div>" : "") +
          (hits.length ?
            '<div class="section-head" style="margin-top:16px"><h2>🗓 Historical Events (' + hits.length + ')</h2></div>' +
            '<div class="row-list">' + hits.slice(0, 20).map(eventRow).join("") + "</div>" : "");
      };

      $("arch-q").addEventListener("input", (e) => {
        clearTimeout(tmr);
        tmr = setTimeout(() => doSearch(e.target.value), 280);
      });
      $("arch-search").addEventListener("submit", (e) => {
        e.preventDefault();
        clearTimeout(tmr);
        doSearch($("arch-q").value);
      });
    });
  }

  /* ===== topics list ===== */
  else if (page === "archive-topics") {
    getIndex().then((idx) => {
      const topics = idx.topics && idx.topics.length ? idx.topics : C.ARCHIVE_TOPICS;
      $("topic-grid").innerHTML = topics.map((t) =>
        '<a class="topic-chip" href="topic.html?slug=' + encodeURIComponent(t.slug) + '">' + U.esc(t.name) + "<small>Topic Encyclopedia</small></a>").join("");
    });
  }

  /* ===== REALIGORA — merged events + topics page (Dec 23 owner rename) =====
     Owner spec: ONE combined list, NO events/topics sub-divisions */
  else if (page === "archive-realigora") {
    getIndex().then((idx) => {
      const topics = idx.topics && idx.topics.length ? idx.topics : C.ARCHIVE_TOPICS;
      const events = idx.events || [];
      const st = idx.stats;
      if (st) $("rig-stats").innerHTML =
        '<span class="stat-chip">📖 <b>' + (st.topics || topics.length) + '</b> topics</span>' +
        '<span class="stat-chip">🗓 <b>' + (st.timeline_events || 0) + '</b> timeline events</span>' +
        '<span class="stat-chip">✍️ <b>' + Number(st.total_words || 0).toLocaleString() + '</b> words</span>';

      /* one unified record list — topics and events mixed, alphabetical */
      const records = []
        .concat(topics.map((t) => ({ kind: "topic", slug: t.slug, name: t.name,
                                     desc: t.overview || "Encyclopedia entry",
                                     years: t.years || [], date: "" })))
        .concat(events.map((e) => ({ kind: "event", slug: e.slug, name: e.title,
                                     desc: e.description || "", years: [], date: e.date || "" })))
        .sort((a, b) => String(a.name).localeCompare(String(b.name)));

      const recordCard = (r) =>
        '<a class="arch-topic-card" href="' + r.kind + '.html?slug=' + encodeURIComponent(r.slug) + '">' +
        '<span class="badge ' + (r.kind === "event" ? "breaking" : "cat") + '">' +
        (r.kind === "event" ? "🗓 " + (r.date || "Event") : "📚 Topic") + "</span>" +
        "<h3>" + U.esc(r.name) + "</h3>" +
        "<p>" + U.esc(r.desc) + "</p>" +
        '<span class="open">' + (r.kind === "event" ? "Open Event →" : "Read Topic →") + "</span></a>";

      /* Jan 2027 owner spec: REALIGORA search = SAME function as the homepage
         search — filter the unified record list; when nothing matches, offer
         the shared research-queue flow so the topic lands in the pipeline. */
      const render = (list, label, q) => {
        if (q && !list.length) {
          renderZeroResultInto(q, $("rig-topics"));
          $("rig-count").textContent = "0 records matching \"" + q + "\"";
          return;
        }
        $("rig-topics").innerHTML = list.length ? list.map(recordCard).join("")
          : '<div class="empty-state"><div class="icon">🔍</div><h3>No records match</h3>' +
            '<p>Try a different word, or add the topic to the research queue from the homepage search.</p></div>';
        $("rig-count").textContent = list.length + " " + label;
      };
      render(records, "records in REALIGORA");

      /* instant filter — name, description or year */
      const doFilter = () => {
        const q = ($("rig-filter").value || "").trim().toLowerCase();
        if (!q) return render(records, "records in REALIGORA");
        render(records.filter((r) =>
          (r.name + " " + r.desc + " " + r.years.join(" ") + " " + r.date).toLowerCase().includes(q)),
          'records matching "' + q + '"', q);
      };
      let rigTmr = null;
      $("rig-filter").addEventListener("input", (e) => {
        clearTimeout(rigTmr);
        rigTmr = setTimeout(doFilter, 200);
      });
      $("rig-filter-form").addEventListener("submit", (e) => {
        e.preventDefault(); clearTimeout(rigTmr); doFilter();
      });
    });
  }

  /* ===== years / decades lists (Dec 23: full 1700-2026 range) ===== */
  else if (page === "archive-years") {
    getIndex().then((idx) => {
      const years = idx.years || [];
      const decades = idx.decades || [];
      /* decades: cards with real record counts */
      $("decades-grid").innerHTML = decades.length ?
        decades.map((d) =>
          '<a class="decade-card' + (d.records ? "" : " dimmed") + '" href="decade.html?d=' + encodeURIComponent(d.decade) + '"><h3>' + U.esc(d.decade) +
          '<small style="font-size:13px;font-weight:600;color:var(--text-2)"> · ' + (d.records || 0) + ' records</small></h3>' +
          "<p>" + U.esc(d.overview || "") + "</p></a>").join("")
        : '<div class="empty-state">Decade records are being backfilled.</div>';
      /* years: grouped by decade band so 300+ years stay navigable */
      if (!years.length) {
        $("years-grid").innerHTML = '<div class="empty-state">Backfill in progress — year records available soon.</div>';
        return;
      }
      const bands = {};
      years.forEach((y) => {
        const b = Math.floor(y.year / 10) * 10;
        (bands[b] = bands[b] || []).push(y);
      });
      $("years-grid").innerHTML = Object.keys(bands).sort((a, b) => b - a).map((b) =>
        '<div class="year-band"><h3 class="year-band-label">' + b + 's</h3><div class="year-band-chips">' +
        bands[b].map((y) =>
          '<a class="year-chip' + (y.records ? "" : " dimmed") + '" href="year.html?y=' + y.year + '">' + y.year +
          (y.records ? "<small>" + y.records + "</small>" : "") + "</a>").join("") +
        "</div></div>").join("");
    });
  }

  /* ===== archive search ===== */
  else if (page === "archive-search") {
    const form = $("arch-search-form"), input = $("arch-q");
    const doSearch = async () => {
      const q = (input.value || U.qs("q") || "").trim().toLowerCase();
      if (!q) return;
      input.value = q;
      const idx = await getIndex();
      const events = idx.events || [];
      const topics = idx.topics || [];
      const from = $("date-from").value, to = $("date-to").value;
      const sort = $("sort-select").value;
      /* Dec 21 FEATURE FIX: search ENCYCLOPEDIA TOPICS too — the events list is
         (by design) almost always empty, so the old code returned 0 hits even
         for fully covered topics. Topic hits have no date, so the date-range
         filters apply to event hits only. */
      const thits = topics.filter((t) =>
        (t.name + " " + (t.overview || "")).toLowerCase().includes(q));
      let hits = events.filter((e) =>
        (e.title + " " + (e.description || "") + " " + (e.date || "")).toLowerCase().includes(q));
      if (from) hits = hits.filter((e) => !e.date || e.date >= from);
      if (to) hits = hits.filter((e) => !e.date || e.date <= to);
      hits.sort((a, b) => sort === "oldest" ? String(a.date).localeCompare(String(b.date)) : String(b.date).localeCompare(String(a.date)));
      $("arch-result-count").textContent = (thits.length + hits.length) + " historical records found";
      if (!(thits.length + hits.length)) {
        /* Feature 12 — Google-style fuzzy suggestion: "Showing results for … instead of" */
        const names = [];
        (idx.topics || []).forEach((t) => names.push(t.name || t.slug));
        (idx.events || []).forEach((e) => names.push(e.title || e.slug));
        const lev = (a, b) => {
          const m = a.length, n = b.length;
          if (!m || !n) return Math.max(m, n);
          const d = Array.from({ length: m + 1 }, (_, i) => [i, ...Array(n).fill(0)]);
          for (let j = 0; j <= n; j++) d[0][j] = j;
          for (let i = 1; i <= m; i++)
            for (let j = 1; j <= n; j++)
              d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1,
                d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
          return d[m][n];
        };
        const qn = q.replace(/\s+/g, " ");
        const best = names.map((nm) => ({ nm, dist: lev(qn.toLowerCase(), String(nm).toLowerCase()) }))
          .sort((x, y) => x.dist - y.dist)[0];
        if (best && best.dist <= Math.max(2, Math.floor(qn.length / 3)) && best.nm.toLowerCase() !== qn) {
          $("arch-result-count").textContent = "0 historical records found";
          $("arch-results").innerHTML =
            '<div class="empty-state"><div class="icon">🔎</div>' +
            '<h3>Showing results for: ' + UI.esc(best.nm) + '</h3>' +
            '<p>We found similar records under <b>' + UI.esc(best.nm) + '</b> — but nothing for exactly <b>"' + UI.esc(q) + '"</b>.</p>' +
            '<p><a class="btn primary" href="#" id="instead-link">Search instead for: "' + UI.esc(q) + '"</a></p>' +
            '<p class="muted small">Clicking "instead of" searches YOUR exact word only — not our suggestion.</p></div>';
          const link = document.getElementById("instead-link");
          if (link) link.onclick = (ev) => {
            ev.preventDefault();
            input.value = q;
            doSearchExact(q);
          };
          return;
        }
        $("arch-results").innerHTML = await RN_ARC.queueMissingKeyword(q);
        return;
      }
      /* normal render (hits guaranteed non-empty here) */
      $("arch-results").innerHTML =
        (thits.length ?
          '<div class="section-head" style="margin-top:8px"><h2>📚 Encyclopedia Topics (' + thits.length + ')</h2></div>' +
          '<div class="grid grid-3">' + thits.slice(0, 12).map((t) =>
            '<div class="card"><div class="card-body"><div class="card-meta"><span class="badge cat">Topic</span></div>' +
            '<h3 class="card-title"><a href="topic.html?slug=' + encodeURIComponent(t.slug) + '">' + U.esc(t.name) + "</a></h3>" +
            '<p class="card-summary">' + U.esc(t.overview || "") + "</p>" +
            '<div class="card-actions"><a class="chip-btn" href="topic.html?slug=' + encodeURIComponent(t.slug) + '">Open Topic →</a></div></div></div>').join("") + "</div>"
          : "") +
        (hits.length ?
          '<div class="section-head" style="margin-top:16px"><h2>🗓 Historical Events (' + hits.length + ')</h2></div>' +
          '<div class="row-list">' + hits.map((e) =>
          '<div class="row-item"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "Historical") + "</span></div>" +
          '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
          '<p class="card-summary">' + U.esc(e.description || "") + "</p>" +
          '<div class="card-actions"><a class="chip-btn" href="event.html?slug=' + encodeURIComponent(e.slug) + '">Open Event →</a></div></div></div>').join("") + "</div>"
          : "");
    };
    const doSearchExact = async (exactWord) => {
      /* "instead of" search — the user's exact word, no fuzzy suggestions */
      const idx = await getIndex();
      const events = idx.events || [];
      const hits = events.filter((e) =>
        (e.title + " " + (e.description || "") + " " + (e.date || "")).toLowerCase().includes(exactWord.toLowerCase()));
      if (hits.length) {
        $("arch-result-count").textContent = hits.length + " historical records found";
        $("arch-results").innerHTML =
          '<div class="row-list">' + hits.map((e) =>
            '<div class="row-item"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "Historical") + "</span></div>" +
            '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
            '<p class="card-summary">' + U.esc(e.description || "") + "</p>" +
            '<div class="card-actions"><a class="chip-btn" href="event.html?slug=' + encodeURIComponent(e.slug) + '">Open Event →</a></div></div></div>').join("") + "</div>";
        return;
      }
      $("arch-result-count").textContent = "0 historical records found";
      $("arch-results").innerHTML = await RN_ARC.queueMissingKeyword(exactWord);
    };
    form.addEventListener("submit", (e) => { e.preventDefault(); doSearch(); });
    $("sort-select").addEventListener("change", doSearch);
    if (U.qs("q")) { input.value = U.qs("q"); doSearch(); }
  }

  /* ===== topic page ===== */
  else if (page === "archive-topic") {
    const slug = U.qs("slug");
    A.loadArchiveTopic(slug).then((t) => {
      if (!t || t.error) {
        $("topic-content").innerHTML = '<div class="empty-state"><div class="icon">📚</div><h3>Topic entry not available yet</h3><p>This topic\'s encyclopedia record is in the backfill pipeline.</p></div>';
        return;
      }
      document.title = t.name + " — Reality News Archive";
      let h = '<div class="page-head"><div class="crumb"><a href="index.html">Archive</a> / Topics</div><h1>' + U.esc(t.name) + "</h1>" +
        '<p>' + U.esc(t.overview || "") + "</p>" +
        (t.word_count ? '<p class="muted small">📊 ' + t.word_count + ' words · ' + ((t.timeline || []).length || t.timeline_events || 0) + ' timeline events' +
          (t.research_status === "complete" ? ' · ✅ fully enriched' : t.research_status === "limited" ? ' · ◐ limited coverage' : "") + "</p>" : "") + "</div>";
      /* Dec 23: topic image (Commons/B2) right under the title — every
         archive record carries an image per owner spec */
      if (t.image && t.image.startsWith("http")) {
        h += '<div class="topic-hero-img"><img src="' + U.esc(t.image) + '" alt="' + U.esc(t.name) + '" loading="lazy">' +
          (t.image_attribution ? '<small>' + U.esc(t.image_attribution) + "</small>" : "") + "</div>";
      }
      if (t.introduction) h += '<div class="context-box"><h3>📖 Historical Introduction</h3><p style="color:var(--text-2)">' + U.esc(t.introduction) + "</p></div>";
      /* Dec 21: deep-enrichment sections (700-word archive standard) */
      if (t.history) h += '<div class="context-box"><h3>🏛 Detailed History</h3><p style="color:var(--text-2)">' + U.esc(t.history) + "</p></div>";
      if (t.significance) h += '<div class="context-box"><h3>⭐ Why It Matters</h3><p style="color:var(--text-2)">' + U.esc(t.significance) + "</p></div>";
      /* Jan 2027 owner ad map: IN-CONTENT native banner in the reading cut —
         after the last content box, BEFORE the Important Dates section */
      h += '<div class="topic-inline-ad">' + U.adSlotHTML("native", "Sponsored") + "</div>";
      if (t.key_dates && t.key_dates.length) {
        h += '<section class="section"><div class="section-head"><h2>Important Dates</h2></div><ul class="context-box" style="list-style:none">' +
          t.key_dates.map((k) => "<li><b>" + U.esc(k.date) + "</b> — " + U.esc(k.event) + "</li>").join("") + "</ul></section>";
      }
      if (t.timeline && t.timeline.length) {
        h += '<section class="section"><div class="section-head"><h2>Timeline</h2></div><div class="timeline">' +
          t.timeline.map((e) => '<div class="tl-item"><div class="tl-date">' + U.esc(e.date) + '</div><div class="tl-title">' + U.esc(e.title) + '</div><div class="tl-desc">' + U.esc(e.description || "") + "</div></div>").join("") + "</div></section>";
      }
      if (t.related_events && t.related_events.length) {
        h += '<section class="section"><div class="section-head"><h2>Major Events</h2></div><div class="grid grid-3">' +
          t.related_events.map((e) => '<div class="card"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "") + "</span></div>" +
            '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3></div></div>").join("") + "</div></section>";
      }
      /* Dec 23 archive-only era: the old "Latest Developments (Live News)"
         cross-link section REMOVED — news pages no longer exist. */

      h += '<div class="article-note">📚 Source references are preserved with each record. Reality News Archive does not claim to be a complete worldwide newspaper database.</div>';
      if (t.attribution) h += '<div class="muted small" style="margin-top:6px"> ℹ️ ' + U.esc(t.attribution) + '</div>';
      /* Jan 2027 owner ad map: wide three-column strip near the page end —
         160x600 skyscrapers on BOTH sides + native banner in the middle
         (wide desktops), matching the pre-footer layout above the footer */
      h += '<div class="topic-ads-row">' +
        '<div class="desktop-only-wide">' + U.adSlotHTML("b600", "Advertisement") + "</div>" +
        '<div class="tar-center">' + U.adSlotHTML("native", "Sponsored") + "</div>" +
        '<div class="desktop-only-wide">' + U.adSlotHTML("b600", "Advertisement") + "</div>" +
        "</div>" +
        '<div class="desktop-only" style="margin-top:16px">' + U.adSlotHTML("b728", "Advertisement") + "</div>" +
        '<div class="mobile-only" style="margin-top:16px">' + U.adSlotHTML("b300", "Advertisement") + "</div>";
      $("topic-content").innerHTML = h;
      U.mountAdSlots($("topic-content"));
    }).catch(() => {
      $("topic-content").innerHTML = '<div class="empty-state"><div class="icon">⚠</div><h3>Unable to load topic</h3><p>Please check your network and refresh.</p></div>';
    });
  }

  /* ===== year page (Dec 23: tagged topics + events) ===== */
  else if (page === "archive-year") {
    const y = U.qs("y");
    document.title = y + " — Reality News Archive";
    (async () => {
      const idx = await getIndex();
      const tagged = (idx.topics || []).filter((t) =>
        (t.years || []).map(String).includes(String(y)));
      const events = (idx.events || []).filter((e) => String(e.date || "").includes(String(y)));
      $("year-head").innerHTML = '<div class="page-head"><div class="crumb"><a href="years.html">Archive</a> / Years</div>' +
        "<h1>" + U.esc(y) + "</h1>" +
        '<div class="event-meta"><span>' + (tagged.length + events.length) + " records from " + U.esc(y) + "</span></div></div>";
      const topicCards = tagged.map((t) =>
        '<a class="arch-topic-card" href="topic.html?slug=' + encodeURIComponent(t.slug) + '">' +
        "<h3>" + U.esc(t.name) + "</h3><p>" + U.esc(t.overview || "Encyclopedia entry") + '</p><span class="open">Read Topic →</span></a>').join("");
      const eventRows = events.map((e) =>
        '<div class="row-item"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "") + "</span></div>" +
        '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
        '<p class="card-summary">' + U.esc(e.description || "") + "</p></div></div>").join("");
      $("year-events").innerHTML =
        (tagged.length ?
          '<section class="section"><div class="section-head"><h2>📚 Topics touching ' + U.esc(y) + " (" + tagged.length + ')</h2></div>' +
          '<div class="arch-topic-grid">' + topicCards + "</div></section>" : "") +
        (events.length ?
          '<section class="section"><div class="section-head"><h2>🗓 Events from ' + U.esc(y) + " (" + events.length + ')</h2></div>' +
          '<div class="row-list">' + eventRows + "</div></section>" : "") +
        (!tagged.length && !events.length ?
          '<div class="empty-state"><div class="icon">📅</div><h3>No records for ' + U.esc(y) + ' yet</h3><p>As topics covering this year are enriched, they appear here automatically via year tags.</p></div>' : "");
    })();
  }

  /* ===== decade page (Dec 23: tagged topics + events) ===== */
  else if (page === "archive-decade") {
    const d = U.qs("d");
    document.title = d + " — Reality News Archive";
    (async () => {
      const idx = await getIndex();
      const dec = (idx.decades || []).find((x) => x.decade === d);
      const yStart = parseInt(d, 10);
      const tagged = (idx.topics || []).filter((t) =>
        (t.decades || []).includes(d));
      const events = (idx.events || []).filter((e) => {
        const yr = parseInt(String(e.date || ""), 10);
        return !isNaN(yr) && yr >= yStart && yr < yStart + 10;
      });
      const topicCards = tagged.map((t) =>
        '<a class="arch-topic-card" href="topic.html?slug=' + encodeURIComponent(t.slug) + '">' +
        "<h3>" + U.esc(t.name) + "</h3><p>" + U.esc(t.overview || "Encyclopedia entry") + '</p><span class="open">Read Topic →</span></a>').join("");
      $("decade-content").innerHTML =
        '<div class="page-head"><div class="crumb"><a href="years.html">Archive</a> / Decades</div><h1>The ' + U.esc(d) + "</h1>" +
        '<p>' + U.esc((dec && dec.overview) || "Historical records and events from the " + d + ".") + "</p>" +
        '<div class="event-meta"><span>' + (tagged.length + events.length) + " records from the " + U.esc(d) + "</span></div></div>" +
        (tagged.length ?
          '<section class="section"><div class="section-head"><h2>📚 Topics from the ' + U.esc(d) + " (" + tagged.length + ')</h2></div>' +
          '<div class="arch-topic-grid">' + topicCards + "</div></section>" : "") +
        (events.length ?
          '<section class="section"><div class="section-head"><h2>🗓 Events from the ' + U.esc(d) + " (" + events.length + ')</h2></div>' +
          '<div class="grid grid-3">' + events.map((e) => '<div class="card"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "") + "</span></div>" +
            '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
            '<p class="card-summary">' + U.esc(e.description || "") + "</p></div></div>").join("") + "</div></section>" : "") +
        (!tagged.length && !events.length ?
          '<div class="empty-state"><div class="icon">🕰</div><h3>Records are being backfilled</h3><p>Topics covering this decade will appear here automatically via decade tags.</p></div>' : "");
    })();
  }

  /* ===== timelines list ===== */
  else if (page === "archive-timelines") {
    getIndex().then((idx) => {
      const tls = idx.timelines && idx.timelines.length ? idx.timelines :
        (idx.topics || C.ARCHIVE_TOPICS).map((t) => ({ slug: t.slug, title: t.name }));
      $("timelines-list").innerHTML = tls.map((t) =>
        '<div class="card"><div class="card-body"><h3 class="card-title"><a href="timeline.html?slug=' + encodeURIComponent(t.slug) + '">' + U.esc(t.title) + " Timeline</a></h3></div></div>").join("");
    });
  }

  /* ===== single timeline ===== */
  else if (page === "archive-timeline") {
    const slug = U.qs("slug");
    A.loadArchiveTopic(slug).then((t) => {
      if (!t || t.error) {
        $("timeline-content").innerHTML = '<div class="empty-state"><div class="icon">📅</div><h3>Timeline not available yet</h3><p>The backfill pipeline will publish this topic\'s timeline soon.</p></div>';
        return;
      }
      document.title = (t.name || slug) + " Timeline — Reality News Archive";
      const tl = t.timeline || [];
      $("timeline-content").innerHTML =
        '<div class="page-head"><div class="crumb"><a href="timelines.html">Archive</a> / Timelines</div><h1>' + U.esc(t.name || slug) + " — Timeline</h1></div>" +
        (tl.length ? '<div class="timeline">' + tl.map((e) =>
          '<div class="tl-item"><div class="tl-date">' + U.esc(e.date) + '</div><div class="tl-title">' + U.esc(e.title) + '</div><div class="tl-desc">' + U.esc(e.description || "") + "</div></div>").join("") + "</div>"
          : '<div class="empty-state">Timeline records are being backfilled.</div>');
    });
  }

  /* ===== events list ===== */
  else if (page === "archive-events") {
    getIndex().then((idx) => {
      const events = idx.events || [];
      $("events-list").innerHTML = events.length ?
        '<div class="row-list">' + events.map((e) =>
          '<div class="row-item"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "Historical") + "</span></div>" +
          '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
          '<p class="card-summary">' + U.esc(e.description || "") + "</p></div></div>").join("") + "</div>"
        : '<div class="empty-state"><div class="icon">🏛</div><h3>Historical events are being discovered</h3><p>The discovery pipeline will publish records soon.</p></div>';
    });
  }

  /* ===== single event ===== */
  else if (page === "archive-event") {
    const slug = U.qs("slug");
    A.loadArchiveEvent(slug).then((e) => {
      if (!e || e.error) {
        $("event-content").innerHTML = '<div class="empty-state"><div class="icon">🏛</div><h3>Event record not available yet</h3><p>This event is pending in the backfill pipeline.</p></div>';
        return;
      }
      document.title = e.title + " — Reality News Archive";
      $("event-content").innerHTML =
        '<div class="event-head"><div class="crumb"><a href="index.html">Archive</a> / Events</div><h1>' + U.esc(e.title) + "</h1>" +
        '<div class="event-meta"><span>📅 ' + U.esc(e.date || "Unknown date") + "</span>" +
        (e.location ? "<span>📍 " + U.esc(e.location) + "</span>" : "") +
        (e.source ? "<span>Source: " + U.esc(e.source) + "</span>" : "") + "</div></div>" +
        '<div class="article-wrap"><div class="article-summary"><span class="ai-label">Historical Background</span>' + U.esc(e.description || "") + "</div>" +
        (e.timeline && e.timeline.length ? '<section class="section"><div class="section-head"><h2>Event Timeline</h2></div><div class="timeline">' +
          e.timeline.map((t) => '<div class="tl-item"><div class="tl-date">' + U.esc(t.date) + '</div><div class="tl-title">' + U.esc(t.title) + '</div><div class="tl-desc">' + U.esc(t.description || "") + "</div></div>").join("") + "</div></section>" : "") +
        (e.related ? '<section class="section"><div class="section-head"><h2>Related Current News</h2></div><div class="related-grid">' +
          e.related.slice(0, 4).map((a) => U.cardHTML(a, { noSummary: true })).join("") + "</div></section>" : "") +
        '<div class="article-note">🔗 Source attribution: ' + U.esc(e.source || "Historical record") + ". References to original records are preserved.</div></article>" +
        '<div class="desktop-only" style="margin-top:16px">' + U.adSlotHTML("b728", "Advertisement") + "</div>" +
        '<div style="margin-top:12px">' + U.adSlotHTML("native", "Sponsored") + "</div>" +
        '<div class="mobile-only" style="margin-top:20px">' + U.adSlotHTML("b300", "Advertisement") + "</div>";
      U.mountAdSlots($("event-content"));
    });
  }
});
