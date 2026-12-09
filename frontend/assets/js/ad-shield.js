/* Reality News — ad-shield.js
   Adsterra Resilient Delivery & Anti-AdBlock (adapted from RealityJDE shield)

   1. mountAdSlots() injects the Adsterra scripts; this shield VERIFIES they
      actually rendered (blocked slots stay empty), re-injects failures once,
      runs a cosmetic-filter bait probe, and shows a DISMISSIBLE notice when
      blocking is detected (blueprint 24.4: polite, dismissible, content stays
      accessible — never a full-screen blocker).

   2. Container ids stay neutral (no "ad" tokens) to dodge cosmetic filters.
*/
(function () {
  'use strict';

  var RENDER_CHECK_MS = 3200;
  var blocked = false;
  var noticed = false;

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
    s.onerror = function () { if (onError) onError(); markBlocked(); };
    (document.body || document.head).appendChild(s);
    return s;
  }

  function emptySlot(slot) {
    if (!slot) return true;
    if (slot.offsetHeight === 0 || slot.offsetWidth === 0) return true;
    return !slot.querySelector('iframe, img, ins, iframe[src], div[id^="container-"]');
  }

  /* re-inject one banner slot (atOptions + loader) */
  function reinjectBanner(slot, type) {
    var conf = SLOTS[type];
    if (!conf || slot.dataset.shieldInjected) return;
    slot.dataset.shieldInjected = '1';
    try {
      window.atOptions = { 'key': conf.key, 'format': 'iframe', 'height': conf.h, 'width': conf.w, 'params': {} };
      var s = document.createElement('script');
      s.src = 'https://bicea.org/22/' + conf.key;
      s.onload = function () {
        setTimeout(function () {
          if (slot.offsetHeight === 0 || !slot.querySelector('iframe')) markBlocked();
        }, RENDER_CHECK_MS);
      };
      s.onerror = function () { markBlocked(); };
      slot.appendChild(s);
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
      setTimeout(function () {
        if (slot.offsetHeight === 0) markBlocked();
      }, RENDER_CHECK_MS);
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

  /* cosmetic-filter bait probe */
  function installBaitProbe() {
    var bait = document.createElement('div');
    bait.className = 'adsbox ad-banner textads banner-ads banner_ads';
    bait.style.cssText = 'position:fixed;left:-9999px;top:-9999px;width:120px;height:40px;font-size:1px;opacity:0;pointer-events:none;';
    bait.innerHTML = '&nbsp;';
    bait.setAttribute('aria-hidden', 'true');
    document.body.appendChild(bait);
    setTimeout(function () {
      try {
        var cs = window.getComputedStyle(bait);
        if (cs.display === 'none' || cs.visibility === 'hidden' || bait.offsetHeight === 0) markBlocked();
      } catch (e) { /* ignore */ }
      if (bait.parentNode) bait.parentNode.removeChild(bait);
    }, 1500);
  }

  function markBlocked() {
    if (blocked) return;
    blocked = true;
    setTimeout(triggerNotice, 1200);
  }

  /* DISMISSIBLE polite notice (blueprint 24.4 — no forced blocking) */
  function triggerNotice() {
    if (noticed) return;
    if (sessionStorage.getItem('rn_ab_notice')) return; // once per session
    noticed = true;
    sessionStorage.setItem('rn_ab_notice', '1');
    var bar = document.createElement('div');
    bar.id = 'rnAdblockNotice';
    bar.setAttribute('role', 'status');
    bar.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:16px;z-index:99999;' +
      'background:var(--card,#fff);color:var(--text,#1e293b);border:1px solid var(--border,#e2e8f0);' +
      'border-radius:12px;padding:12px 16px;max-width:520px;width:calc(100% - 24px);' +
      'box-shadow:0 10px 30px -10px rgba(15,23,42,0.35);font-size:13.5px;line-height:1.55;';
    bar.innerHTML =
      '<b>Ad blocker detected</b> — Reality News is free and ads keep it that way. ' +
      'Please disable your blocker on this site and reload. ' +
      '<a href="javascript:void(0)" id="rnAbDismiss" style="font-weight:700;margin-left:6px">Dismiss</a>';
    document.body.appendChild(bar);
    var d = document.getElementById('rnAbDismiss');
    if (d) d.addEventListener('click', function () { bar.remove(); });
    setTimeout(function () { if (bar.parentNode) bar.remove(); }, 20000);
  }

  function boot() {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', function () { installBaitProbe(); });
    } else {
      installBaitProbe();
    }
    // verify after mountAdSlots has run (main.js mounts on DOMContentLoaded)
    setTimeout(checkSlots, RENDER_CHECK_MS);
    setTimeout(checkSlots, RENDER_CHECK_MS + 2500);
  }
  boot();
})();
