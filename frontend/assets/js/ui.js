/* Reality News — Shared UI: header, nav, footer, cards, ticker, ads, theme */

const RN_UI = (() => {
  const C = window.RN_CONFIG;

  /* ---------- helpers ---------- */
  function esc(s) {
    if (s == null) return "";
    return String(s).replace(/[&<>"']/g, (m) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m]));
  }
  function catName(id) {
    const c = C.CATEGORIES.find((x) => x.id === id);
    return c ? c.name : (id || "News").replace(/^\w/, (m) => m.toUpperCase());
  }
  function timeAgo(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    const s = Math.floor((Date.now() - d.getTime()) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return Math.floor(s / 60) + "m ago";
    if (s < 86400) return Math.floor(s / 3600) + "h ago";
    if (s < 604800) return Math.floor(s / 86400) + "d ago";
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  }
  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (isNaN(d)) return "";
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) +
      " · " + d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  }
  function slugify(s) {
    return String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80);
  }
  function qs(name) {
    return new URLSearchParams(location.search).get(name);
  }
  function isToday(iso) {
    if (!iso) return false;
    const d = new Date(iso);
    if (isNaN(d)) return false;
    /* Pakistan Standard Time (UTC+5) calendar-day comparison */
    const pk = new Date(d.getTime() + 5 * 3600000);
    const nowPk = new Date(Date.now() + 5 * 3600000);
    return pk.toISOString().slice(0, 10) === nowPk.toISOString().slice(0, 10);
  }

  /* ---------- SEO (blueprint 25) — canonical, Open Graph, Twitter, JSON-LD ---------- */
  const SITE_URL = "https://reality-news.netlify.app";
  const SITE_PATH = location.pathname.replace(/\/archive\/.*/, "/archive/index.html") === "/archive/index.html"
    ? location.pathname : location.pathname; // keep as-is
  function setMeta(attr, key, content) {
    let el = document.head.querySelector("meta[" + attr + '="' + key + '"]');
    if (!el) { el = document.createElement("meta"); el.setAttribute(attr, key); document.head.appendChild(el); }
    el.setAttribute("content", content);
  }
  function setLink(rel, href) {
    let el = document.head.querySelector('link[rel="' + rel + '"]');
    if (!el) { el = document.createElement("link"); el.setAttribute("rel", rel); document.head.appendChild(el); }
    el.setAttribute("href", href);
  }
  function seo(opts) {
    try {
      const o = opts || {};
      const relPath = location.pathname.replace(/^\/+/, "") || "index.html";
      const url = SITE_URL + "/" + relPath.replace(/index\.html$/, "");
      const title = document.title || "Reality News";
      const desc = o.description || (document.querySelector('meta[name="description"]')?.content) || "Reality News — Live News. Historical Knowledge.";
      const img = o.image || SITE_URL + "/assets/images/og-cover.png";
      setLink("canonical", url);
      setMeta("name", "description", desc);
      setMeta("property", "og:site_name", "Reality News");
      setMeta("property", "og:title", title);
      setMeta("property", "og:description", desc);
      setMeta("property", "og:url", url);
      setMeta("property", "og:type", o.type || "website");
      setMeta("property", "og:image", img.startsWith("http") ? img : SITE_URL + "/" + img.replace(/^\/+/, ""));
      setMeta("name", "twitter:card", "summary_large_image");
      setMeta("name", "twitter:title", title);
      setMeta("name", "twitter:description", desc);
      setMeta("name", "twitter:image", SITE_URL + "/assets/images/og-cover.png");
      setLink("alternate", SITE_URL + "/");
    } catch (e) { /* SEO is best-effort */ }
  }
  function orgJsonLd() {
    try {
      const ld = document.createElement("script");
      ld.type = "application/ld+json";
      ld.textContent = JSON.stringify({
        "@context": "https://schema.org",
        "@graph": [
          { "@type": "Organization", "name": "Reality News", "url": SITE_URL,
            "parentOrganization": { "@type": "Organization", "name": "Reality Corporation" },
            "description": "Independent digital news platform — live global news and a historical archive." },
          { "@type": "WebSite", "name": "Reality News", "url": SITE_URL,
            "potentialAction": { "@type": "SearchAction",
              "target": SITE_URL + "/search.html?q={search_term_string}", "query-input": "required name=search_term_string" } }
        ],
      });
      document.head.appendChild(ld);
    } catch (e) {}
  }

  /* ---------- theme (default: light) ---------- */
  function applyTheme() {
    const pref = localStorage.getItem("rn_theme");
    const theme = pref || "light";
    document.documentElement.setAttribute("data-theme", theme);
  }
  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme");
    const next = cur === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("rn_theme", next);
  }

  /* ---------- ads (working injection — scripts must execute) ---------- */
  function adSlotHTML(type, label) {
    if (!C.ADSTERRA.ENABLED) return "";
    const map = { native: "native", b728: "b728", b300: "b300", b600: "b600" };
    if (!map[type]) return "";
    return '<div class="ad-slot" data-rn-ad="' + map[type] + '">' +
      '<div class="ad-label">' + esc(label || "Advertisement") + "</div></div>";
  }

  /* Creates REAL script elements (innerHTML scripts never execute) */
  function mountAdSlots(root) {
    (root || document).querySelectorAll("[data-rn-ad]:not([data-rn-mounted])").forEach((el) => {
      el.setAttribute("data-rn-mounted", "1");
      const type = el.getAttribute("data-rn-ad");
      const conf = { native: C.ADSTERRA.NATIVE_BANNER, b728: C.ADSTERRA.BANNER_728x90, b300: C.ADSTERRA.BANNER_160x300, b600: C.ADSTERRA.BANNER_160x600 }[type];
      if (!conf || !C.ADSTERRA.ENABLED) return;
      try {
        const tpl = document.createElement("div");
        tpl.innerHTML = conf;
        [...tpl.querySelectorAll("script")].forEach((old) => {
          const s = document.createElement("script");
          [...old.attributes].forEach((a) => s.setAttribute(a.name, a.value));
          if (old.src) s.src = old.src;
          else s.textContent = old.textContent;
          el.appendChild(s);
        });
      } catch (e) { /* ad failure must never break the page */ }
    });
  }

  function injectGlobalAds() {
    if (!C.ADSTERRA.ENABLED) return;
    /* Social Bar: injected DIRECTLY into body (not a hidden container —
       hidden holders break the floating bar). POPUNDER is banned (owner). */
    try {
      const conf = C.ADSTERRA.SOCIAL_BAR;
      if (conf && document.querySelector("script[data-rn-socialbar]") === null) {
        const tpl = document.createElement("div");
        tpl.innerHTML = conf;
        [...tpl.querySelectorAll("script")].forEach((old) => {
          const s = document.createElement("script");
          s.setAttribute("data-rn-socialbar", "1");
          [...old.attributes].forEach((a) => s.setAttribute(a.name, a.value));
          if (old.src) s.src = old.src;
          else s.textContent = old.textContent;
          document.body.appendChild(s);
        });
      }
    } catch (e) { /* ad failure must never break the page */ }
    /* Dec 22 owner: sticky corner ads — bottom-left + bottom-right (desktop
       wide screens only, above the social bar). Correct unit dimensions:
       both corners use the 160x300 banner. */
    try {
      if (!document.getElementById("rn-sticky-ad-left")) {
        const mk = (id, cls, type) => {
          const d = document.createElement("div");
          d.id = id; d.className = cls;
          d.innerHTML = '<div class="ad-label">Advertisement</div>' +
            '<div data-rn-ad="' + type + '"></div>';
          document.body.appendChild(d);
        };
        mk("rn-sticky-ad-left", "rn-sticky-ad rn-sticky-ad-left", "b300");
        mk("rn-sticky-ad-right", "rn-sticky-ad rn-sticky-ad-right", "b300");
        mountAdSlots(document.getElementById("rn-sticky-ad-left"));
        mountAdSlots(document.getElementById("rn-sticky-ad-right"));
      }
    } catch (e) { /* never break the page */ }
  }

  /* ---------- header / footer ---------- */
  /* Base path prefix: archive pages live in /archive/ so root-page links need ../ */
  const BASE = location.pathname.indexOf("/archive/") !== -1 ? "../" : "";
  function page(p) { return BASE + p; }

  const NAV = [
    ["index.html", "Home"], ["latest.html", "Latest"], ["breaking.html", "Breaking"],
    ["category.html?cat=world", "World"], ["category.html?cat=pakistan", "Pakistan"],
    ["category.html?cat=technology", "Tech"], ["category.html?cat=ai", "AI"],
    ["category.html?cat=business", "Business"], ["category.html?cat=science", "Science"],
    ["category.html?cat=sports", "Sports"], ["trending.html", "Trending"],
    ["archive/index.html", "Archive"], ["search.html", "Search"]
  ];

  function isActive(href) {
    const path = location.pathname.split("/").pop() || "index.html";
    const [file, q] = href.split("?");
    if (file !== path) return false;
    if (!q) return true;
    return location.search.includes(q.split("=")[1]);
  }

  function renderHeader() {
    const el = document.getElementById("site-header");
    if (!el) return;
    const cat = C.CATEGORIES;
    const onArchive = BASE !== "";
    el.innerHTML =
      (onArchive ? '<div class="wrap" style="background:var(--accent,#1a3c6e);color:#fff;text-align:center;padding:7px 0;font-size:13px"><a href="' + page("index.html") + '" style="color:#fff;text-decoration:none;font-weight:600">← Back to Live News</a><span style="opacity:.75"> | You are viewing Reality News Archive</span></div>' : "") +
      '<div class="header-top"><div class="wrap" style="display:flex;align-items:center;justify-content:space-between;width:100%;gap:12px;">' +
        '<a class="logo" href="' + page("index.html") + '">REALITY <span>NEWS</span><small>' + esc(C.TAGLINE) + "</small></a>" +
        '<div class="header-actions">' +
          '<button class="icon-btn" id="theme-toggle" title="Dark / Light mode" aria-label="Toggle theme">◐</button>' +
          '<div class="user-menu-wrap" id="user-menu-wrap"></div>' +
        "</div></div></div>" +
      '<nav class="main-nav"><div class="wrap"><ul>' +
        NAV.map(([href, label]) => '<li><a href="' + page(href) + '" class="' + (isActive(href) ? "active" : "") + '">' + esc(label) + "</a></li>").join("") +
      "</ul></div></nav>";

    document.getElementById("theme-toggle").addEventListener("click", toggleTheme);
    if (window.RN_USER) window.RN_USER.renderUserMenu(document.getElementById("user-menu-wrap"));
  }

  function renderFooter() {
    const el = document.getElementById("site-footer");
    if (!el) return;
    const cat = C.CATEGORIES;
    const year = new Date().getFullYear();
    el.innerHTML =
      '<div class="wrap"><div class="footer-grid">' +
        '<div class="footer-col"><a class="logo" href="' + page("index.html") + '" style="font-size:24px">REALITY <span>NEWS</span></a>' +
          '<p class="footer-about">An independent digital news platform. Latest international and Pakistani news, breaking developments, and a historical archive of events, topics and timelines.</p></div>' +
        '<div class="footer-col"><h4>Live News</h4><ul>' +
          '<li><a href="' + page("digest.html") + '">Daily Digest</a></li>' +
          cat.slice(0, 6).map((c) => '<li><a href="' + page("category.html?cat=" + c.id) + '">' + esc(c.name) + "</a></li>").join("") +
        "</ul></div>" +
        '<div class="footer-col"><h4>Archive</h4><ul>' +
          '<li><a href="' + page("archive/index.html") + '">Archive Home</a></li><li><a href="' + page("archive/search.html") + '">Historical Search</a></li>' +
          '<li><a href="' + page("archive/topics.html") + '">Topic Encyclopedia</a></li><li><a href="' + page("archive/years.html") + '">Years & Decades</a></li>' +
          '<li><a href="' + page("archive/timelines.html") + '">Timelines</a></li><li><a href="' + page("archive/events.html") + '">Historical Events</a></li>' +
        "</ul></div>" +
        '<div class="footer-col"><h4>Reality</h4><ul>' +
          '<li><a href="' + page("about.html") + '">About Us</a></li><li><a href="' + page("editorial-policy.html") + '">Editorial Policy</a></li>' +
          '<li><a href="' + page("corrections.html") + '">Corrections</a></li><li><a href="' + page("advertising.html") + '">Advertising</a></li>' +
          '<li><a href="' + page("privacy-policy.html") + '">Privacy Policy</a></li><li><a href="' + page("terms.html") + '">Terms of Use</a></li>' +
          '<li><a href="' + page("contact.html") + '">Contact</a></li>' +
        "</ul></div>" +
      "</div>" +
      /* Dec 22 owner: NO ads in the footer — ads live in-content, sticky
         corners and the social bar instead */
      '<div class="footer-bottom"><span>© ' + year + ' <a href="https://realitycorp.netlify.app" target="_blank" rel="noopener" style="color:var(--accent)">Developed by Reality Corporation</a> · Reality News</span>' +
      '<span>AI-assisted summaries are labelled. Always read the original publisher report.</span></div></div>';
  }

  /* ---------- breaking ticker ---------- */
  function renderTicker(articles) {
    const bar = document.getElementById("breaking-ticker");
    if (!bar) return;
    const items = (articles || []).slice(0, 12);
    if (!items.length) { bar.style.display = "none"; return; }
    const links = items.map((a) =>
      '<a href="' + page("article.html?id=") + encodeURIComponent(a.id || a.slug) + '">' + esc(a.title) + "</a>").join("");
    bar.innerHTML =
      '<div class="ticker-label">Breaking</div>' +
      '<div class="ticker-track"><div class="ticker-inner">' + links + links + "</div></div>";
    bar.style.display = "flex";
  }

  /* ---------- cards ---------- */
  function imageHTML(a, cls) {
    if (a.image && a.image.startsWith("http")) {
      return '<img class="' + cls + '" loading="lazy" src="' + esc(a.image) + '" alt="' + esc(a.title) +
        '" onerror="this.outerHTML=\'<div class=&quot;card-img-placeholder&quot;>' + esc(catName(a.category).slice(0, 2).toUpperCase()) + '</div>\'">';
    }
    return '<div class="card-img-placeholder">' + esc(catName(a.category).slice(0, 2).toUpperCase()) + "</div>";
  }

  function cardHTML(a, opts = {}) {
    const id = encodeURIComponent(a.id || a.slug);
    const badges = [];
    if (a.breaking) badges.push('<span class="badge breaking">Breaking</span>');
    badges.push('<span class="badge cat">' + esc(catName(a.category)) + "</span>");
    if (a.ai_processed) badges.push('<span class="badge ai" title="AI-assisted summary">AI Summary</span>');
    return (
      '<article class="card">' +
      '<a href="' + page("article.html?id=") + id + '">' + imageHTML(a, "card-img") + "</a>" +
      '<div class="card-body">' +
        '<div class="card-meta">' + badges.join("") + "<span>" + esc(a.source || "") + "</span><span>" + timeAgo(a.published_at) + "</span></div>" +
        '<h3 class="card-title"><a href="' + page("article.html?id=") + id + '">' + esc(a.title) + "</a></h3>" +
        (opts.noSummary ? "" : '<p class="card-summary">' + esc(a.summary || "") + "</p>") +
        '<div class="card-actions">' +
          '<a class="chip-btn" href="' + page("article.html?id=") + id + '">Read More →</a>' +
          '<button class="chip-btn bm-btn" data-id="' + id + '" data-title="' + esc(a.title) + '">🔖 Bookmark</button>' +
          '<button class="chip-btn sh-btn" data-id="' + id + '">↗ Share</button>' +
        "</div>" +
      "</div></article>"
    );
  }

  function rowHTML(a) {
    const id = encodeURIComponent(a.id || a.slug);
    return (
      '<article class="row-item">' +
      '<a href="' + page("article.html?id=") + id + '">' + imageHTML(a, "card-img") + "</a>" +
      '<div class="card-body">' +
        '<div class="card-meta">' +
          '<span class="badge cat">' + esc(catName(a.category)) + "</span>" +
          (a.ai_processed ? '<span class="badge ai">AI Summary</span>' : "") +
          "<span>" + esc(a.source || "") + "</span><span>" + fmtDate(a.published_at) + "</span></div>" +
        '<h3 class="card-title"><a href="' + page("article.html?id=") + id + '">' + esc(a.title) + "</a></h3>" +
        '<p class="card-summary">' + esc(a.summary || "") + "</p>" +
        '<div class="card-actions"><a class="chip-btn" href="' + page("article.html?id=") + id + '">Read More →</a>' +
        '<button class="chip-btn bm-btn" data-id="' + id + '" data-title="' + esc(a.title) + '">🔖 Bookmark</button></div>' +
      "</div></article>"
    );
  }

  /* Global delegation for bookmark / share buttons */
  function bindCardActions(root) {
    (root || document).addEventListener("click", (e) => {
      const bm = e.target.closest(".bm-btn");
      const sh = e.target.closest(".sh-btn");
      if (bm) {
        e.preventDefault();
        window.RN_USER.toggleBookmark({ id: bm.dataset.id, title: bm.dataset.title || "" });
        bm.classList.toggle("active", window.RN_USER.isBookmarked(bm.dataset.id));
      }
      if (sh) {
        e.preventDefault();
        const url = location.origin + location.pathname.replace(/[^/]*$/, "") + "article.html?id=" + sh.dataset.id;
        if (navigator.share) navigator.share({ title: document.title, url }).catch(() => {});
        else { navigator.clipboard.writeText(url).then(() => alert("Link copied: " + url)); }
      }
    });
  }

  function renderSkeletons(el, n, cls) {
    let h = "";
    for (let i = 0; i < (n || 6); i++) h += '<div class="skel ' + (cls || "skel-card") + '"></div>';
    el.innerHTML = '<div class="grid ' + (cls === "skel-row" ? "" : "grid-4") + '">' + h + "</div>";
  }

  function init() {
    applyTheme();
    seo();
    if (location.pathname.indexOf("/archive/") === -1) orgJsonLd();
    renderHeader();
    renderFooter();
    injectGlobalAds();
    /* ad-shield: render verification + resilient re-injection + anti-adblock notice */
    try {
      const sh = document.createElement("script");
      sh.src = BASE + "assets/js/ad-shield.js";
      document.body.appendChild(sh);
    } catch (e) {}
    bindCardActions(document);
    mountAdSlots(document);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/service-worker.js").catch(() => {});
    }
  }

  return { esc, catName, timeAgo, fmtDate, slugify, qs, isToday, page, BASE, seo, orgJsonLd, cardHTML, rowHTML, imageHTML,
           renderTicker, adSlotHTML, mountAdSlots, renderSkeletons, init, toggleTheme, applyTheme };
})();
window.RN_UI = RN_UI;
document.addEventListener("DOMContentLoaded", () => RN_UI.init());
