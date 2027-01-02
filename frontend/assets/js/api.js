/* Reality News — Smart News Loading & Data Layer
   Production: Firestore (news_data / archive_data collections)
   Fallback chain: Firestore -> local JSON (dev) -> IndexedDB cache

   Blueprint states: first load / cached instant / background version check /
   updated / up-to-date / offline with cache / offline without cache / failed */

const RN_API = (() => {
  const C = window.RN_CONFIG;
  let fbState = "uninitialized"; // uninitialized | ready | unavailable

  function dataUrl(path) {
    return (C.DATA_BASE ? C.DATA_BASE.replace(/\/$/, "") : "data") + "/" + path;
  }

  /* ---------- Firebase (lazy compat SDK loader) ---------- */
  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error("Failed to load " + src));
      document.head.appendChild(s);
    });
  }

  async function getFirestore() {
    if (!C.FIREBASE || !C.FIREBASE.ENABLED) return null;
    if (fbState === "ready") return window.firebase.firestore();
    if (fbState === "unavailable") return null;
    try {
      if (!window.firebase) {
        await loadScript("https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js");
        await loadScript("https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js");
      }
      if (!firebase.apps.length) firebase.initializeApp(C.FIREBASE);
      fbState = "ready";
      return firebase.firestore();
    } catch (e) {
      fbState = "unavailable";
      return null;
    }
  }

  async function fsGet(collection, docId) {
    try {
      const fs = await getFirestore();
      if (!fs) return null;
      const snap = await fs.collection(collection).doc(docId).get({ source: "server" });
      if (!snap.exists) return null;
      return snap.data();
    } catch (e) {
      return null;
    }
  }

  /* Create-only write (used by archive_search_queue; server rules restrict it) */
  async function fsCreate(collection, docId, data) {
    try {
      const fs = await getFirestore();
      if (!fs) return false;
      await fs.collection(collection).doc(docId).set({ ...data, created_at: new Date().toISOString() });
      return true;
    } catch (e) {
      return false;
    }
  }

  /* ---------- Raw JSON (dev fallback) ---------- */
  async function fetchJSON(url, timeoutMs = 15000) {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await fetch(url, { signal: ctrl.signal, cache: "no-cache" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const json = await res.json();
      if (!json || typeof json !== "object") throw new Error("Invalid JSON structure");
      return json;
    } finally {
      clearTimeout(t);
    }
  }

  /* Resolve latest data: Firestore first, JSON fallback */
  async function resolveData(kind, path) {
    const fsData = await fsGet("news_data", kind.replace("_news", "") === kind ? kind : kind.replace("_news", ""));
    if (fsData && fsData.articles) return fsData;
    try { return await fetchJSON(dataUrl(path)); } catch (e) { return null; }
  }

  async function resolveArchive(kind, path) {
    if (kind === "archive_index") {
      const d = await fsGet("archive_data", "index");
      if (d) return d;
    }
    try { return await fetchJSON(dataUrl(path)); } catch (e) { return null; }
  }

  /* ---------- Loading state helpers ---------- */
  function setLoading(loadingEl, title, sub, isError) {
    if (!loadingEl) return;
    loadingEl.innerHTML =
      '<div class="spinner"></div>' +
      '<div class="state-title"></div>' +
      (sub ? '<div class="state-sub' + (isError ? " error" : "") + '"></div>' : "");
    loadingEl.querySelector(".state-title").textContent = title;
    if (sub) loadingEl.querySelector(".state-sub").textContent = sub;
    loadingEl.style.display = "";
  }
  function hideLoading(loadingEl) { if (loadingEl) loadingEl.style.display = "none"; }
  function setStatus(statusEl, sub, isError) {
    if (!statusEl) return;
    statusEl.textContent = sub || "";
    statusEl.classList.toggle("error", !!isError);
    statusEl.style.display = sub ? "" : "none";
  }

  function showUpdateToast(ok) {
    let toast = document.getElementById("rn-update-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.id = "rn-update-toast";
      toast.className = "update-toast";
      document.body.appendChild(toast);
    }
    toast.classList.toggle("stale", !ok);
    toast.innerHTML = '<span class="dot"></span><span></span>';
    toast.lastElementChild.textContent = ok ? "News Updated" : "Update Failed — showing saved news";
    toast.classList.add("show");
    clearTimeout(toast._t);
    toast._t = setTimeout(() => toast.classList.remove("show"), 3200);
  }

  function isValidData(data, extra) {
    if (!data || typeof data !== "object") return false;
    const arr = data.articles || data.events || data.topics || data.years;
    if (Array.isArray(arr)) return true;
    if (data.version !== undefined) return true;
    return extra ? extra(data) : false;
  }

  /* ---------- Core smart loader ---------- */
  async function smartLoad(kind, path, onLoad, opts = {}) {
    const statusEl = typeof opts.statusEl === "string" ? document.getElementById(opts.statusEl) : opts.statusEl;
    const loadingEl = typeof opts.loadingEl === "string" ? document.getElementById(opts.loadingEl) : opts.loadingEl;

    let cached = null;
    try { cached = await RN_DB.get(kind, "current"); } catch (e) {}

    /* --- Offline --- */
    if (!navigator.onLine) {
      if (cached && cached.data) {
        hideLoading(loadingEl);
        onLoad(cached.data, { state: "cached", offline: true, saved_at: cached.saved_at });
        setStatus(statusEl, "Showing Saved News · Offline — previously loaded news displayed", false);
      } else {
        setLoading(loadingEl, "Unable to Load News", "No internet connection and no saved data. Reconnect and try again.", true);
      }
      return;
    }

    /* --- Cached: show instantly, verify freshness in background --- */
    if (cached && cached.data) {
      hideLoading(loadingEl);
      onLoad(cached.data, { state: "cached", saved_at: cached.saved_at });
      setStatus(statusEl, "Loading News... Checking for updates in the background");
      backgroundUpdate(kind, path, cached, onLoad, statusEl);
      return;
    }

    /* --- First visit --- */
    setLoading(loadingEl, "Loading News for the First Time...", "Fetching initial news data");
    const data = kind.startsWith("archive")
      ? await resolveArchive(kind, path)
      : await resolveData(kind, path);
    if (data && isValidData(data, opts.validate)) {
      await RN_DB.put(kind, "current", data);
      hideLoading(loadingEl);
      setStatus(statusEl, "");
      onLoad(data, { state: "first_load" });
    } else {
      setLoading(loadingEl, "Unable to Load News", "Update failed. Please refresh the page to try again.", true);
    }
  }

  /* Background: re-resolve, compare versions, update if newer */
  async function backgroundUpdate(kind, path, cached, onLoad, statusEl) {
    try {
      const data = kind.startsWith("archive")
        ? await resolveArchive(kind, path)
        : await resolveData(kind, path);
      if (data && isValidData(data)) {
        const cachedVer = (cached.version || "0").toString();
        const remoteVer = (data.version || "0").toString();
        if (remoteVer !== cachedVer) {
          await RN_DB.put(kind, "current", data);
          onLoad(data, { state: "updated" });
          showUpdateToast(true);
          setStatus(statusEl, "");
        } else {
          setStatus(statusEl, "");
          showUpdateToast(true);
        }
      }
    } catch (err) {
      setStatus(statusEl, "Showing Saved News · Update Failed", true);
      showUpdateToast(false);
    }
  }

  /* ---------- On-demand loaders (archive topics/events) ----------
     Jan 2027 fix (owner: images "rarely show"): B2 image URLs carry a
     download-authorization token that rotates on every pipeline run, so a
     topic doc cached in IndexedDB for days keeps a DEAD image URL. Topic and
     event caches now expire after 6h (pipeline refreshes URLs at least 4x
     per day), so image URLs are never more than one run stale. */
  const ARCHIVE_CACHE_TTL_MS = 6 * 3600 * 1000;
  function cacheFresh(entry) {
    return !!(entry && entry.data && entry.saved_at &&
      (Date.now() - entry.saved_at) < ARCHIVE_CACHE_TTL_MS);
  }

  async function loadArchiveTopic(slug) {
    const cached = await RN_DB.get("archive_topics", slug);
    if (cacheFresh(cached)) return cached.value;
    const fsData = await fsGet("archive_data", "topic_" + slug);
    if (fsData) { await RN_DB.put("archive_topics", slug, fsData); return fsData; }
    if (cached) return cached.value; /* offline fallback: stale beats nothing */
    const data = await fetchJSON(dataUrl("archive/topics/" + slug + ".json"));
    await RN_DB.put("archive_topics", slug, data);
    return data;
  }

  async function loadArchiveEvent(slug) {
    const cached = await RN_DB.get("archive_events", slug);
    if (cacheFresh(cached)) return cached.value;
    const fsData = await fsGet("archive_data", "event_" + slug);
    if (fsData) { await RN_DB.put("archive_events", slug, fsData); return fsData; }
    if (cached) return cached.value; /* offline fallback: stale beats nothing */
    const data = await fetchJSON(dataUrl("archive/events/" + slug + ".json"));
    await RN_DB.put("archive_events", slug, data);
    return data;
  }

  /* Simple load: Firestore news doc -> JSON fallback (used by ticker/trending/search/sections) */
  async function load(path) {
    const kind = path.includes("breaking") ? "breaking_news"
      : path.includes("trending") ? "trending_news"
      : path.includes("latest") ? "live_news"
      : path.includes("sections") ? "sections"
      : null;
    if (kind) {
      const fsData = await fsGet("news_data", kind === "sections" ? "sections" : kind.replace("_news", ""));
      if (fsData && (fsData.articles || fsData.sections)) return fsData;
    } else if (path.includes("archive/index")) {
      const d = await fsGet("archive_data", "index");
      if (d) return d;
    }
    return fetchJSON(dataUrl(path));
  }

  /* Full article details (Blueprint Section 7) */
  async function loadArticleDetail(id) {
    const cached = await RN_DB.get("article_details", "detail_" + id);
    if (cached) return cached.value;
    const fsData = await fsGet("article_details", id);
    if (fsData && fsData.status) {
      await RN_DB.put("article_details", "detail_" + id, fsData);
      return fsData;
    }
    try {
      const data = await fetchJSON(dataUrl("article-details/" + id + ".json"));
      await RN_DB.put("article_details", "detail_" + id, data);
      return data;
    } catch (e) {
      return null;
    }
  }

  async function getManifest() {
    const d = await fsGet("news_data", "manifest");
    if (d) return d;
    try { return await fetchJSON(dataUrl("news/manifest.json")); } catch (e) { return null; }
  }

  return { smartLoad, load, getManifest, dataUrl, loadArchiveTopic, loadArchiveEvent, getFirestore, loadArticleDetail, fsGet, fsCreate };
})();
window.RN_API = RN_API;
