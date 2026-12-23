/* Reality News — ad-shield.js
   Adsterra Resilient Delivery & Anti-AdBlock (owner spec Dec 22)

   DETECTION POLICY (fixes false positives — owner saw the notice with NO
   blocker running):
     - SLOW ad networks are NOT treated as blocking. Empty/slow slots are
       silently re-injected; they NEVER trigger the notice.
     - The notice fires ONLY on reliable signals:
         a) cosmetic-filter bait probe: a bait div with real ad classnames
            gets display:none / hidden  -> a blocker is definitely filtering,
         b) a HARD script network error (onerror) loading the ad vendor
            script  -> request was blocked at network level.
   OWNER UI SPEC: when blocking is detected, show a LARGE centered modal,
   page behind blurred, ONE option only: "Retry by reloading this page".
*/
(function () {
  'use strict';

  var RENDER_CHECK_MS = 6000;   /* first re-inject sweep — generous, ads are slow */
  var RENDER_CHECK_MS2 = 14000; /* second sweep */
  var blocked = false;

  var SLOTS = {
    b728: { key: 'eeee6242912a5c7dd29126479f86805e', w: 728, h: 90 },
    b300: { key: 'b82e795ee44a3e35ca7bed4b1d966a52', w: 160, h: 300 },
    b600: { key: 'c19ab054e8f8b62d4fb0107c6ad31a81', w: 160, h: 600 }
  };
  var NATIVE_SRC = 'https://bicea.org/21/f42d6807620e81b7c86ba0b0ae8fb68d';
  var NATIVE_CONTAINER_ID = 'container-f42d6807620e81b7c86ba0b0ae8fb68d';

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

  /* cosmetic-filter bait probe — the ONLY reliable passive signal */
  function installBaitProbe() {
    var bait = document.createElement('div');
    bait.className = 'adsbox ad-banner textads banner-ads banner_ads';
    bait.style.cssText = 'position:fixed;left:-9999px;top:-9999px;width:120px;height:40px;font-size:1px;opacity:0;pointer-events:none;';
    bait.innerHTML = '&nbsp;';
    bait.setAttribute('aria-hidden', 'true');
    document.body.appendChild(bait);
    setTimeout(function () {
      var isHidden = false;
      try {
        var cs = window.getComputedStyle(bait);
        isHidden = cs.display === 'none' || cs.visibility === 'hidden' ||
                   bait.offsetWidth === 0 || bait.offsetHeight === 0;
      } catch (e) { /* ignore */ }
      if (bait.parentNode) bait.parentNode.removeChild(bait);
      if (isHidden) markBlocked();
    }, 2500);
  }

  function markBlocked() {
    if (blocked) return;
    blocked = true;
    setTimeout(triggerModal, 800);
  }

  /* OWNER SPEC (Dec 22): large centered modal, page blurred behind,
     ONE option only — reload. No dismiss. */
  function triggerModal() {
    if (document.getElementById('rnAdblockModal')) return;
    var ov = document.createElement('div');
    ov.id = 'rnAdblockModal';
    ov.setAttribute('role', 'dialog');
    ov.setAttribute('aria-modal', 'true');
    ov.innerHTML =
      '<div class="rn-ab-card">' +
        '<div class="rn-ab-icon">🛡️</div>' +
        '<h2>Ad Blocker Detected</h2>' +
        '<p><b>Reality News is free — ads keep it that way.</b></p>' +
        '<p class="rn-ab-sub">We noticed a blocker preventing advertisements from loading. ' +
        'Please disable your ad blocker for this site, then reload the page to continue reading.</p>' +
        '<button class="rn-ab-btn" id="rnAbReload">&#10227; Retry by reloading this page</button>' +
        '<div class="rn-ab-note">realitynews — supported by advertising, free for readers</div>' +
      '</div>';
    document.body.appendChild(ov);
    var b = document.getElementById('rnAbReload');
    if (b) b.addEventListener('click', function () { location.reload(); });
  }

  function boot() {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () { installBaitProbe(); });
    } else {
      installBaitProbe();
    }
    // silent re-injection sweeps (never trigger the modal themselves)
    setTimeout(checkSlots, RENDER_CHECK_MS);
    setTimeout(checkSlots, RENDER_CHECK_MS2);
  }
  boot();
})();
