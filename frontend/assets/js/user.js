/* Reality News — User Layer
   - Reality Auth sign-in (blueprint: news sign in.txt)
   - Bookmarks / collections, reading history, followed categories, preferences
   - Everything browser-local (IndexedDB + localStorage) until Reality Auth SSO
     is configured via RN_CONFIG.AUTH_URL — the SSO flow will be added here. */

const RN_USER = (() => {
  const C = window.RN_CONFIG;
  const DB = window.RN_DB;
  const A = window.RN_API;

  /* ---------- auth (Reality Auth first-party mode, blueprint 19.1/19.3) ----------
     Reality News uses the Reality Auth Supabase project directly:
     signInWithPassword() against the SAME account system as realityauth.netlify.app.
     The hosted consent (authorize.html) flow activates once the app is registered
     in the Reality Auth owner console. */
  let _sb = null;
  async function sb() {
    if (_sb) return _sb;
    if (!window.supabase) await A.loadScript("https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/dist/umd/supabase.min.js");
    _sb = window.supabase.createClient(C.SUPABASE.URL, C.SUPABASE.ANON_KEY);
    return _sb;
  }

  function session() { return localStorage.getItem("rn_auth_session"); }
  function getSession() {
    const s = session();
    try { return s ? JSON.parse(s) : null; } catch (e) { return null; }
  }
  function isAuthConfigured() { return !!(C.AUTH_URL && C.SUPABASE && C.SUPABASE.URL); }

  /* Real Reality Auth sign-in (email + password, shared with realityauth.netlify.app) */
  async function signIn(email, password) {
    const client = await sb();
    const { data, error } = await client.auth.signInWithPassword({ email, password });
    if (error) {
      const msg = error.message === "Invalid login credentials"
        ? "Wrong email or password. If you don't have a Reality account yet, create one first."
        : error.message === "Email not confirmed"
        ? "Please confirm your email first — check your inbox for the verification link."
        : error.message;
      throw new Error(msg);
    }
    let name = (data.user.email || "").split("@")[0];
    let role = null;
    try {
      const { data: prof } = await client.from("profiles").select("full_name, role").eq("id", data.user.id).single();
      if (prof) { name = prof.full_name || name; role = prof.role || null; }
    } catch (e) { /* profile read is best-effort */ }
    const sess = {
      email: data.user.email, name, role,
      user_id: data.user.id,
      provider: "reality-auth", joined: data.user.created_at || new Date().toISOString(),
      signed_in_at: new Date().toISOString(),
    };
    localStorage.setItem("rn_auth_session", JSON.stringify(sess));
    return sess;
  }

  /* Guest (browser-only) mode — clearly NOT a Reality Auth session */
  async function localSignIn(email) {
    const name = email.split("@")[0].replace(/[._-]+/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());
    const sess = { email, name, provider: "guest-local", joined: new Date().toISOString() };
    localStorage.setItem("rn_auth_session", JSON.stringify(sess));
    return sess;
  }
  async function signOut() {
    try { if (_sb) await _sb.auth.signOut(); } catch (e) {}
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
          '<div class="menu-head"><strong>' + RN_UI.esc(s.name) + "</strong><small>" + RN_UI.esc(s.email) + " · " + (s.provider === "reality-auth" ? "Reality Auth" : "Guest (browser only)") + "</small></div>" +
          '<a href="' + RN_UI.page("profile.html") + '">👤 My Profile</a>' +
          '<a href="' + RN_UI.page("my-library.html") + '">🔖 Saved News</a>' +
          '<a href="' + RN_UI.page("my-activity.html") + '">🕘 Reading History</a>' +
          '<a href="' + RN_UI.page("my-news.html") + '">📰 My News Feed</a>' +
          '<a href="' + RN_UI.page("profile.html") + '#prefs">⚙ Account Preferences</a>' +
          '<button id="signout-btn">↩ Sign Out</button>' +
        "</div>";
      const btn = document.getElementById("avatar-btn");
      const menu = document.getElementById("user-menu");
      btn.addEventListener("click", (e) => { e.stopPropagation(); menu.classList.toggle("open"); });
      document.addEventListener("click", () => menu.classList.remove("open"));
      document.getElementById("signout-btn").addEventListener("click", signOut);
    } else {
      wrap.innerHTML = '<a class="signin-btn" href="' + RN_UI.page("signin.html") + '">Sign In</a>';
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

  /* ---------- personalized ordering + hidden categories (blueprint 19.4) ---------- */
  function hiddenCategories() { return getPrefs().hidden_categories || []; }
  function personalize(articles) {
    const followed = followedCategories();
    const hidden = hiddenCategories();
    let out = articles;
    if (hidden.length) out = out.filter((a) => !hidden.includes(a.category));
    if (followed.length) {
      out = [...out].sort((a, b) =>
        (followed.includes(b.category) ? 1 : 0) - (followed.includes(a.category) ? 1 : 0));
    }
    return out;
  }

  /* ---------- collections (blueprint 19.5) ---------- */
  function getCollections() {
    try { return JSON.parse(localStorage.getItem("rn_collections") || "[]"); } catch (e) { return []; }
  }
  function _saveCollections(cols) { localStorage.setItem("rn_collections", JSON.stringify(cols)); }
  function createCollection(name) {
    const cols = getCollections();
    const id = "col_" + Date.now().toString(36);
    cols.push({ id, name: String(name).slice(0, 60), created_at: Date.now(), items: [] });
    _saveCollections(cols);
    return id;
  }
  function renameCollection(id, name) {
    const cols = getCollections();
    const c = cols.find((x) => x.id === id);
    if (c) { c.name = String(name).slice(0, 60); _saveCollections(cols); }
    return c;
  }
  function deleteCollection(id) {
    _saveCollections(getCollections().filter((x) => x.id !== id));
  }
  function addToCollection(id, article) {
    const cols = getCollections();
    const c = cols.find((x) => x.id === id);
    if (!c) return false;
    if (!c.items.some((x) => x.id === article.id)) {
      c.items.push({ ...article, saved_at: Date.now() });
      _saveCollections(cols);
    }
    return true;
  }
  function removeFromCollection(id, articleId) {
    const cols = getCollections();
    const c = cols.find((x) => x.id === id);
    if (!c) return;
    c.items = c.items.filter((x) => x.id !== articleId);
    _saveCollections(cols);
  }
  function getCollectionItems(id) { return (getCollections().find((x) => x.id === id) || {}).items || []; }

  /* ---------- followed topics (blueprint 19.7) ---------- */
  function followedTopics() { return getPrefs().follow_topics || []; }
  function toggleFollowTopic(name) {
    const p = getPrefs();
    const list = p.follow_topics || [];
    const i = list.findIndex((t) => t.toLowerCase() === String(name).toLowerCase());
    if (i >= 0) list.splice(i, 1); else list.push(String(name).slice(0, 60));
    savePrefs({ follow_topics: list });
    return list.includes(String(name));
  }

  return {
    getSession, isAuthConfigured, signIn, localSignIn, signOut, renderUserMenu,
    toggleBookmark, isBookmarked, getBookmarks,
    getCollections, createCollection, renameCollection, deleteCollection,
    addToCollection, removeFromCollection, getCollectionItems,
    followedTopics, toggleFollowTopic,
    recordView, getHistory, pauseHistory, historyPaused,
    getPrefs, savePrefs, followedCategories, hiddenCategories, personalize
  };
})();
window.RN_USER = RN_USER;
