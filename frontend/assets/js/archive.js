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

  /* ===== archive index ===== */
  if (page === "archive-index") {
    getIndex().then((idx) => {
      const topics = idx.topics && idx.topics.length ? idx.topics : C.ARCHIVE_TOPICS;
      const years = idx.years || [];
      const decades = idx.decades || [];
      const events = idx.events || [];

      $("arch-search").addEventListener("submit", (e) => {
        e.preventDefault();
        location.href = "search.html?q=" + encodeURIComponent($("arch-q").value);
      });

      $("arch-topics").innerHTML = topics.map((t) =>
        '<a class="topic-chip" href="topic.html?slug=' + encodeURIComponent(t.slug) + '">' + U.esc(t.name) +
        "<small>" + U.esc(t.overview ? "Encyclopedia entry" : "Historical topic") + "</small></a>").join("");

      $("arch-years").innerHTML = years.length ?
        years.map((y) => '<a class="year-chip" href="year.html?y=' + encodeURIComponent(y.year) + '">' + y.year +
          "<small>" + (y.records || 0) + " records</small></a>").join("")
        : '<div class="empty-state">Year archive records are being backfilled — available soon.</div>';

      $("arch-decades").innerHTML = decades.length ?
        decades.map((d) => '<a class="decade-card" href="decade.html?d=' + encodeURIComponent(d.decade) + '"><h3>' + U.esc(d.decade) + "</h3><p>" + U.esc(d.overview || "Decade overview") + "</p></a>").join("")
        : '<div class="empty-state">Decade pages are being backfilled.</div>';

      $("arch-events").innerHTML = events.length ?
        '<div class="grid grid-3">' + events.slice(0, 6).map((e) =>
          '<div class="card"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "Historical") + "</span></div>" +
          '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
          '<p class="card-summary">' + U.esc(e.description || "") + "</p></div></div>").join("") + "</div>"
        : '<div class="empty-state">Historical events are being discovered — available soon.</div>';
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

  /* ===== years / decades lists ===== */
  else if (page === "archive-years") {
    getIndex().then((idx) => {
      const years = idx.years || [];
      $("years-grid").innerHTML = years.length ?
        years.map((y) => '<a class="year-chip" href="year.html?y=' + y.year + '">' + y.year + "</a>").join("")
        : '<div class="empty-state">Backfill in progress — year records available soon.</div>';
      const decades = idx.decades || [];
      $("decades-grid").innerHTML = decades.length ?
        decades.map((d) => '<a class="decade-card" href="decade.html?d=' + encodeURIComponent(d.decade) + '"><h3>' + U.esc(d.decade) + "</h3><p>" + U.esc(d.overview || "") + "</p></a>").join("")
        : '<div class="empty-state">Decade records are being backfilled.</div>';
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
      const from = $("date-from").value, to = $("date-to").value;
      const sort = $("sort-select").value;
      let hits = events.filter((e) =>
        (e.title + " " + (e.description || "") + " " + (e.date || "")).toLowerCase().includes(q));
      if (from) hits = hits.filter((e) => !e.date || e.date >= from);
      if (to) hits = hits.filter((e) => !e.date || e.date <= to);
      hits.sort((a, b) => sort === "oldest" ? String(a.date).localeCompare(String(b.date)) : String(b.date).localeCompare(String(a.date)));
      $("arch-result-count").textContent = hits.length + " historical records found";
      $("arch-results").innerHTML = hits.length ?
        '<div class="row-list">' + hits.map((e) =>
          '<div class="row-item"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "Historical") + "</span></div>" +
          '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
          '<p class="card-summary">' + U.esc(e.description || "") + "</p>" +
          '<div class="card-actions"><a class="chip-btn" href="event.html?slug=' + encodeURIComponent(e.slug) + '">Open Event →</a></div></div></div>').join("") + "</div>"
        : '<div class="empty-state"><div class="icon">🏛</div><h3>No historical records for "' + U.esc(q) + '"</h3><p>Archive backfill is in progress — try again later.</p></div>';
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
        '<p>' + U.esc(t.overview || "") + "</p></div>";
      if (t.introduction) h += '<div class="context-box"><h3>📖 Historical Introduction</h3><p style="color:var(--text-2)">' + U.esc(t.introduction) + "</p></div>";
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
      h += '<div class="article-note">📚 Source references are preserved with each record. Reality News Archive does not claim to be a complete worldwide newspaper database.</div>';
      $("topic-content").innerHTML = h;
    }).catch(() => {
      $("topic-content").innerHTML = '<div class="empty-state"><div class="icon">⚠</div><h3>Unable to load topic</h3><p>Please check your network and refresh.</p></div>';
    });
  }

  /* ===== year page ===== */
  else if (page === "archive-year") {
    const y = U.qs("y");
    document.title = y + " — Reality News Archive";
    (async () => {
      const idx = await getIndex();
      const yearData = (idx.years || []).find((x) => String(x.year) === String(y));
      const events = (idx.events || []).filter((e) => String(e.date || "").includes(String(y)));
      $("year-head").innerHTML = "<h1>" + U.esc(y) + "</h1>" +
        '<div class="event-meta"><span>' + (events.length || (yearData && yearData.records) || 0) + " available records</span></div>";
      $("year-events").innerHTML = events.length ?
        '<div class="row-list">' + events.map((e) =>
          '<div class="row-item"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "") + "</span></div>" +
          '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
          '<p class="card-summary">' + U.esc(e.description || "") + "</p></div></div>").join("") + "</div>"
        : '<div class="empty-state"><div class="icon">📅</div><h3>No records for ' + U.esc(y) + ' yet</h3><p>The year backfill pipeline will add records for this year soon.</p></div>';
    })();
  }

  /* ===== decade page ===== */
  else if (page === "archive-decade") {
    const d = U.qs("d");
    document.title = d + " — Reality News Archive";
    (async () => {
      const idx = await getIndex();
      const dec = (idx.decades || []).find((x) => x.decade === d);
      const yStart = parseInt(d, 10);
      const events = (idx.events || []).filter((e) => {
        const yr = parseInt(String(e.date || ""), 10);
        return !isNaN(yr) && yr >= yStart && yr < yStart + 10;
      });
      $("decade-content").innerHTML =
        '<div class="page-head"><div class="crumb"><a href="years.html">Archive</a> / Decades</div><h1>The ' + U.esc(d) + "</h1>" +
        '<p>' + U.esc((dec && dec.overview) || "Historical records and events from the " + d + ".") + "</p></div>" +
        (events.length ? '<section class="section"><div class="section-head"><h2>Events from this decade</h2></div><div class="grid grid-3">' +
          events.map((e) => '<div class="card"><div class="card-body"><div class="card-meta"><span class="badge cat">' + U.esc(e.date || "") + "</span></div>" +
            '<h3 class="card-title"><a href="event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a></h3>" +
            '<p class="card-summary">' + U.esc(e.description || "") + "</p></div></div>").join("") + "</div></section>"
          : '<div class="empty-state"><div class="icon">🕰</div><h3>Records are being backfilled</h3><p>Records for this decade will be available soon.</p></div>');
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
        : '<div class="empty-state"><div class="icon">🏛</div><h3>Historical events are being discovered</h3><p>The GDELT discovery pipeline will publish records soon.</p></div>';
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
        '<div class="mobile-only" style="margin-top:20px">' + U.adSlotHTML("b300", "Advertisement") + "</div>";
    });
  }
});
