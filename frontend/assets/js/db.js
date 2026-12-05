/* Reality News — IndexedDB Layer
   Stores: live_news, breaking_news, trending_news, archive_index,
   archive_topics, archive_events, article_details, cache_metadata,
   user_preferences, bookmarks, reading_history, auth_session  */

const RN_DB = (() => {
  const DB_NAME = "reality_news";
  const DB_VERSION = 1;
  const STORES = [
    "live_news", "breaking_news", "trending_news",
    "archive_index", "archive_topics", "archive_events",
    "article_details", "image_metadata", "cache_metadata",
    "user_preferences", "bookmarks", "reading_history", "auth_session"
  ];
  let dbPromise = null;

  function open() {
    if (dbPromise) return dbPromise;
    dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, DB_VERSION);
      req.onupgradeneeded = (e) => {
        const db = e.target.result;
        for (const s of STORES) {
          if (!db.objectStoreNames.contains(s)) {
            db.createObjectStore(s, { keyPath: "key" });
          }
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    return dbPromise;
  }

  async function tx(store, mode, fn) {
    const db = await open();
    return new Promise((resolve, reject) => {
      const t = db.transaction(store, mode);
      const st = t.objectStore(store);
      let result;
      if (fn) result = fn(st);
      t.oncomplete = () => resolve(result && result.result !== undefined ? result.result : result);
      t.onerror = () => reject(t.error);
    });
  }

  return {
    async get(store, key) {
      const db = await open();
      return new Promise((resolve, reject) => {
        const r = db.transaction(store, "readonly").objectStore(store).get(key);
        r.onsuccess = () => resolve(r.result || null);
        r.onerror = () => reject(r.error);
      });
    },
    async put(store, key, value) {
      const db = await open();
      return new Promise((resolve, reject) => {
        const t = db.transaction(store, "readwrite");
        t.objectStore(store).put({ key, value, saved_at: Date.now() });
        t.oncomplete = () => resolve(true);
        t.onerror = () => reject(t.error);
      });
    },
    async del(store, key) {
      const db = await open();
      return new Promise((resolve, reject) => {
        const t = db.transaction(store, "readwrite");
        t.objectStore(store).delete(key);
        t.oncomplete = () => resolve(true);
        t.onerror = () => reject(t.error);
      });
    },
    async all(store) {
      const db = await open();
      return new Promise((resolve, reject) => {
        const r = db.transaction(store, "readonly").objectStore(store).getAll();
        r.onsuccess = () => resolve(r.result || []);
        r.onerror = () => reject(r.error);
      });
    },
    async clear(store) {
      const db = await open();
      return new Promise((resolve, reject) => {
        const t = db.transaction(store, "readwrite");
        t.objectStore(store).clear();
        t.oncomplete = () => resolve(true);
        t.onerror = () => reject(t.error);
      });
    }
  };
})();
window.RN_DB = RN_DB;
