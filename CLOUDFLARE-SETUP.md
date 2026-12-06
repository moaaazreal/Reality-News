# Reality News — Cloudflare Setup (Security Layer, Blueprint Section 3.7)

Ye file site folder ke andar publish surface par nahi aati (sirf `frontend/` deploy hota hai).

---

## 1. Turnstile — "Verify you are human" box (sign-in page)

**DONE ✓ (wrangler API se automatically ban gaya — 06 Dec 2026)**
- Widget: `reality-news-signin` (Managed mode)
- Site Key: `0x4AAAAAAGizafoa0TGqXBay` → config.js mein live
- Secret Key: `backend/.env` (TURNSTILE_SECRET_KEY) — server validation bridge ke liye
- Domains: reality-news.netlify.app + localhost

### Step 1 — Widget banao (2 minute)
1. https://dash.cloudflare.com → login (mrmoaazqamar@gmail.com)
2. Left menu → **Turnstile** → **Add widget**
3. Widget name: `reality-news-signin`
4. Widget mode: **Managed (Recommended)** ← wahi box jo screenshot mein tha
5. Hostnames: add `reality-news.netlify.app` (aur localhost testing ke liye `localhost`)
6. **Create** → milta hai:
   - **Site Key** (public — frontend mein jata hai)
   - **Secret Key** (private — sirf server-side; filhal save kar lo, server validation bridge ke waqt chalega)

### Step 2 — Site key paste karo
`frontend/assets/js/config.js` mein:
```js
CLOUDFLARE: {
  TURNSTILE_SITE_KEY: "0x4AAAAAAGizafoa0TGqXBay",  // LIVE ✓
  TURNSTILE_ENABLED: true,                          // LIVE ✓
},
```

### Step 3 — Status
✅ COMPLETE — local server (localhost:8000) par ab sign-in page par Cloudflare box ("Verify you are human") automatic dikhega.
- Box complete hone par hi Sign In button enable hota hai
- Failed attempt par widget reset ho kar dobara challenge karta hai
- Secret key ka server-side validation (siteverify API) abhi optional hai — secure bridge phase mein Netlify function ke sath add hoga

**Local testing note**: widget localhost hostname ke sath bana to `http://localhost:8000` par bhi chalega. Site key khali/disabled rahe to box nazar nahi aata (fallback: sign-in normally chalta hai).

---

## 2. Cloudflare Proxy — full website protection

Blueprint ke mutabiq Cloudflare DNS + proxy + WAF + DDoS protection dega. Iske liye **ek domain chahiye** (Netlify free subdomain pehle se Netlify ke paas hai; Cloudflare proxy custom domain ke sath hi hota hai):

### Agar tumhare paas domain hai (jaise realitynews.pk / reality-news.com):
1. Domain ko **Cloudflare** mein add karo (Free plan kafi hai) — nameservers change karne ka instruction milega (registrar ke dashboard se)
2. Cloudflare DNS mein record banao:
   - `CNAME reality-news → reality-news.netlify.app` (Proxy ON — orange cloud)
3. Netlify dashboard → reality-news project → **Domain management** → Add custom domain → same domain → Netlify SSL activate
4. Cloudflare SSL/TLS mode → **Full (strict)**
5. Recommended settings: Always Use HTTPS ON, Bot Fight Mode ON, Browser Integrity Check ON

### Abhi (domain ke bina):
- Site `reality-news.netlify.app` par chalega — Netlify khud HTTPS/CDN deta hai
- Cloudflare ki **Turnstile** security pehle se active hogi (upar wala section)
- Baqi Cloudflare layers domain aate hi on ho jayengi

---

## 3. Wrangler (installed ✓)

Wrangler 4.168.0 installed + login ho chuka hai (mrmoaazqamar@gmail.com). Iska use:
- Future Cloudflare **Workers** (agar kabhi site API route chahiye ho, jaise server-side Turnstile verification)
- Pages/other Cloudflare products

Turnstile widget dashboard se hi banta hai — wrangler ki uske liye zaroorat nahi.

---

## Verification checklist (deploy ke baad)
- [ ] Sign-in page par Cloudflare box dikhta hai
- [ ] Box solve ke bina Sign In click → error "Please complete the human verification box"
- [ ] Box solve ke baad Sign In normal chalta hai
- [ ] (Custom domain) https:// + Cloudflare headers (`cf-ray`) response mein nazar aate hain
