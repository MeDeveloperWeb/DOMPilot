// DOMPilot element collector: turns a page into a numbered list of interactive elements.
// ONE source for both readers, so they see pages the same way:
//   - dompilot/extractor.py (Playwright) loads this file and calls __dompilotCollect()
//   - the browser extension injects it (server.py copies it to extension/collect.js)
// Returns [{role, label, selector, href, path}]; element i gets the attribute data-dompilot="<start + i>".
// Runs in every frame (RESEARCH E31: video players are often another site's iframe); `start` numbers
// a frame's elements after the frames read before it, so one handle = one element in the whole tab.

// Video players (JW Player, Video.js, Plyr ...) hide their control bar while playing until the mouse
// moves. Script-made mouseover/mouseenter + two mousemoves at changing positions wake them (pointer,
// keyboard and focus events do not - E31); the bar appears 0-50 ms later. Called before every read
// (which then waits 120 ms) and before every action.
globalThis.__dompilotWake = () => {
  let n = 0;
  for (const v of document.querySelectorAll('video')) {
    const r = v.getBoundingClientRect();
    if (r.width < 200 || r.height < 100) continue;
    const x = r.x + r.width / 2, y = r.y + r.height / 2;
    const target = document.elementFromPoint(x, y) || v;
    const o = { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y, view: window };
    for (const type of ['mouseover', 'mouseenter', 'mousemove', 'mousemove']) {
      o.clientX += 3;                                   // players ignore a "move" to the same spot
      target.dispatchEvent(new MouseEvent(type, o));
    }
    n++;
  }
  return n;
};

globalThis.__dompilotCollect = async (start = 0) => {      // async: waits for a woken player
  // a frame too small to see (ads, trackers, hidden iframes) has nothing to click
  if (window !== window.top && (innerWidth < 150 || innerHeight < 100)) return [];
  if (globalThis.__dompilotWake()) await new Promise((r) => setTimeout(r, 120));
  const SELECTOR = 'a[href], button, input, select, textarea, [role="button"], [role="link"], [role="textbox"], [role="combobox"], [role="checkbox"], [onclick], [contenteditable="true"], [tabindex]:not([tabindex="-1"])';

  function visible(el) {
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  }

  function role(el) {
    const tag = el.tagName.toLowerCase();
    if (tag === 'a') return 'link';
    if (tag === 'button') return 'button';
    if (tag === 'select') return 'select';
    if (tag === 'textarea') return 'input';   // same job as an input for the model (type text)
    if (tag === 'input') {
      const t = (el.getAttribute('type') || 'text').toLowerCase();
      if (['submit', 'button', 'reset', 'image'].includes(t)) return 'button';
      if (t === 'checkbox') return 'checkbox';
      if (t === 'radio') return 'radio';
      if (t === 'hidden') return null;
      return 'input';
    }
    const r = el.getAttribute('role');
    if (r === 'textbox' || r === 'combobox') return 'input';
    if (r === 'link') return 'link';
    return 'button';
  }

  // value="..." that means nothing to a reader (checkbox states). Same list in data_prep.py.
  const JUNK_VALUES = new Set(['true', 'false', 'on', 'off', 'yes', 'no', '0', '1', '-1']);

  function label(el) {
    const clean = s => (s || '').replace(/\s+/g, ' ').trim();
    const value = clean(el.getAttribute('value'));
    const candidates = [
      clean(el.innerText),
      clean(el.getAttribute('placeholder')),
      clean(el.getAttribute('aria-label')),
      clean(el.getAttribute('title')),
      JUNK_VALUES.has(value.toLowerCase()) ? '' : value,
      clean(el.getAttribute('name')),
      clean(el.getAttribute('alt')),
    ];
    // label[for=id] for inputs
    if (el.id) {
      const lab = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (lab) candidates.unshift(clean(lab.innerText));
    }
    // <label>Customer name: <input></label>  (label wrapped around the input)
    const wrap = el.parentElement && el.parentElement.closest('label');
    if (wrap && !clean(el.innerText)) candidates.unshift(clean(wrap.innerText));
    // images inside links/buttons
    const img = el.querySelector('img[alt]');
    if (img) candidates.push(clean(img.getAttribute('alt')));
    return candidates.find(c => c.length > 0) || '';
  }

  // Where the element sits in the page: tag + first class for its last 6 ancestors, no
  // positions. Items of one list (search results, product cards) share it, so the plan
  // language's `open next` can walk "items like this one" (dompilot/plan_lang.py).
  function path(el) {
    const parts = [];
    for (let n = el; n && n !== document.body && parts.length < 6; n = n.parentElement) {
      const cls = (typeof n.className === 'string' ? n.className : '').trim().split(/\s+/)[0];
      parts.unshift(n.tagName.toLowerCase() + (cls ? '.' + cls : ''));
    }
    return parts.join('>');
  }

  // clear stamps from an earlier extract on this page, so one stamp = one element
  document.querySelectorAll('[data-dompilot]').forEach(e => e.removeAttribute('data-dompilot'));
  const out = [];
  const seen = new Set();
  for (const el of document.querySelectorAll(SELECTOR)) {
    if (seen.has(el) || !visible(el)) continue;
    const r = role(el);
    if (!r) continue;
    const l = label(el);
    if (!l) continue;              // unlabeled elements are useless to the model
    seen.add(el);
    const id = String(start + out.length);
    el.setAttribute('data-dompilot', id);                    // stable handle for later
    out.push({ role: r, label: l.slice(0, 80), selector: `[data-dompilot="${id}"]`,
               href: typeof el.href === 'string' ? el.href : '',      // SVG links have an object here
               path: path(el) });
  }
  return out;
};
