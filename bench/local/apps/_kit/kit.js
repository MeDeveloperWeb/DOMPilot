/* kit.js - the tiny "framework runtime" shared by the bench apps (stands in for React/Vue glue).
 * No network, no CDN. Everything here is deterministic so the bench tasks never drift:
 *   - a fixed clock (Kit.TODAY = Tue 1 Dec 2026)
 *   - state in sessionStorage (survives reloads in one tab; a new tab/context starts clean)
 *   - client-side routing with history.pushState (links and data-href divs are intercepted)
 *   - toasts, modals, custom dropdowns built from divs (like component libraries render them)
 */
(function () {
  'use strict';

  const TODAY = new Date(2026, 11, 1);            // fixed "today" for every app

  const store = {
    get(key, fallback = null) {
      try {
        const raw = sessionStorage.getItem(key);
        return raw == null ? fallback : JSON.parse(raw);
      } catch (e) { return fallback; }
    },
    set(key, value) { sessionStorage.setItem(key, JSON.stringify(value)); return value; },
    // first visit in this tab: write the seed so state (and the bench checks) always have a value
    init(key, seed) {
      const have = store.get(key);
      if (have != null) return have;
      return store.set(key, typeof seed === 'function' ? seed() : seed);
    },
  };

  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const inr = (n) => '₹' + Number(n).toLocaleString('en-IN');

  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
    'September', 'October', 'November', 'December'];
  const DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const iso = (d) => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' +
    String(d.getDate()).padStart(2, '0');
  const fromIso = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
  const longDate = (d) => d.getDate() + ' ' + MONTHS[d.getMonth()] + ' ' + d.getFullYear();
  const shortDate = (d) => d.getDate() + ' ' + MONTHS[d.getMonth()].slice(0, 3) + ' ' + d.getFullYear();

  const slugify = (s) => String(s).toLowerCase().replace(/&/g, 'and').replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');

  // ---------- toasts ----------
  function toast(message, opts = {}) {
    const { ms = 5000, action, onAction, kind = 'info' } = opts;
    let host = document.getElementById('toast-host');
    if (!host) {
      host = document.createElement('div');
      host.id = 'toast-host';
      host.className = 'toast-host';
      host.setAttribute('aria-live', 'polite');
      document.body.appendChild(host);
    }
    const t = document.createElement('div');
    t.className = 'toast toast-' + kind;
    t.setAttribute('role', 'status');
    t.innerHTML = '<span class="toast-msg">' + esc(message) + '</span>';
    if (action) {
      const b = document.createElement('button');
      b.className = 'toast-action';
      b.type = 'button';
      b.textContent = action;
      b.addEventListener('click', () => { t.remove(); if (onAction) onAction(); });
      t.appendChild(b);
    }
    const x = document.createElement('button');
    x.className = 'toast-close';
    x.type = 'button';
    x.setAttribute('aria-label', 'Dismiss notification');
    x.innerHTML = '&times;';
    x.addEventListener('click', () => t.remove());
    t.appendChild(x);
    host.appendChild(t);
    setTimeout(() => t.remove(), ms);
    window.__toastLog = (window.__toastLog || []).concat([message]);
    return t;
  }

  // ---------- router ----------
  // routes: [['/p/:slug', (params, query) => ...], ...]; paths are relative to `base` ('/shop').
  function router(base, routes, notFound) {
    const compiled = routes.map(([pattern, fn]) => {
      const keys = [];
      const re = new RegExp('^' + pattern.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '/?$');
      return { re, keys, fn };
    });
    const listeners = [];
    function resolve() {
      let path = location.pathname.slice(base.length) || '/';
      if (!path.startsWith('/')) path = '/' + path;
      const query = new URLSearchParams(location.search);
      for (const r of compiled) {
        const m = path.match(r.re);
        if (m) {
          const params = {};
          r.keys.forEach((k, i) => { params[k] = decodeURIComponent(m[i + 1]); });
          r.fn(params, query);
          listeners.forEach((f) => f(path));
          return;
        }
      }
      if (notFound) notFound(path);
    }
    function go(url, opts = {}) {
      if (opts.replace) history.replaceState({}, '', url); else history.pushState({}, '', url);
      if (!opts.keepScroll) window.scrollTo(0, 0);
      resolve();
    }
    document.addEventListener('click', (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey) return;
      const a = e.target.closest('a[href]');
      if (a && !a.target && a.origin === location.origin && a.pathname.startsWith(base) && !a.hasAttribute('download')) {
        e.preventDefault();
        go(a.pathname + a.search + a.hash);
        return;
      }
      // <div onClick={() => navigate(...)}>: a clickable div with no link (inner buttons win)
      const d = e.target.closest('[data-href]');
      if (d) {
        const inner = e.target.closest('button, input, select, textarea, label, a, [data-action]');
        if (inner && inner !== d && d.contains(inner)) return;
        e.preventDefault();
        go(d.getAttribute('data-href'));
      }
    });
    window.addEventListener('popstate', resolve);
    return { go, resolve, onChange: (f) => listeners.push(f) };
  }

  // ---------- modals ----------
  let modalSeq = 0;
  function modal(opts) {
    const { title, body = '', footer = '', role = 'dialog', className = '', onClose } = opts;
    const id = 'modal-title-' + (++modalSeq);
    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop';
    backdrop.innerHTML =
      '<div class="modal ' + className + '" role="' + role + '" aria-modal="true" aria-labelledby="' + id + '">' +
        '<div class="modal-head"><h2 id="' + id + '" class="modal-title">' + esc(title) + '</h2>' +
        '<button type="button" class="icon-btn modal-x" aria-label="Close">&times;</button></div>' +
        '<div class="modal-body">' + body + '</div>' +
        (footer ? '<div class="modal-foot">' + footer + '</div>' : '') +
      '</div>';
    document.body.appendChild(backdrop);
    document.body.classList.add('has-modal');
    const el = backdrop.querySelector('.modal');
    let closed = false;
    function close(reason) {
      if (closed) return;
      closed = true;
      backdrop.remove();
      document.removeEventListener('keydown', onKey);
      if (!document.querySelector('.modal-backdrop')) document.body.classList.remove('has-modal');
      if (onClose) onClose(reason);
    }
    function onKey(e) { if (e.key === 'Escape') close('escape'); }
    document.addEventListener('keydown', onKey);
    backdrop.addEventListener('mousedown', (e) => { if (e.target === backdrop) close('backdrop'); });
    el.querySelector('.modal-x').addEventListener('click', () => close('x'));
    const first = el.querySelector('input:not([type=hidden]):not([disabled]), textarea, select');
    if (first) setTimeout(() => first.focus(), 0);
    return { el, close };
  }

  // ---------- custom dropdown (div trigger + listbox of options) ----------
  // Renders like headless component libraries do: a button-ish div trigger, and a popup of
  // role="option" items that are NOT focusable (tabindex -1) and handle clicks via delegation.
  // host: element; items: [{value, label}]; value: current; onChange(value)
  function dropdown(host, cfg) {
    const { items, value, onChange, label, name = 'dd', optionTag = 'div', optionRole = 'option' } = cfg;
    let current = value;
    const cur = () => items.find((i) => i.value === current) || items[0];
    host.classList.add('dd');
    host.innerHTML =
      '<div class="dd-trigger" role="combobox" tabindex="0" aria-haspopup="listbox" aria-expanded="false" ' +
      'aria-label="' + esc(label) + '" data-dd="' + esc(name) + '"><span class="dd-label">' + esc(label) +
      ':</span> <span class="dd-value">' + esc(cur().label) + '</span><span class="dd-caret" aria-hidden="true">&#9662;</span></div>' +
      '<div class="dd-menu" role="listbox" hidden>' +
      items.map((i) => '<' + optionTag + ' class="dd-option" role="' + optionRole + '" tabindex="-1" data-value="' + esc(i.value) +
        '" aria-selected="' + (i.value === current) + '">' + esc(i.label) + '</' + optionTag + '>').join('') +
      '</div>';
    const trigger = host.querySelector('.dd-trigger');
    const menu = host.querySelector('.dd-menu');
    function open(on) {
      menu.hidden = !on;
      trigger.setAttribute('aria-expanded', String(on));
    }
    trigger.addEventListener('click', () => open(menu.hidden));
    trigger.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(menu.hidden); } });
    menu.addEventListener('click', (e) => {
      const o = e.target.closest('.dd-option');
      if (!o) return;
      current = o.getAttribute('data-value');
      host.querySelector('.dd-value').textContent = cur().label;
      menu.querySelectorAll('.dd-option').forEach((x) => x.setAttribute('aria-selected', String(x === o)));
      open(false);
      if (onChange) onChange(current);
    });
    document.addEventListener('mousedown', (e) => { if (!host.contains(e.target)) open(false); });
    return { get value() { return current; } };
  }

  function debounce(fn, ms) {
    let t = null;
    return function (...args) { clearTimeout(t); t = setTimeout(() => fn.apply(this, args), ms); };
  }

  window.Kit = { TODAY, store, esc, inr, MONTHS, DAYS, iso, fromIso, longDate, shortDate, slugify,
    toast, router, modal, dropdown, debounce };
})();
