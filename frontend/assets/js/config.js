/* Reality News — Site Configuration
   Production architecture:
   - Netlify: static frontend only
   - Firestore: primary data source (news + archive)
   - Backblaze B2: image hosting
   - Local dev fallback: ./data JSON via serve.py */
window.RN_CONFIG = {
  SITE_NAME: "Reality News",
  TAGLINE: "History in the Making.",

  /* Firebase — project: Reality News (public-safe web config) */
  FIREBASE: {
    ENABLED: true,
    apiKey: "AIzaSyCx-EM0C8Nkdb7hHfj1O4X77CC6v1BkfzQ",
    authDomain: "reality-news.firebaseapp.com",
    projectId: "reality-news",
    storageBucket: "reality-news.firebasestorage.app",
    messagingSenderId: "144597150442",
    appId: "1:144597150442:web:5c62e1abacf765b0d84593"
  },

  /* Local/dev JSON fallback (served by serve.py; local preview only) */
  DATA_BASE: "",           // "" = local ./data | production relies on Firestore

  /* Jan 2027 owner order: signup/sign-in removed permanently —
     AUTH_URL / AUTH_CLIENT_ID / AUTH_CALLBACK / AUTH_SCOPES / SUPABASE deleted. */

  /* Cloudflare Turnstile — KEPT (sign-in se alag): yeh archive keyword-research
     queue ka bot gate hai (Managed mode). Widget: reality-news-signin —
     domains: reality-news.netlify.app + localhost */
  CLOUDFLARE: {
    TURNSTILE_SITE_KEY: "0x4AAAAAAGizafoa0TGqXBay",
    TURNSTILE_ENABLED: true,
  },

  CATEGORIES: [
    { id: "world",       name: "World" },
    { id: "pakistan",    name: "Pakistan" },
    { id: "politics",    name: "Politics" },
    { id: "technology",  name: "Technology" },
    { id: "ai",          name: "Artificial Intelligence" },
    { id: "business",    name: "Business" },
    { id: "economy",     name: "Economy" },
    { id: "science",     name: "Science" },
    { id: "space",       name: "Space" },
    { id: "health",      name: "Health" },
    { id: "environment", name: "Environment" },
    { id: "sports",      name: "Sports" },
    { id: "education",   name: "Education" },
    { id: "entertainment", name: "Entertainment" },
    { id: "gaming",      name: "Gaming" },
    { id: "security",    name: "Security" }
  ],

  ARCHIVE_TOPICS: [
    { slug: "artificial-intelligence", name: "Artificial Intelligence" },
    { slug: "world-wars", name: "World Wars" },
    { slug: "space-exploration", name: "Space Exploration" },
    { slug: "internet-history", name: "Internet History" },
    { slug: "pakistan-history", name: "Pakistan History" },
    { slug: "climate-change", name: "Climate Change" },
    { slug: "scientific-discoveries", name: "Scientific Discoveries" },
    { slug: "technology-evolution", name: "Technology Evolution" }
  ],

  ADSTERRA: {
    ENABLED: true,
    /* POPUNDER PERMANENTLY DISABLED per owner decision (Jan 2027) — never add it back.
       SOCIAL BAR stays ACTIVE (owner clarification). All other formats active too. */
    SOCIAL_BAR: '<script data-cfasync="false" src="https://bicea.org/14/1cf50f70e1478759752e7695ef83b50e"><\/script>',
    NATIVE_BANNER: '<script async fetchpriority="high" data-cfasync="false" src="https://bicea.org/21/f42d6807620e81b7c86ba0b0ae8fb68d"><\/script><div id="container-f42d6807620e81b7c86ba0b0ae8fb68d"></div>',
    BANNER_160x300: '<script>atOptions = { \'key\': \'b82e795ee44a3e35ca7bed4b1d966a52\', \'format\': \'iframe\', \'height\': 300, \'width\': 160, \'params\': {} };</script><script data-cfasync="false" src="https://bicea.org/22/b82e795ee44a3e35ca7bed4b1d966a52"><\/script>',
    BANNER_160x600: '<script>atOptions = { \'key\': \'c19ab054e8f8b62d4fb0107c6ad31a81\', \'format\': \'iframe\', \'height\': 600, \'width\': 160, \'params\': {} };</script><script data-cfasync="false" src="https://bicea.org/22/c19ab054e8f8b62d4fb0107c6ad31a81"><\/script>',
    BANNER_728x90: '<script>atOptions = { \'key\': \'eeee6242912a5c7dd29126479f86805e\', \'format\': \'iframe\', \'height\': 90, \'width\': 728, \'params\': {} };</script><script data-cfasync="false" src="https://bicea.org/22/eeee6242912a5c7dd29126479f86805e"><\/script>'
  }
};
