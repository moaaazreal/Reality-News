/* Reality News — Page renderer dispatcher
   Each page declares <body data-page="...">; only that page renders here. */

document.addEventListener("DOMContentLoaded", () => {
  const page = document.body.dataset.page;
  if (!page) return;

  const $ = (id) => document.getElementById(id);
  const U = RN_UI, A = RN_API;

  /* ============ HOME ============ */
  if (page === "home") {
    const loadingEl = $("home-loading");
    const mainEl = $("home-content");

    /* Breaking ticker: cached-first, background update */
    (async () => {
      const cached = await RN_DB.get("breaking_news", "current");
      if (cached) U.renderTicker(cached.value.articles);
      try {
        const data = await A.load("news/breaking.json");
        await RN_DB.put("breaking_news", "current", data);
        U.renderTicker(data.articles);
      } catch (e) { if (!cached) $("breaking-ticker").style.display = "none"; }
    })();

    /* Main content: smart loading */
    A.smartLoad("live_news", "news/latest.json", (data, meta) => {
      const arts = data.articles || [];
      if (!arts.length) {
        mainEl.innerHTML = '<div class="empty-state"><div class="icon">📰</div><h3>No news available yet</h3><p>The news pipeline is running — please refresh in a few minutes.</p></div>';
        return;
      }
      const by = (c) => arts.filter((a) => a.category === c);
      const cat = (id) => U.catName(id);
      const grid = (arr, n, cls) =>
        '<div class="grid ' + (cls || "grid-4") + '">' + arr.slice(0, n).map((a) => U.cardHTML(a)).join("") + "</div>";

      const featured = arts[0];
      let h = "";

      /* 4. Main featured story */
      h += '<section class="section"><div class="featured">' +
        '<a href="article.html?id=' + encodeURIComponent(featured.id) + '">' + U.imageHTML(featured, "featured-img") + "</a>" +
        '<div class="featured-body"><div class="card-meta">' +
        (featured.breaking ? '<span class="badge breaking">Breaking</span>' : "") +
        '<span class="badge cat">' + U.esc(cat(featured.category)) + "</span><span>" + U.esc(featured.source) + "</span><span>" + U.timeAgo(featured.published_at) + "</span></div>" +
        '<h2><a href="article.html?id=' + encodeURIComponent(featured.id) + '">' + U.esc(featured.title) + "</a></h2>" +
        '<p class="lead">' + U.esc(featured.summary || "") + "</p>" +
        '<a class="btn primary" href="article.html?id=' + encodeURIComponent(featured.id) + '">Read Full Story →</a>' +
        "</div></div></section>";

      /* Top stories banner ad */
      h += '<div class="desktop-only">' + U.adSlotHTML("b728", "Advertisement") + "</div>";

      /* 5. Top Stories (importance score) */
      const top = [...arts].sort((a, b) => (b.importance || 0) - (a.importance || 0)).slice(1, 9);
      h += '<section class="section"><div class="section-head"><h2>Top Stories</h2><a class="more" href="latest.html">All Latest →</a></div>' + grid(top, 8) + "</section>";

      /* 6. Latest News */
      h += '<section class="section"><div class="section-head"><h2>Latest News</h2><a class="more" href="latest.html">View All →</a></div>' +
        '<div class="row-list">' + arts.slice(1, 7).map(U.rowHTML).join("") + "</div></section>";

      /* 7-10. Chronological sections: Today / Yesterday / Last Week / Last Month (blueprint 4.4)
         Top 5 by AI rank + View All — filled async from sections data */
      const secMeta = [
        ["today", "Today"], ["yesterday", "Yesterday"],
        ["last_week", "Last Week"], ["last_month", "Last Month"],
      ];
      h += secMeta.map(([key, title]) =>
        '<section class="section" id="sec-' + key + '"><div class="section-head"><h2>' + title +
        '</h2><a class="more" href="section.html?sec=' + key + '">View All →</a></div>' +
        '<div class="grid grid-4" id="sec-body-' + key + '"><div class="skel skel-card"></div></div></section>').join("");
      (async () => {
        let secData = null;
        try { secData = await A.load("news/sections.json"); } catch (e) {}
        const byId = {};
        arts.forEach((a) => { byId[a.id] = a; });
        secMeta.forEach(([key]) => {
          const body = document.getElementById("sec-body-" + key);
          if (!body) return;
          const ids = (secData && ((secData.sections || secData)[key])) || [];
          const top = ids.slice(0, 5).map((id) => byId[id]).filter(Boolean);
          body.innerHTML = top.length ? top.map((a) => U.cardHTML(a, { noSummary: true })).join("")
            : '<div class="empty-state" style="grid-column:1/-1"><div class="icon">📭</div><h3>No stories in this period yet</h3></div>';
        });
      })();

      /* Native banner ad */
      h += '<div class="ad-native">' + U.adSlotHTML("native", "Sponsored") + "</div>";

      /* 7. World / 8. Pakistan / 9. Tech+AI / 10. Business+Economy / 11. Science+Space / 12. Sports */
      const section = (title, arr, id, cls) => arr.length ?
        '<section class="section" id="' + id + '"><div class="section-head"><h2>' + title + '</h2><a class="more" href="category.html?cat=' + (arr[0].category) + '">More →</a></div>' + grid(arr, 4, cls) + "</section>" : "";
      h += section("World News", by("world"), "sec-world");
      h += section("Pakistan News", by("pakistan"), "sec-pakistan");
      h += section("Technology & AI", [...by("technology"), ...by("ai")].sort((a, b) => new Date(b.published_at) - new Date(a.published_at)), "sec-tech");
      h += section("Business & Economy", [...by("business"), ...by("economy")], "sec-business");
      h += section("Science & Space", [...by("science"), ...by("space")], "sec-science");
      h += section("Sports", by("sports"), "sec-sports");

      /* 13. Trending */
      (async () => {
        try {
          const t = await A.load("news/trending.json");
          await RN_DB.put("trending_news", "current", t);
          if (t.articles && t.articles.length) {
            document.getElementById("sec-trending").innerHTML =
              '<div class="section-head"><h2>Trending Stories</h2><a class="more" href="trending.html">All Trending →</a></div>' +
              '<div class="grid grid-4">' + t.articles.slice(0, 4).map((a) => U.cardHTML(a)).join("") + "</div>";
          }
        } catch (e) { document.getElementById("sec-trending").innerHTML = ""; }
      })();
      h += '<section class="section" id="sec-trending"></section>';

      /* 14. Historical Discovery of the Day */
      (async () => {
        try {
          const idx = await A.load("archive/index.json");
          const events = idx.events || [];
          if (events.length) {
            const dayPick = events[new Date().getDate() % events.length];
            document.getElementById("sec-discovery").innerHTML =
              '<div class="section-head"><h2>Historical Discovery of the Day</h2><a class="more" href="archive/index.html">Archive →</a></div>' +
              '<div class="context-box"><h3>🗂 ' + U.esc(dayPick.title) + "</h3>" +
              '<div class="card-meta"><span class="badge cat">' + U.esc(dayPick.date || "Historical Event") + "</span></div>" +
              "<p style='color:var(--text-2);font-size:14.5px;margin-top:10px'>" + U.esc(dayPick.description || "") + "</p>" +
              '<a class="btn" style="margin-top:12px" href="archive/event.html?slug=' + encodeURIComponent(dayPick.slug) + '">Explore this Event →</a></div>';
          }
        } catch (e) { document.getElementById("sec-discovery").innerHTML = ""; }
      })();
      h += '<section class="section" id="sec-discovery"></section>';

      mainEl.innerHTML = h;
      U.mountAdSlots(mainEl);
    }, { loadingEl, statusEl: $("home-status"), validate: (d) => Array.isArray(d.articles) });
  }

  /* ============ LATEST ============ */
  else if (page === "latest") {
    const PAGE = 12; let shown = PAGE; let all = [];
    A.smartLoad("live_news", "news/latest.json", (data) => {
      all = data.articles || [];
      $("result-count").textContent = all.length + " articles";
      const render = () => {
        const rows = all.slice(0, shown).map(U.rowHTML);
        if (rows.length > 4) rows.splice(4, 0, '<div class="ad-native">' + U.adSlotHTML("native", "Sponsored") + "</div>");
        $("latest-list").innerHTML = '<div class="row-list">' + rows.join("") + "</div>";
        $("load-more").style.display = shown < all.length ? "" : "none";
        U.mountAdSlots($("latest-list"));
      };
      render();
      $("load-more").addEventListener("click", () => { shown += PAGE; render(); });
    }, { loadingEl: $("page-loading"), statusEl: $("page-status") });
  }

  /* ============ BREAKING ============ */
  else if (page === "breaking") {
    A.smartLoad("breaking_news", "news/breaking.json", (data) => {
      const arts = data.articles || [];
      $("result-count").textContent = arts.length + " breaking stories";
      if (arts.length) {
        const rows = arts.map(U.rowHTML);
        if (rows.length > 4) rows.splice(4, 0, '<div class="ad-native">' + U.adSlotHTML("native", "Sponsored") + "</div>");
        $("latest-list").innerHTML = '<div class="row-list">' + rows.join("") + "</div>";
        U.mountAdSlots($("latest-list"));
      } else {
        $("latest-list").innerHTML = '<div class="empty-state"><div class="icon">✅</div><h3>No breaking news right now</h3><p>Breaking News is reserved for major events only — regular news appears on the Latest page.</p></div>';
      }
    }, { loadingEl: $("page-loading"), statusEl: $("page-status") });
  }

  /* ============ TRENDING ============ */
  else if (page === "trending") {
    A.smartLoad("trending_news", "news/trending.json", (data) => {
      const arts = data.articles || [];
      $("result-count").textContent = arts.length + " trending stories";
      $("latest-list").innerHTML =
        '<div class="desktop-only">' + U.adSlotHTML("b728", "Advertisement") + "</div>" +
        '<div class="grid grid-4">' + (arts.map((a) => U.cardHTML(a)).join("") || "") + "</div>" +
        '<div class="ad-native" style="margin-top:16px">' + U.adSlotHTML("native", "Sponsored") + "</div>";
      U.mountAdSlots($("latest-list"));
    }, { loadingEl: $("page-loading"), statusEl: $("page-status") });
  }

  /* ============ CATEGORY ============ */
  else if (page === "category") {
    const cat = U.qs("cat") || "world";
    const name = U.catName(cat);
    $("cat-name").textContent = name;
    document.title = name + " — Reality News";
    A.smartLoad("live_news", "news/latest.json", (data) => {
      const arts = (data.articles || []).filter((a) => a.category === cat);
      if (!arts.length) {
        $("cat-list").innerHTML = '<div class="empty-state"><div class="icon">📭</div><h3>No ' + U.esc(name) + ' news right now</h3><p>No stories are available in this category at the moment.</p></div>';
        return;
      }
      $("cat-count").textContent = arts.length + " articles";
      const rows = arts.map(U.rowHTML);
      if (rows.length > 4) rows.splice(4, 0, '<div class="ad-native">' + U.adSlotHTML("native", "Sponsored") + "</div>");
      $("cat-list").innerHTML =
        '<div class="desktop-only" style="margin-bottom:14px">' + U.adSlotHTML("b728", "Advertisement") + "</div>" +
        '<div class="row-list">' + rows.join("") + "</div>" +
        '<div class="mobile-only" style="margin-top:20px">' + U.adSlotHTML("b300", "Advertisement") + "</div>";
      U.mountAdSlots($("cat-list"));
    }, { loadingEl: $("page-loading"), statusEl: $("page-status") });
  }

  /* ============ ARTICLE ============ */
  else if (page === "article") {
    const id = U.qs("id") || U.qs("slug");
    (async () => {
      /* cache-first: try article_details, else find in live data */
      let art = null;
      const cachedDetail = await RN_DB.get("article_details", "art_" + id);
      if (cachedDetail) art = cachedDetail.value;
      if (!art) {
        for (const [store, path] of [["live_news", "news/latest.json"], ["breaking_news", "news/breaking.json"], ["trending_news", "news/trending.json"]]) {
          try {
            const d = await A.load(path);
            art = (d.articles || []).find((x) => (x.id || x.slug) === id);
            if (art) { await RN_DB.put("article_details", "art_" + id, art); break; }
          } catch (e) {}
        }
      }
      if (!art) {
        $("article-content").innerHTML = '<div class="err-hero"><h1>404</h1><p>Story not found — it may have been archived.</p><a class="btn primary" href="index.html">← Back to Home</a></div>';
        return;
      }
      document.title = art.title + " — Reality News";

      const related = (await RN_DB.get("live_news", "current"))?.value?.articles
        ?.filter((x) => x.id !== art.id && (x.category === art.category || (art.event && x.event === art.event)))
        .slice(0, 4) || [];

      $("article-content").innerHTML =
        '<article class="article-wrap">' +
        '<div class="article-head"><div class="crumb"><a href="category.html?cat=' + U.esc(art.category) + '">' + U.esc(U.catName(art.category)) + "</a></div>" +
        "<h1>" + U.esc(art.title) + "</h1>" +
        '<div class="article-meta"><span>' + U.esc(art.source || "Unknown source") + "</span><span>" + U.fmtDate(art.published_at) + "</span>" +
        (art.ai_processed ? '<span class="badge ai">AI-assisted summary</span>' : "") +
        (art.breaking ? '<span class="badge breaking">Breaking</span>' : "") + "</div></div>" +
        (art.image ? '<div class="article-img-wrap"><img src="' + U.esc(art.image) + '" alt="' + U.esc(art.title) + '" onerror="this.parentElement.style.display=\'none\'">' +
          (art.image_attribution ? '<div class="img-attribution">Image: ' + U.esc(art.image_attribution) + "</div>" : "") + "</div>" : "") +
        (art.summary ? '<div class="article-summary"><span class="ai-label">AI Summary</span>' + U.esc(art.summary) + "</div>" : "") +
        /* Dec 22 owner: in-article ad — reading cut kar ke (after summary, before details) */
        '<div class="article-inline-ad">' + U.adSlotHTML("native", "Sponsored") + "</div>" +
        '<div id="full-details" style="padding-bottom:20px"></div>' +
        '<div class="article-actions">' +
          '<button class="btn" id="share-btn">↗ Share</button>' +
          '<a class="btn" href="' + U.esc(art.url || "#") + '" target="_blank" rel="noopener">📰 Read Original Report ↗</a>' +
          '<a class="btn" href="corrections.html">⚠ Report Correction</a>' +
        "</div>" +
        '<div class="article-note">ℹ️ Reality News does not copy the publisher\'s full article. Headline, metadata and a short summary are shown per the provider\'s permitted usage — read the complete report at the original publisher via the link.</div>' +
        (art.event ? '<div class="context-box"><h3>🗂 Related Historical Context</h3><p style="color:var(--text-2)">' + U.esc(art.event) + '</p><ul>' +
          '<li><a href="archive/search.html?q=' + encodeURIComponent(art.event) + '">Search this event in Reality News Archive →</a></li>' +
          '<li><a href="archive/index.html">Explore historical topics and timelines →</a></li></ul></div>' : "") +
        (related.length ? '<section class="section"><div class="section-head"><h2>Related Stories</h2></div><div class="related-grid">' +
          related.map((a) => U.cardHTML(a, { noSummary: true })).join("") + "</div></section>" : "") +
        "</article>" +
        '<div class="desktop-only" style="margin-top:18px">' + U.adSlotHTML("b728", "Advertisement") + "</div>" +
        '<div style="margin-top:14px">' + U.adSlotHTML("native", "Sponsored") + "</div>" +
        '<div class="layout-2col" style="margin-top:10px"><div></div><aside class="sidebar-ads">' + U.adSlotHTML("b600", "Advertisement") + "</aside></div>";

      document.getElementById("share-btn").addEventListener("click", () => {
        const url = location.href;
        if (navigator.share) navigator.share({ title: art.title, url }).catch(() => {});
        else navigator.clipboard.writeText(url).then(() => alert("Link copied!"));
      });
      /* sidebar mobile banner */
      $("article-content").insertAdjacentHTML("beforeend", '<div class="mobile-only" style="margin-top:20px">' + U.adSlotHTML("b300", "Advertisement") + "</div>");
      U.mountAdSlots($("article-content"));

      /* Full Article Details (blueprint Section 7) — progressive loading:
         article renders first, details area shows a spinner immediately,
         then content is verified before it replaces the spinner (owner spec:
         details doc is large/slow — never leave the area blank) */
      (async () => {
        const wrap = document.getElementById("full-details");
        if (!wrap) return;
        const inProcessing = () => {
          wrap.innerHTML = '<div class="context-box"><h3>📄 Full Article Details <span class="badge">⏳ In Processing</span></h3>' +
            '<p style="color:var(--text-2)">Detailed coverage for this story is being prepared by the research pipeline and will appear here automatically after the next pipeline run (runs every 6 hours). Meanwhile, the AI summary above is ready, and the full report is always available at the original publisher.</p>' +
            (art.url ? '<a class="btn" href="' + U.esc(art.url) + '" target="_blank" rel="noopener">Read Original Report ↗</a>' : "") + "</div>";
        };
        /* 1) loading state visible the moment the article renders */
        wrap.innerHTML = '<div class="context-box" id="details-loading"><h3>📄 Full Article Details</h3>' +
          '<div class="loading-state"><div class="spinner"></div><div class="state-title">Loading Details...</div>' +
          '<div style="color:var(--text-2);font-size:.9em">Fetching detailed coverage — this usually takes a few seconds.</div></div></div>';
        /* 2) fetch (IndexedDB cache → Firestore → JSON fallback) */
        let detail = null;
        try { detail = await A.loadArticleDetail(art.id); } catch (e) { detail = null; }
        /* 3) verify the payload actually has coverage before showing */
        const hasCoverage = detail && (
          (detail.main_explanation && detail.main_explanation.length > 80) ||
          (Array.isArray(detail.key_facts) && detail.key_facts.length) ||
          (detail.background && detail.background.length > 40));
        if (!hasCoverage) { inProcessing(); return; }
        const lis = (arr, fmt) => Array.isArray(arr) && arr.length ?
          "<ul>" + arr.map((x) => "<li>" + U.esc(fmt ? fmt(x) : x) + "</li>").join("") + "</ul>" : "";
        let h = '<div class="detail-box"><div class="detail-head"><h2>📄 Full Article Details</h2>' +
          '<span class="badge ' + (detail.coverage_status === "complete" ? "cat" : "") + '">' +
          U.esc(detail.coverage_status === "complete" ? "Complete available coverage" : "Limited-source coverage") + "</span>" +
          '<span class="badge ai">AI-assisted coverage</span></div>';
        if (detail.main_explanation) h += "<p>" + U.esc(detail.main_explanation) + "</p>";
        if (detail.background) h += "<h3>Background & Context</h3><p>" + U.esc(detail.background) + "</p>";
        if (detail.key_facts && detail.key_facts.length) h += "<h3>Key Facts</h3>" + lis(detail.key_facts);
        if (detail.developments && detail.developments.length) h += "<h3>Key Developments</h3>" + lis(detail.developments);
        if (detail.timeline && detail.timeline.length) {
          h += '<h3>Timeline</h3><div class="timeline">' + detail.timeline.map((t) =>
            '<div class="tl-item"><div class="tl-date">' + U.esc(t.time || t.date || "") + '</div><div class="tl-desc">' + U.esc(t.event || t.description || t.title || "") + "</div></div>").join("") + "</div>";
        }
        if (detail.why_it_matters) h += "<h3>Why This Matters</h3><p>" + U.esc(detail.why_it_matters) + "</p>";
        if (detail.impact) h += "<h3>Impact</h3><p>" + U.esc(detail.impact) + "</p>";
        if (detail.future_outlook) h += "<h3>What Happens Next</h3><p>" + U.esc(detail.future_outlook) + "</p>";
        if (detail.unconfirmed_information) h += '<h3>What Remains Unconfirmed</h3><p style="color:var(--breaking)">' + U.esc(detail.unconfirmed_information) + "</p>";
        if (detail.supporting_sources && detail.supporting_sources.length) {
          h += "<h3>Supporting Sources</h3><ul>" + detail.supporting_sources.map((s) =>
            '<li><a href="' + U.esc(s.url) + '" target="_blank" rel="noopener">' + U.esc(s.domain || s.url) + "</a> — " + U.esc(s.title || "") + "</li>").join("") + "</ul>";
        }
        h += '<div class="article-note">ℹ️ This detailed coverage is AI-assisted, written originally by Reality News from available source material — the publisher\'s copyrighted article is never copied. Verify important details at the original source.</div></div>';
        wrap.innerHTML = h;
        /* 4) post-render verification — spinner must be gone and the detail
           box must actually be in the DOM; otherwise fall back gracefully */
        if (!wrap.querySelector(".detail-box") || wrap.querySelector("#details-loading")) {
          inProcessing();
          return;
        }
        /* SEO: canonical + OG + NewsArticle JSON-LD (blueprint 25.3) */
        try {
          U.seo({
            type: "article",
            description: (art.summary || art.title).slice(0, 180),
            image: art.image || undefined,
          });
          const ld = document.createElement("script");
          ld.type = "application/ld+json";
          ld.textContent = JSON.stringify({
            "@context": "https://schema.org", "@type": "NewsArticle",
            headline: art.title, description: (art.summary || "").slice(0, 300),
            image: art.image ? [art.image] : undefined,
            datePublished: art.published_at, dateModified: art.published_at,
            articleSection: U.catName(art.category),
            author: { "@type": "Organization", name: art.source || "Reality News" },
            publisher: { "@type": "Organization", name: "Reality News" },
            isBasedOn: art.url || undefined,
          });
          document.head.appendChild(ld);
        } catch (e) {}
      })();
    })();
  }

  /* ============ SECTION VIEW ALL (blueprint 4.7) ============ */
  else if (page === "section") {
    const secKey = U.qs("sec") || "today";
    const titles = { today: "Today", yesterday: "Yesterday", last_week: "Last Week", last_month: "Last Month" };
    const title = titles[secKey] || "Today";
    $("sec-name").textContent = title;
    $("sec-crumb").textContent = "Home · " + title;
    document.title = title + " — Reality News";

    const PAGE = 12;
    let pool = [], shown = 0;

    const render = () => {
      const catF = $("filter-cat").value, orderF = $("filter-order").value, dateF = $("filter-date").value;
      let list = pool.filter((a) => !catF || a.category === catF);
      if (dateF) list = list.filter((a) => (a.published_at || "").slice(0, 10) === dateF);
      if (orderF === "newest") list.sort((a, b) => new Date(b.published_at) - new Date(a.published_at));
      else if (orderF === "oldest") list.sort((a, b) => new Date(a.published_at) - new Date(b.published_at));
      else list.sort((a, b) => (b.importance || 0) - (a.importance || 0));
      const slice = list.slice(0, shown + PAGE);
      $("sec-grid").innerHTML = slice.length ? slice.map((a) => U.cardHTML(a)).join("")
        : '<div class="empty-state" style="grid-column:1/-1"><div class="icon">📭</div><h3>No stories match these filters</h3></div>';
      shown = slice.length;
      $("sec-more-wrap").style.display = shown < list.length ? "" : "none";
    };

    (async () => {
      const [live, sec] = await Promise.all([
        A.load("news/latest.json"),
        A.load("news/sections.json").catch(() => null),
      ]);
      const arts = live.articles || [];
      const ids = sec ? ((sec.sections || sec)[secKey] || []) : [];
      const byId = {};
      arts.forEach((a) => { byId[a.id] = a; });
      pool = ids.map((id) => byId[id]).filter(Boolean);
      /* fallback: if sections data missing, derive by date window */
      if (!pool.length) {
        const now = new Date();
        const win = { today: 0, yesterday: 1, last_week: 7, last_month: 28 }[secKey] ?? 0;
        pool = arts.filter((a) => {
          const d = (now - new Date(a.published_at)) / 86400000;
          return win === 0 ? U.isToday(a.published_at) : d >= win - 1 && d < (win === 1 ? 2 : win);
        });
      }
      /* filters */
      const cats = [...new Set(pool.map((a) => a.category))];
      $("filter-cat").innerHTML = '<option value="">All Categories</option>' +
        cats.map((c) => '<option value="' + U.esc(c) + '">' + U.esc(U.catName(c)) + "</option>").join("");
      const dates = [...new Set(pool.map((a) => (a.published_at || "").slice(0, 10)).filter(Boolean))].sort().reverse();
      $("filter-date").innerHTML = '<option value="">All Dates</option>' +
        dates.map((d) => '<option value="' + d + '">' + d + "</option>").join("");
      ["filter-cat", "filter-order", "filter-date"].forEach((id) =>
        document.getElementById(id).addEventListener("change", () => { shown = 0; render(); }));
      document.getElementById("sec-load-more").addEventListener("click", () => { shown += 0; render(); });
      render();
    })();
  }

  /* ============ SEARCH (live) ============ */
  else if (page === "search") {
    const form = $("search-form"), input = $("search-input");
    const doSearch = async () => {
      const q = (input.value || U.qs("q") || "").trim().toLowerCase();
      if (!q) return;
      input.value = q;
      $("results").innerHTML = '<div class="loading-state"><div class="spinner"></div><div class="state-title">Searching...</div></div>';
      let arts = [], events = [];
      try {
        const d = await A.load("news/latest.json");
        await RN_DB.put("live_news", "current", d);
        arts = d.articles || [];
      } catch (e) {
        const c = await RN_DB.get("live_news", "current"); arts = c ? c.value.articles || [] : [];
      }
      try { const idx = await A.load("archive/index.json"); events = idx.events || []; } catch (e) {}
      const sort = $("sort-select").value;
      const catF = $("cat-filter").value;
      let hits = arts.filter((a) =>
        (a.title + " " + (a.summary || "") + " " + (a.source || "")).toLowerCase().includes(q));
      if (catF) hits = hits.filter((a) => a.category === catF);
      hits.sort((a, b) => sort === "oldest" ? new Date(a.published_at) - new Date(b.published_at) : new Date(b.published_at) - new Date(a.published_at));
      const evHits = events.filter((e) => (e.title + " " + (e.description || "")).toLowerCase().includes(q)).slice(0, 5);
      $("result-count").textContent = hits.length + " live results" + (evHits.length ? " · " + evHits.length + " archive events" : "");
      let h = "";
      if (evHits.length) {
        h += '<section class="section"><div class="section-head"><h2>Archive Events</h2></div>' +
          '<div class="context-box"><ul>' + evHits.map((e) =>
            '<li><a href="archive/event.html?slug=' + encodeURIComponent(e.slug) + '">' + U.esc(e.title) + "</a> — " + U.esc(e.date || "") + "</li>").join("") + "</ul></div></section>";
      }
      h += '<section class="section"><div class="section-head"><h2>Live News Results</h2></div>' +
        (hits.length ? '<div class="row-list">' + hits.map(U.rowHTML).join("") + "</div>"
          : '<div class="empty-state"><div class="icon">🔍</div><h3>No results for "' + U.esc(q) + '"</h3><p>Try different keywords or use the <a href="archive/search.html" style="color:var(--accent)">Archive Search</a>.</p></div>') + "</section>";
      $("results").innerHTML = h;
    };
    form.addEventListener("submit", (e) => { e.preventDefault(); doSearch(); });
    $("sort-select").addEventListener("change", doSearch);
    $("cat-filter").addEventListener("change", doSearch);
    if (U.qs("q")) { input.value = U.qs("q"); doSearch(); }
  }

  /* ============ DAILY DIGEST (R8) ============ */
  else if (page === "digest") {
    A.smartLoad("live_news", "news/latest.json", (data) => {
      const arts = (data.articles || []).filter((a) => !a.internal_meta);
      if (!arts.length) { $("digest-content").innerHTML = '<div class="empty-state"><div class="icon">📅</div><h3>No articles yet</h3><p>The digest builds after the first pipeline run.</p></div>'; return; }
      const ranked = [...arts].sort((a, b) => (b.importance || 0) - (a.importance || 0));
      const top = ranked[0];
      const rest = ranked.slice(1, 11);
      $("digest-content").innerHTML =
        '<div class="section-head"><h2>⭐ Top Story of the Day</h2></div>' +
        U.cardHTML(top) +
        '<div class="section-head" style="margin-top:24px"><h2>Top 10 That Matter</h2></div>' +
        '<div class="row-list">' + rest.map(U.rowHTML).join("") + "</div>";
    }, { loadingEl: $("digest-content") });
  }

  /* Jan 2027 owner order: signup/sign-in + all user features (profile,
     bookmarks, collections, reading history, my-news/my-library/my-activity)
     REMOVED permanently. */
});
