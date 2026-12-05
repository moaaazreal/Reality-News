/* Reality News — User Layer
   - Reality Auth sign-in (blueprint: news sign in.txt)
   - Bookmarks / collections, reading history, followed categories, preferences
   - Everything browser-local (IndexedDB + localStorage) until Reality Auth SSO
     is configured via RN_CONFIG.AUTH_URL — the SSO flow will be added here. */

const RN_USER = (() => {
  const C = window.RN_CONFIG;
  const DB = window.RN_DB;

  /* ---------- auth ---------- */
  function session() { return localStorage.getItem("rn_auth_session"); }
  function getSession() {
    const s = session();
    try { return s ? JSON.parse(s) : null; } catch (e) { return null; }
  }
  function isAuthConfigured() { return !!C.AUTH_URL; }

  /* Local account — used until Reality Auth SSO is configured */
  async function localSignIn(email) {
    const name = email.split("@")[0].replace(/[._-]+/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());
    const sess = { email, name, provider: "local-beta", joined: new Date().toISOString() };
    localStorage.setItem("rn_auth_session", JSON.stringify(sess));
    return sess;
  }
  function signOut() {
    localStorage.removeItem("rn_auth_session");
    location.reload();
  }

  function renderUserMenu(wrap) {
    if (!wrap) return;
    const s = getSession();
    if (s) {
      const initial = (s.name || s.email || "U")[0].toUpperCase();
      wrap.innerHTML =
        '<button class="avatar-btn" id="avatar-btn" aria-label="Account menu">' + initial + "</button>" +
        '<div class="user-menu" id="user-menu">' +
          '<div class="menu-head"><strong>' + RN_UI.esc(s.name) + "</strong><small>" + RN_UI.esc(s.email) + " · " + (s.provider === "local-beta" ? "Local Account" : "Reality Auth") + "</small></div>" +
          '<a href="profile.html">👤 My Profile</a>' +
          '<a href="my-library.html">🔖 Saved News</a>' +
          '<a href="my-activity.html">🕘 Reading History</a>' +
          '<a href="my-news.html">📰 My News Feed</a>' +
          '<a href="profile.html#prefs">⚙ Account Preferences</a>' +
          '<button id="signout-btn">↩ Sign Out</button>' +
        "</div>";
      const btn = document.getElementById("avatar-btn");
      const menu = document.getElementById("user-menu");
      btn.addEventListener("click", (e) => { e.stopPropagation(); menu.classList.toggle("open"); });
      document.addEventListener("click", () => menu.classList.remove("open"));
      document.getElementById("signout-btn").addEventListener("click", signOut);
    } else {
      wrap.innerHTML = '<a class="signin-btn" href="signin.html">Sign In</a>';
    }
  }

  /* ---------- bookmarks ---------- */
  async function toggleBookmark(a) {
    const key = "bm_" + (a.id || RN_UI.slugify(a.title || ""));
    const existing = await DB.get("bookmarks", key);
    if (existing) { await DB.del("bookmarks", key); return false; }
    await DB.put("bookmarks", key, { ...a, saved_at: Date.now() });
    return true;
  }
  async function isBookmarked(id) { return !!(await DB.get("bookmarks", "bm_" + id)); }
  async function getBookmarks() { return DB.all("bookmarks"); }

  /* ---------- reading history ---------- */
  async function recordView(a) {
    if (localStorage.getItem("rn_history_paused") === "1") return;
    const key = "hist_" + (a.id || RN_UI.slugify(a.title || ""));
    await DB.put("reading_history", key, { ...a, viewed_at: Date.now() });
    const all = await DB.all("reading_history");
    all.sort((x, y) => y.value.viewed_at - x.value.viewed_at).slice(100)
      .forEach(async (r) => DB.del("reading_history", r.key));
  }
  async function getHistory() {
    const all = await DB.all("reading_history");
    return all.sort((x, y) => y.value.viewed_at - x.value.viewed_at);
  }
  function pauseHistory(paused) { localStorage.setItem("rn_history_paused", paused ? "1" : "0"); }
  function historyPaused() { return localStorage.getItem("rn_history_paused") === "1"; }

  /* ---------- preferences ---------- */
  function getPrefs() {
    try { return JSON.parse(localStorage.getItem("rn_prefs") || "{}"); } catch (e) { return {}; }
  }
  function savePrefs(p) {
    const cur = getPrefs();
    localStorage.setItem("rn_prefs", JSON.stringify({ ...cur, ...p }));
    applyPrefs();
  }
  function followedCategories() { return getPrefs().categories || []; }
  function applyPrefs() {
    const p = getPrefs();
    if (p.fontSize) document.body.setAttribute("data-fontsize", p.fontSize);
    if (p.theme) document.documentElement.setAttribute("data-theme", p.theme);
  }

  /* ---------- personalized ordering ---------- */
  function personalize(articles) {
    const followed = followedCategories();
    if (!followed.length) return articles;
    return [...articles].sort((a, b) =>
      (followed.includes(b.category) ? 1 : 0) - (followed.includes(a.category) ? 1 : 0));
  }

  return {
    getSession, isAuthConfigured, localSignIn, signOut, renderUserMenu,
    toggleBookmark, isBookmarked, getBookmarks,
    recordView, getHistory, pauseHistory, historyPaused,
    getPrefs, savePrefs, followedCategories, personalize
  };
})();
window.RN_USER = RN_USER;
