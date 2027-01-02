/* Reality News — ad-shield.js
   Adsterra Resilient Delivery & Anti-AdBlock (owner spec, updated Jan 1 2027)

   FALSE-POSITIVE POLICY (owner: the modal must NEVER appear without a real
   blocker). The modal fires ONLY when blocking is CONFIRMED by two
   independent signals — never on a single hint, never on slow ads:
     1) BAIT PROBE (cosmetic filter): two separate bait elements with real
        ad classnames, checked TWICE, 5s apart. Both must be hidden in BOTH
        rounds -> a blocker is actively filtering.
     2) NETWORK PROBE: an actual request to the ad vendor domain. Fails with
        onerror ONLY when the request is blocked at network level.
   MODAL RULE: shown only when (bait hidden in both rounds) OR (bait hidden
   AND vendor network request blocked). Slow/empty ad slots are silently
   re-injected — they NEVER trigger anything.

   OWNER UI SPEC (Jan 2027): one FULL-VIEWPORT popup that covers the whole
   page — everything behind it is blurred, the card is centered and large,
   and the ONLY option is "Reload Page". No dismiss, no close, background
   scroll is locked until the page is reloaded.
*/
(function () {
  'use strict';

  var RENDER_CHECK_MS = 6000;   /* first re-inject sweep — generous, ads are slow */
  var RENDER_CHECK_MS2 = 14000; /* second sweep */
  var confirmed = false;

  var SLOTS = {
    b728: { key: 'eeee6242912a5c7dd29126479f86805e', w: 728, h: 90 },
    b300: { key: 'b82e795ee44a3e35ca7bed4b1d966a52', w: 160, h: 300 },
    b600: { key: 'c19ab054e8f8b62d4fb0107c6ad31a81', w: 160, h: 600 }
  };
  var NATIVE_SRC = 'https://bicea.org/21/f42d6807620e81b7c86ba0b0ae8fb68d';
  var NATIVE_CONTAINER_ID = 'container-f42d6807620e81b7c86ba0b0ae8fb68d';
  var VENDOR_ORIGIN = 'https://bicea.org';

  function injectScript(src, isAsync, onLoad, onError) {
    var s = document.createElement('script');
    s.src = src;
    if (isAsync) s.async = true;
    s.setAttribute('data-cfasync', 'false');
    s.onload = function () { if (onLoad) onLoad(); };
    s.onerror = function () { if (onError) onError(); };
    (document.body || document.head).appendChild(s);
    return s;
  }

  function emptySlot(slot) {
    if (!slot) return true;
    if (slot.offsetHeight === 0 || slot.offsetWidth === 0) return true;
    return !slot.querySelector('iframe, img, ins, iframe[src], div[id^="container-"]');
  }

  /* re-inject one banner slot (atOptions + loader) — SILENT: never triggers
     the adblock modal on its own; slow networks are not blockers */
  function reinjectBanner(slot, type) {
    var conf = SLOTS[type];
    if (!conf || slot.dataset.shieldInjected) return;
    slot.dataset.shieldInjected = '1';
    try {
      window.atOptions = { 'key': conf.key, 'format': 'iframe', 'height': conf.h, 'width': conf.w, 'params': {} };
      injectScript('https://bicea.org/22/' + conf.key, false, null, null);
    } catch (e) { /* never break the page */ }
  }

  /* re-inject the native banner (script + container div) */
  function reinjectNative(slot) {
    if (slot.dataset.shieldInjected) return;
    slot.dataset.shieldInjected = '1';
    try {
      var tpl = document.createElement('div');
      tpl.innerHTML = '<script async fetchpriority="high" data-cfasync="false" src="' + NATIVE_SRC + '"><\/script>' +
        '<div id="' + NATIVE_CONTAINER_ID + '"></div>';
      Array.prototype.forEach.call(tpl.querySelectorAll('script'), function (old) {
        var s = document.createElement('script');
        Array.prototype.forEach.call(old.attributes, function (a) { s.setAttribute(a.name, a.value); });
        if (old.src) s.src = old.src;
        slot.appendChild(s);
      });
      Array.prototype.forEach.call(tpl.querySelectorAll('div'), function (dv) { slot.appendChild(dv); });
    } catch (e) { /* ignore */ }
  }

  function checkSlots() {
    var slots = document.querySelectorAll('[data-rn-ad]');
    if (!slots.length) return;
    Array.prototype.forEach.call(slots, function (slot) {
      if (slot.dataset.shieldInjected) return;
      var type = slot.getAttribute('data-rn-ad');
      if (emptySlot(slot)) {
        if (type === 'native') reinjectNative(slot);
        else if (SLOTS[type]) reinjectBanner(slot, type);
      } else {
        slot.dataset.shieldInjected = '1'; // rendered fine — shield done for it
      }
    });
  }

  /* ---------- DETECTION (two independent confirmations) ---------- */

  function baitHidden(el) {
    try {
      var cs = window.getComputedStyle(el);
      return cs.display === 'none' || cs.visibility === 'hidden' ||
             el.offsetWidth === 0 || el.offsetHeight === 0;
    } catch (e) { return false; }
  }

  function makeBait() {
    var bait = document.createElement('div');
    bait.className = 'adsbox ad-banner textads banner-ads banner_ads';
    bait.style.cssText = 'position:fixed;left:-9999px;top:-9999px;width:120px;height:40px;font-size:1px;opacity:0.01;pointer-events:none;';
    bait.innerHTML = '&nbsp;';
    bait.setAttribute('aria-hidden', 'true');
    document.body.appendChild(bait);
    return bait;
  }

  var round1BaitHidden = false;

  function baitRound(isFirst) {
    var bait = makeBait();
    setTimeout(function () {
      var hidden = baitHidden(bait);
      if (bait.parentNode) bait.parentNode.removeChild(bait);
      if (isFirst) {
        round1BaitHidden = hidden;
        /* round 2 — confirm 5s later; a real filter hides both */
        setTimeout(function () { baitRound(false); }, 5000);
      } else if (hidden && round1BaitHidden) {
        /* cosmetic filtering CONFIRMED by two independent baits, two rounds */
        confirmBlocked();
      }
    }, 3000);
  }

  /* NETWORK probe: fetch a tiny resource from the ad vendor itself.
     Fetch errors = request blocked before it left the browser = real blocker. */
  function networkProbe() {
    try {
      var s = document.createElement('script');
      s.src = VENDOR_ORIGIN + '/px.gif?rn=' + Date.now();
      s.async = true;
      s.onload = function () { if (s.parentNode) s.parentNode.removeChild(s); };
      s.onerror = function () {
        if (s.parentNode) s.parentNode.removeChild(s);
        if (round1BaitHidden) confirmBlocked(); /* cosmetic + network agree */
      };
      (document.body || document.head).appendChild(s);
    } catch (e) { /* never break the page */ }
  }

  function confirmBlocked() {
    if (confirmed) return;
    confirmed = true;
    setTimeout(triggerModal, 600);
  }

  /* OWNER SPEC (Jan 2027): full-viewport popup — covers the entire page,
     site behind is blurred, ONE option only: Reload Page. No dismiss. */
  function triggerModal() {
    if (document.getElementById('rnAdblockModal')) return;
    /* lock page scroll while the modal is up */
    try { document.documentElement.style.overflow = 'hidden'; document.body.style.overflow = 'hidden'; } catch (e) {}
    var ov = document.createElement('div');
    ov.id = 'rnAdblockModal';
    ov.setAttribute('role', 'dialog');
    ov.setAttribute('aria-modal', 'true');
    ov.innerHTML =
      '<div class="rn-ab-card">' +
        '<div class="rn-ab-icon">🛡️</div>' +
        '<h2>Ad Blocker Detected</h2>' +
        '<p><b>Reality News is free — ads keep it that way.</b></p>' +
        '<p class="rn-ab-sub">We detected an ad blocker preventing advertisements from loading. ' +
        'Please disable your ad blocker for this site, then reload the page to continue reading.</p>' +
        '<button class="rn-ab-btn" id="rnAbReload">&#10227; Reload Page</button>' +
        '<div class="rn-ab-note">realitynews — supported by advertising, free for readers</div>' +
      '</div>';
    document.body.appendChild(ov);
    var b = document.getElementById('rnAbReload');
    if (b) b.addEventListener('click', function () { location.reload(); });
  }

  function boot() {
    var start = function () {
      /* two-round bait probe + network probe — modal only on confirmation */
      baitRound(true);
      networkProbe();
      // silent re-injection sweeps (never trigger the modal themselves)
      setTimeout(checkSlots, RENDER_CHECK_MS);
      setTimeout(checkSlots, RENDER_CHECK_MS2);
    };
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', start);
    } else {
      start();
    }
  }
  boot();
})();
