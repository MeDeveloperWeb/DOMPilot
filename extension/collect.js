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
  const SELECTOR = 'a[href], button, input, select, textarea, [role="button"], [role="link"], [role="textbox"], [role="combobox"], [role="checkbox"], [onclick], [contenteditable="true"], [tabindex]:not([tabindex="-1"]), ' +
    // E37 (bench F1): widget items of component libraries - dropdown options, menu items, tabs, switches - are
    // often tabindex=-1 divs that only these roles reveal
    '[role="option"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], [role="tab"], ' +
    '[role="radio"], [role="switch"], [role="treeitem"]';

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
    if (r === 'checkbox' || r === 'switch' || r === 'menuitemcheckbox') return 'checkbox';
    if (r === 'radio' || r === 'menuitemradio') return 'radio';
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
    const lab = el.id && el.getRootNode().querySelector(`label[for="${CSS.escape(el.id)}"]`);   // its own shadow root
    if (lab) candidates.unshift(clean(lab.innerText));
    // <label>Customer name: <input></label>  (label wrapped around the input)
    const wrap = el.parentElement && el.parentElement.closest('label');
    if (wrap && !clean(el.innerText)) candidates.unshift(clean(wrap.innerText));
    // images inside links/buttons
    const img = el.querySelector('img[alt]');
    if (img) candidates.push(clean(img.getAttribute('alt')));
    const found = candidates.find(c => c.length > 0) || '';
    // a field's own text is its content (a select's options "1 2", typed digits), not a badge: as before E36
    if (el.matches('input, select, textarea')) return found;
    // RESEARCH E36: visible text that is empty or only digits/symbols ("1", "99+", a close or menu glyph) names
    // nothing: a cart link read "1" (its badge; live saucedemo now has aria-label "Cart, 1 items") and an
    // unnamed icon link was dropped. Real words in the text: the label is unchanged.
    const text = clean(el.innerText);
    if (text && !/^[^\p{L}]{1,3}$/u.test(text)) return found;
    if (!text) return found || codeName(el);
    const svgTitle = el.querySelector('svg title');
    const named = [lab && lab.innerText, el.getAttribute('placeholder'), el.getAttribute('aria-label'),
                   el.getAttribute('title'), el.getAttribute('alt'), img && img.getAttribute('alt'),
                   svgTitle && svgTitle.textContent].map(clean).find(c => c);
    const count = /\d/.test(text) ? text.replace(/^\((.+)\)$/, '$1') : '';
    if (named) return count && !named.includes(count) ? `${named} (${count})` : named;
    // a pager's "2" is the link's own text, not a badge in a child: it names itself
    if (count && [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) return found;
    const code = codeName(el);
    return code ? `${code} (${count || text})` : found;   // keep the symbol: "qty plus (+)" vs "qty minus (-)"
  }

  // The words a developer gave an unnamed icon control (E36): data-test, id, name, its icon (data-testid,
  // data-icon, classes), its own classes, then the link's last path part. "shopping_cart_link" -> "shopping
  // cart", "fa fa-trash" -> "trash", MUI's <svg data-testid="DeleteIcon"> -> "delete". The icon comes before the
  // element's classes: those say how it looks ("btn btn-danger"), the icon says what it does.
  // Utility and style classes (Tailwind, Bootstrap btn-*, Font Awesome fa-solid), framework classes (Mui*, ant-*,
  // chakra-), hashes (css-1x2y3z, styled-components "sc-dlfnbm hDzZsr") and words like btn/icon/link name nothing.
  const GENERIC = new Set(['link', 'links', 'btn', 'button', 'buttons', 'icon', 'icons', 'ico', 'svg', 'img',
    'image', 'wrapper', 'wrap', 'container', 'inner', 'outer', 'item', 'element', 'component', 'root', 'base',
    'react', 'css', 'jsx', 'lucide', 'material', 'symbols', 'outlined', 'filled', 'rounded', 'glyphicon', 'fas',
    'far', 'fab', 'mdi', 'ion', 'ios', 'primary', 'secondary', 'default', 'small', 'large', 'active', 'selected',
    'disabled', 'badge', 'count', 'nav', 'mui', 'ant', 'anticon', 'chakra', 'inline', 'solid', 'regular', 'brands',
    'duotone', 'outline']);
  // not info/warning/success/danger/light/dark: those also name icons ("fa-circle-info", MUI "WarningIcon"), so
  // Bootstrap's btn-danger etc. go by their class pattern below instead
  const UTILITY = new RegExp('^(p[xytblrse]?|m[xytblrse]?|w|h|size|min|max|text|bg|border|rounded|flex|grid|items|'
    + 'justify|content|self|place|gap|space|shadow|font|leading|tracking|transition|duration|ease|delay|animate|inline|'
    + 'block|hidden|absolute|relative|fixed|sticky|static|top|left|right|bottom|inset|z|overflow|cursor|select|opacity|'
    + 'ring|outline|sr|d|col|row|align|float|order|visible|invisible|pointer|transform|scale|rotate|translate|fill|'
    + 'stroke|object|aspect|shrink|grow|basis|truncate|whitespace|underline|uppercase|group|peer|dark)(-|$)'
    + '|^btn-(primary|secondary|success|danger|warning|info|light|dark|link|outline-\\w+|sm|lg|block)$'
    + '|^fa-(solid|regular|brands|light|thin|duotone|sharp|xs|sm|lg|\\dx|fw|spin|pulse|border|inverse|beat|bounce|'
    + 'fade|shake|flip\\S*|rotate\\S*)$');
  const FRAMEWORK = /^(Mui[A-Z]|ant-|chakra-|css-|sc-|jss\d|makeStyles-)/;
  // styled-components' second class: 5-8 letters, capitals at most one letter apart ("hDzZsr", "kHOjZu")
  const hashed = (c) => /^[A-Za-z]{5,8}$/.test(c) && /[A-Z][a-z]?[A-Z]|^[a-z][A-Z]/.test(c);

  function codeWords(s) {
    const out = [];
    for (let w of (s || '').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().split(/[^a-z0-9]+/)) {
      w = w.replace(/\d+$/, '');                                  // "cart3" -> "cart"; "1x2y3z" stays out
      if (w.length > 2 && !/\d/.test(w) && !/^[^aeiouy]{5,}$/.test(w)          // no vowels: a hash ("dlfnbm")
          && !GENERIC.has(w) && !out.includes(w)) out.push(w);
    }
    return out.slice(0, 4).join(' ');
  }

  function codeName(el) {
    const r = el.getBoundingClientRect();
    if (r.width > 100 || r.height > 100) return '';       // an icon is small; a big empty box is a card/overlay
    const classes = (n) => (n ? [...n.classList] : [])
      .filter(c => !/[:[]/.test(c) && !UTILITY.test(c) && !FRAMEWORK.test(c) && !hashed(c));
    const raw = el.getAttribute('href') || '';
    const path = raw && !/^(#|javascript:)/i.test(raw) && typeof el.pathname === 'string'
      ? (el.pathname.split('/').filter(Boolean).pop() || '').replace(/\.\w+$/, '') : '';
    const icon = el.querySelector('svg[class], svg[data-icon], svg[data-testid], i[class], span[class*="icon"]');
    const glyph = icon && (icon.matches('[data-icon], [data-testid]') ? icon : icon.querySelector('[data-icon]'));
    const sources = [...['data-test', 'data-testid', 'data-test-id', 'data-cy', 'data-qa'].map(a => el.getAttribute(a)),
                     el.id, el.getAttribute('name'), glyph && glyph.getAttribute('data-testid'),
                     glyph && glyph.getAttribute('data-icon'), ...classes(icon), ...classes(el), path];
    for (const s of sources) {
      const w = codeWords(s);
      if (w) return w;
    }
    return '';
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
  // E38: open shadow roots (web components: design systems, Salesforce, settings widgets) are read too - Playwright's
  // selectors pierce them, and the extension searches them (panel.js deepQuery)
  function roots() {
    const out = [document];
    for (let i = 0; i < out.length && out.length < 200; i++) {
      for (const e of out[i].querySelectorAll('*')) if (e.shadowRoot) out.push(e.shadowRoot);
    }
    return out;
  }
  const ROOTS = roots();
  const deepAll = (sel) => ROOTS.flatMap((r) => Array.from(r.querySelectorAll(sel)));
  deepAll('[data-dompilot]').forEach(e => e.removeAttribute('data-dompilot'));
  deepAll('[data-dompilot-hover]').forEach(e => e.removeAttribute('data-dompilot-hover'));
  const hidden = [];
  globalThis.__dompilotHidden = hidden;      // read by plan_run.PlaywrightEnv.reveal (E38)
  const out = [];
  const seen = new Set();
  const DIALOG = '[role="dialog"], [role="alertdialog"], dialog[open], [aria-modal="true"]';
  for (const el of deepAll(SELECTOR)) {
    // E37 (bench F4): a radio / checkbox hidden by CSS (sr-only "radio cards", styled switches) is clicked through
    // its visible label - the label gets the stamp
    let target = el;
    if (!visible(el) && el.tagName === 'INPUT' && /^(radio|checkbox)$/i.test(el.type || '')) {
      const lab = el.closest('label') || (el.id ? el.getRootNode().querySelector(`label[for="${CSS.escape(el.id)}"]`) : null);
      if (lab && visible(lab)) target = lab;
    }
    if (!visible(target)) {
      // E38: an actionable hidden by a display:none ancestor may be a hover menu ("Remove photo" shows on
      // .avatar-wrap:hover): remember it with its nearest visible ancestor, the thing to hover over
      if (hidden.length < 60 && role(el) && (getComputedStyle(el).display !== 'none' || el.parentElement)) {
        let a = el.parentElement;
        while (a && a !== document.body && !visible(a)) a = a.parentElement || (a.getRootNode() && a.getRootNode().host) || null;
        const hl = label(el);
        if (a && a !== document.body && hl) {
          const hid = String(hidden.length);
          a.setAttribute('data-dompilot-hover', hid);
          hidden.push({ label: hl.slice(0, 80), role: role(el), anchor: `[data-dompilot-hover="${hid}"]` });
        }
      }
      continue;
    }
    if (seen.has(target)) continue;
    const r = role(el);
    if (!r) continue;
    const l = label(el);
    if (!l) continue;              // unlabeled elements are useless to the model
    seen.add(el);
    seen.add(target);
    const id = String(start + out.length);
    target.setAttribute('data-dompilot', id);                // stable handle for later
    out.push({ role: r, label: l.slice(0, 80), selector: `[data-dompilot="${id}"]`,
               href: typeof el.href === 'string' ? el.href : '',      // SVG links have an object here
               path: path(target),
               dialog: !!target.closest(DIALOG) });              // E37 (bench F6): inside an open dialog
  }
  return out;
};
