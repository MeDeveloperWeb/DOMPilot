// DOMPilot element collector: turns a page into a numbered list of interactive elements.
// ONE source for both readers, so they see pages the same way:
//   - dompilot/extractor.py (Playwright) loads this file and calls __dompilotCollect()
//   - the browser extension injects it (server.py copies it to extension/collect.js)
// Returns [{role, label, selector, href, path, dialog, modal, chrome, state, options}]; element i gets the attribute
// data-dompilot="<start + i>". E41: `chrome` = inside page chrome (nav, banner, footer), `state` = what the control
// shows now ("checked" / "unchecked" / "mixed", "selected", "disabled", "expanded" / "collapsed", comma-separated),
// `options` = a <select>'s option texts (at most 300, each <= 80 characters). These three are left out of an item
// when they have their default (false / "" / []); extractor.py and panel.js fill the defaults.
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

// hover = a label: instead of reading the page, find that hidden hover-menu item and stamp the container to hover
// over (plan_run.PlaywrightEnv.reveal; extractor._JS_HOVER). Returns {anchor, label} or null.
// hover = {copies: label} (E45): stamp every hidden copy of it instead (plan_run._JS_HIDDEN_MARK). Returns {exact, part}.
globalThis.__dompilotCollect = async (start = 0, hover = null) => {      // async: waits for a woken player
  // a frame too small to see (ads, trackers, hidden iframes) has nothing to click
  if (window !== window.top && (innerWidth < 150 || innerHeight < 100)) return hover === null ? [] : null;
  if (hover === null && globalThis.__dompilotWake()) await new Promise((r) => setTimeout(r, 120));
  const SELECTOR = 'a[href], button, input, select, textarea, [role="button"], [role="link"], [role="textbox"], [role="combobox"], [role="checkbox"], [onclick], [contenteditable="true"], [tabindex]:not([tabindex="-1"]), ' +
    // E37 (bench F1): widget items of component libraries - dropdown options, menu items, tabs, switches - are
    // often tabindex=-1 divs that only these roles reveal
    '[role="option"], [role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"], [role="tab"], ' +
    '[role="radio"], [role="switch"], [role="treeitem"], ' +
    // E41 (public suite): rich-text editors (TinyMCE, CKEditor, ProseMirror, Lexical) are editing hosts of any
    // contenteditable spelling; sliders and search boxes are fields; sortable column headers (tablesorter,
    // DataTables "sorting", bootstrap-table "sortable", ag-grid, aria-sort) are clicked to sort
    '[contenteditable=""], [contenteditable="plaintext-only"], [role="slider"], [role="spinbutton"], [role="searchbox"], ' +
    'th[aria-sort], th[class*="sort" i], th:has([class*="sort" i]), table[class*="sort" i] thead th, ' +
    'table[class*="sort" i] tr:first-child > th, [role="columnheader"][aria-sort], [role="columnheader"][class*="sort" i]';

  function visible(el) {
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  }

  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const norm = s => clean(s).toLowerCase();

  // E41 (ti-tinymce-iframe): the element that holds a rich-text editor's content (TinyMCE's <body contenteditable>
  // in its iframe, a ProseMirror div) is a field; the paragraphs and links inside it are not.
  function editingHost(el) {
    if (!el.isContentEditable) return false;
    const p = el.parentElement;
    return !p || !p.isContentEditable || p === document.documentElement;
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
    // (an ARIA slider / spinbutton div stays a button: fill() cannot set it, a click can; <input type=range> is an input)
    if (r === 'textbox' || r === 'combobox' || r === 'searchbox') return 'input';
    if (r === 'link') return 'link';
    if (r === 'checkbox' || r === 'switch' || r === 'menuitemcheckbox') return 'checkbox';
    if (r === 'radio' || r === 'menuitemradio') return 'radio';
    if (editingHost(el)) return 'input';      // E41: was 'button', so `type ... into` the editor was refused
    return 'button';
  }

  // value="..." that means nothing to a reader (checkbox states). Same list in data_prep.py.
  const JUNK_VALUES = new Set(['true', 'false', 'on', 'off', 'yes', 'no', '0', '1', '-1']);

  function label(el) {
    if (isField(el) || isBox(el)) return fieldName(el);          // E41: a field's value / text is its content
    const trigger = triggerName(el);
    if (trigger) return trigger;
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
    // E41 (yt-playback-speed): a number that is all the element shows names it, also inside a child span
    // (YouTube's speed chips <button><span>1.5</span></button> read "ytp (1.5)"; pagers <a><span>3</span></a>).
    // A count is a badge only next to an icon, or in a part that says it is one ("shopping_cart_badge").
    if (count && !badgeLike(el)) return found;
    const code = codeName(el);
    return code ? `${code} (${count || text})` : found;   // keep the symbol: "qty plus (+)" vs "qty minus (-)"
  }

  const BADGE_PART = 'svg, img, i, [class*="icon" i], [class*="badge" i], [class*="counter" i], [class*="count-" i], ' +
    '[class*="-count" i], [class*="_count" i], [class*="count_" i], [class*="notif" i]';
  function badgeLike(el) {
    if (el.querySelector(BADGE_PART) || el.matches('[class*="icon" i]')) return true;
    const s = getComputedStyle(el), before = getComputedStyle(el, '::before').content;
    return s.backgroundImage !== 'none' || !!(before && !/^(none|normal|""|'')$/.test(before));   // a CSS icon
  }

  // ---- E41 (public suite): naming fields --------------------------------------------------------------------
  // A field's value (text, number, date ...) or a textarea's / editor's text is what was typed: it changes, so it
  // names the field only when nothing else does (et-iframe-counter: the amount field was input "5", demoqa's date of
  // birth "28 Nov 2026"). Before that: ARIA, a working <label for>, then what the page shows next to the field - a
  // <label> whose `for` is broken (pta-exceptions "Row 2"), aria-describedby (react-select "Select State"), the text
  // after a checkbox (the-internet "checkbox 1", F13), the text before a field or before the widget around it
  // (react-select "Type multiple color names", a form's column label "Subjects"), a slider's range.
  const BUTTON_TYPES = ['submit', 'button', 'reset', 'image'];
  const inputType = (el) => (el.tagName === 'INPUT' ? (el.getAttribute('type') || 'text').toLowerCase() : '');
  const isBox = (el) => ['checkbox', 'radio'].includes(inputType(el));
  function isField(el) {
    const tag = el.tagName;
    if (tag === 'INPUT') return !BUTTON_TYPES.includes(inputType(el)) && !isBox(el);
    if (tag === 'SELECT' || tag === 'TEXTAREA') return true;
    const r = el.getAttribute('role');
    return r === 'textbox' || r === 'searchbox' || r === 'slider' || r === 'spinbutton' || editingHost(el);
  }
  const FIELDS = 'input:not([type="hidden" i]):not([type="submit" i]):not([type="button" i]):not([type="reset" i])' +
    ':not([type="image" i]), select, textarea, [contenteditable], [role="textbox"], [role="combobox"], ' +
    '[role="searchbox"], [role="slider"], [role="spinbutton"], [role="checkbox"], [role="radio"], [role="switch"]';
  const SKIP_TAGS = /^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT)$/;
  const INLINE = /^(SPAN|B|STRONG|I|EM|SMALL|U|FONT|CODE|MARK|ABBR|SUB|SUP|LABEL|BDI|Q|S)$/;
  const shownEl = (n) => !n.checkVisibility || n.checkVisibility();
  const byId = (n, id) => { const r = n.getRootNode(); return r.getElementById ? r.getElementById(id) : null; };
  const controlIn = (n) => n.matches(SELECTOR) || !!n.querySelector(SELECTOR);
  // a <label for> that names another element on the page: its text is not this field's
  const labelOfOther = (n, el) => n.tagName === 'LABEL' && !!n.htmlFor && !!byId(n, n.htmlFor) && byId(n, n.htmlFor) !== el;

  // the text of the elements an aria-labelledby / aria-describedby points to; shownOnly: not a hidden one (a
  // description is often an error message that shows only after a wrong entry - no name for the field)
  function refText(el, attr, shownOnly = false) {
    const ids = (el.getAttribute(attr) || '').split(/\s+/).filter(Boolean);
    return clean(ids.map((id) => {
      const r = byId(el, id);
      if (!r || (shownOnly && !shownEl(r))) return '';
      return r === el ? (isField(el) ? '' : r.innerText) : r.innerText;
    }).join(' '));
  }

  // the visible text of `box` without the parts that match `skip` (a <label> around a <select>: not its options)
  function textWithout(box, skip) {
    let out = '';
    for (const n of box.childNodes) {
      if (n.nodeType === 3) out += ' ' + n.textContent;
      else if (n.nodeType === 1 && !SKIP_TAGS.test(n.tagName) && !n.matches(skip) && shownEl(n)) {
        out += ' ' + (n.querySelector(skip) ? textWithout(n, skip) : n.innerText);
      }
    }
    return clean(out);
  }

  // the only <label> beside the field, whatever its `for` says (pta-exceptions: <label for="row_input">Row 2</label>
  // and no element with that id) - when the field is the only one there
  function parentLabel(el) {
    const p = el.parentElement;
    if (!p) return '';
    const labs = [...p.children].filter((c) => c.tagName === 'LABEL');
    if (labs.length !== 1 || labs[0].contains(el) || labelOfOther(labs[0], el) || controlIn(labs[0])) return '';
    if ([...p.querySelectorAll(FIELDS)].some((f) => f !== el)) return '';
    return clean(labs[0].innerText);
  }

  // the text right before the field, or before the widget around it: up to 5 levels up, never past another
  // control or another field's <label>, at most 60 characters (a longer text is an instruction, not a name)
  function textBefore(el) {
    let n = el;
    for (let level = 0; n && level <= 5; level++) {
      for (let s = n.previousSibling; s; s = s.previousSibling) {
        let t = '';
        if (s.nodeType === 3) t = clean(s.textContent);
        else if (s.nodeType === 1) {
          if (SKIP_TAGS.test(s.tagName) || !shownEl(s)) continue;
          if (controlIn(s) || labelOfOther(s, el)) return '';
          t = clean(s.innerText);
        }
        if (t) return t.length <= 60 ? t : '';
      }
      n = n.parentElement || (n.parentNode && n.parentNode.host) || null;
      if (!n || n === document.body || n === document.documentElement) return '';
    }
    return '';
  }

  // F13: the text right after a checkbox / radio ("<input type=checkbox> checkbox 1<br>"); in a table cell, the cell
  // after it - up to 3 levels up out of wrappers that hold only this field
  function textAfter(el) {
    let n = el;
    for (let level = 0; n && level <= 3; level++) {
      let out = '';
      for (let s = n.nextSibling; s; s = s.nextSibling) {
        if (s.nodeType === 3) { out += ' ' + s.textContent; continue; }
        if (s.nodeType !== 1 || SKIP_TAGS.test(s.tagName) || !shownEl(s)) continue;
        if (s.tagName === 'BR' || controlIn(s) || labelOfOther(s, el)) break;
        const t = clean(s.innerText);
        if (!t) continue;
        if (clean(out) && !INLINE.test(s.tagName)) break;
        out += ' ' + t;
        if (!INLINE.test(s.tagName)) break;
      }
      const t = clean(out);
      if (t) return t.length <= 80 ? t : '';
      const p = n.parentElement;
      if (!p || p === document.body || [...p.querySelectorAll(FIELDS)].some((f) => f !== el)) return '';
      n = p;
    }
    return '';
  }

  // a field type that says what the field is when nothing names it (ti-slider: "slider (0-5)")
  function typeName(el) {
    const t = inputType(el) || el.getAttribute('role') || '';
    const num = (v, d) => (Number.isFinite(parseFloat(v)) ? String(parseFloat(v)) : d);
    if (t === 'range') return `slider (${num(el.getAttribute('min'), '0')}-${num(el.getAttribute('max'), '100')})`;
    if (t === 'slider') return `slider (${num(el.getAttribute('aria-valuemin'), '0')}-${num(el.getAttribute('aria-valuemax'), '100')})`;
    return { color: 'color picker', date: 'date', 'datetime-local': 'date and time', month: 'month', week: 'week',
             time: 'time', file: 'file upload' }[t] || '';
  }

  // an unlabeled <select> named by the developer's words (react-datepicker's "react-datepicker__year-select" ->
  // "datepicker year select"; its option text "1900 1901 ..." cut at 80 never held "2025"). Words that only say
  // "a form control" (Bootstrap's form-select, custom-select, "dropdown") leave the option text as before.
  const SELECT_GENERIC = new Set(['form', 'control', 'select', 'selection', 'selector', 'custom', 'input', 'field',
    'dropdown', 'drop', 'down', 'choice', 'choices', 'chosen', 'option', 'options', 'list', 'menu', 'sel', 'box', 'combo']);
  function selectCode(el) {
    const sources = [...['data-test', 'data-testid', 'data-test-id', 'data-cy', 'data-qa'].map(a => el.getAttribute(a)),
                     el.id, el.getAttribute('name'), ...codeClasses(el)];
    for (const s of sources) {
      const w = codeWords(s);
      if (w && w.split(' ').some((x) => !SELECT_GENERIC.has(x))) return w;
    }
    return '';
  }

  function fieldName(el) {
    const tag = el.tagName, box = isBox(el), host = editingHost(el);
    const attr = (a) => clean(el.getAttribute(a));
    const lab = el.id && el.getRootNode().querySelector(`label[for="${CSS.escape(el.id)}"]`);   // its own shadow root
    const wrap = el.parentElement && el.parentElement.closest('label');   // <label>Name: <input></label>
    const names = [
      !wrap ? '' : tag === 'SELECT' || tag === 'TEXTAREA' || host ? textWithout(wrap, 'select, textarea, [contenteditable]')
        : clean(wrap.innerText),
      lab ? clean(lab.innerText) : '',
      tag === 'SELECT' ? '' : attr('placeholder'),
      attr('aria-label'),
      attr('title'),
      refText(el, 'aria-labelledby'),
      attr('aria-placeholder'),
      host ? attr('data-placeholder') : '',
      box || tag === 'SELECT' ? '' : attr('name'),         // a checkbox's name is its group's ("level" x 3)
    ];
    const found = names.find((c) => c) || '';
    if (found) return found;
    const value = attr('value'), junk = JUNK_VALUES.has(value.toLowerCase());
    const later = [
      () => { const d = refText(el, 'aria-describedby', true); return d.length <= 60 ? d : ''; },
      () => (tag === 'SELECT' ? selectCode(el) : ''),
      () => parentLabel(el),
      () => (box ? textAfter(el) : ''),
      // re-review: an unlabeled <select> keeps its option text before the text in front of it ("Standard Express",
      // not the heading "Shipping method"): plan_lang's field_fits takes "a <select> whose label lists the option"
      // (`select "Express" from "Delivery"`), and P2's options rule reads an option-text label as "no label of its own"
      () => (tag === 'SELECT' ? clean(el.innerText) : ''),
      () => textBefore(el),
      () => {                                               // TinyMCE's iframe title ("Rich Text Area")
        try { return host && el === document.body && window.frameElement ? clean(window.frameElement.title) : ''; }
        catch (e) { return ''; }                            // a cross-origin frame
      },
      () => (box && !junk ? value : ''),
      () => (box ? attr('name') : ''),
      () => typeName(el),
      () => (tag === 'INPUT' && !junk ? value : ''),          // content: better than no field at all
      () => (tag === 'INPUT' ? '' : clean(el.innerText)),     // a select's options, a textarea's / editor's text
    ];
    for (const f of later) {
      const t = f();
      if (t) return t;
    }
    return '';
  }

  // E41 (pta-table-filter): a custom dropdown's trigger (role listbox / combobox, aria-haspopup="listbox", or the
  // toggle inside one) is named by its ARIA name or fieldset legend plus its current choice: "Minimum enrollments:
  // Any" - it read "Any", like the Language radio "Any". Its options' text is not part of it.
  const POPUP = '[role="option"], [role="listbox"]';
  function triggerName(el) {
    const r = el.getAttribute('role');
    let box = null;
    if (!(r === 'listbox' || r === 'combobox' || el.getAttribute('aria-haspopup') === 'listbox')) {
      if (r === 'option' || !(el.hasAttribute('aria-expanded') || el.hasAttribute('aria-haspopup'))) return '';
      box = el.parentElement && el.parentElement.closest('[role="listbox"], [role="combobox"]');
      if (!box || el.closest('[role="option"]')) return '';
    }
    let name = refText(el, 'aria-labelledby') || clean(el.getAttribute('aria-label'));
    if (!name && box) name = refText(box, 'aria-labelledby') || clean(box.getAttribute('aria-label'));
    if (!name) {
      const fs = el.closest('fieldset'), lg = fs && [...fs.children].find((c) => c.tagName === 'LEGEND');
      name = lg ? clean(lg.innerText) : '';
    }
    if (!name) return '';
    const cur = el.querySelector(POPUP) ? textWithout(el, POPUP) : clean(el.innerText);
    if (!/[\p{L}\p{N}]/u.test(cur)) return name;
    if (norm(cur).includes(norm(name))) return cur;        // "Sort by: Featured" already says both
    if (norm(name).includes(norm(cur))) return name;
    return `${name}: ${cur}`;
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

  // an element's own class names that say something (not style, framework or hashed classes)
  const codeClasses = (n) => (n ? [...n.classList] : [])
    .filter(c => !/[:[]/.test(c) && !UTILITY.test(c) && !FRAMEWORK.test(c) && !hashed(c));

  function codeName(el) {
    const r = el.getBoundingClientRect();
    if (r.width > 100 || r.height > 100) return '';       // an icon is small; a big empty box is a card/overlay
    const classes = codeClasses;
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

  // E38: open shadow roots (web components: design systems, Salesforce, settings widgets) are read too - Playwright's
  // selectors pierce them, and the extension searches them (panel.js deepQuery).
  // E39 (review #7, #23, #27): ONE walk in rendered order - a host's shadow tree where the host sits, its light
  // children where its <slot>s show them - so a card's slotted title and its shadow-DOM "Add to cart" stay
  // neighbours (`near`, `open next`; all shadow elements used to come after the whole page). No cap on the number of
  // shadow roots: the walk visits each node once whatever the depth (a cap of 200 dropped deep component trees).
  const ROOTS = [document];                              // the document and every open shadow root
  function composedOrder() {
    const order = [], done = new Set();
    const stack = document.documentElement ? [document.documentElement] : [];
    const push = (kids) => { for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]); };   // 1st child on top
    while (stack.length) {
      const el = stack.pop();
      if (done.has(el)) continue;                        // a light child is reached through its slot first
      done.add(el);
      order.push(el);
      push(el.children);          // under a host: light children no slot shows (not rendered) come after its shadow tree
      if (el.shadowRoot) {
        ROOTS.push(el.shadowRoot);
        push(el.shadowRoot.children);
      } else if (el.tagName === 'SLOT' && el.assignedElements) {
        push(el.assignedElements());                     // shown in the slot's place; its fallback content after
      }
    }
    return order;
  }
  const ORDER = composedOrder();
  // the parent on screen: a slotted element's slot, else its parent, else (top of a shadow tree) the host
  const up = (n) => n.assignedSlot || n.parentElement || (n.parentNode && n.parentNode.host) || null;

  // E37 (bench F4): a radio / checkbox hidden by CSS (sr-only "radio cards", styled switches) is clicked through
  // its visible label - the label gets the stamp. Returns [the element to stamp, is it visible].
  function targetOf(el) {
    const shown = visible(el);
    if (!shown && el.tagName === 'INPUT' && /^(radio|checkbox)$/i.test(el.type || '')) {
      const lab = el.closest('label') || (el.id ? el.getRootNode().querySelector(`label[for="${CSS.escape(el.id)}"]`) : null);
      if (lab && visible(lab)) return [lab, true];
    }
    return [el, shown];
  }

  // E38: an actionable hidden until the mouse is over its container ("Remove photo" shows on .avatar-wrap:hover).
  // E39 (review #24, #29, #30): looked up only when a line needs it, by label first, then its nearest shown
  // ancestor gets the stamp. A list made at every read gave all items of one menu the same container (only the
  // last item could be found), filled its 60 places with nav flyouts before the real item, and cost every read time
  // on pages with a hidden portal.
  const lower = (s) => (s || '').toLowerCase().replace(/\s+/g, ' ').trim();
  // the hidden elements named t: [exact, partial] lists of [element, its label]. By label(): the name a read gives
  // the element once it shows (an icon-only <a data-testid="edit-user"> is "edit user")
  function hiddenNamed(t) {
    const exact = [], part = [];
    for (const el of ORDER) {
      if (!el.matches(SELECTOR) || !role(el) || targetOf(el)[1]) continue;
      const l = lower(label(el));
      if (l === t) exact.push([el, l]);
      else if (t.length > 2 && l.includes(t)) part.push([el, l]);
    }
    return [exact, part];
  }
  // E45 (integration finding 1): ALL hidden copies of a label, for plan_run's _JS_HOVER_COPIES (`click X near Y` on
  // hover-only copies), stamped data-dompilot-hx = "e" (exact name) / "p" (partial). That script named the copies by
  // rules of its own (aria-label, then text ...) and missed icon-only and role=switch copies; the label-only hover
  // then showed the first row's copy, which was clicked as "near" any anchor. Returns how many were stamped.
  function markHidden(text) {
    for (const e of ORDER) if (e.hasAttribute('data-dompilot-hx')) e.removeAttribute('data-dompilot-hx');
    const t = lower(text);
    if (!t) return { exact: 0, part: 0 };
    const [exact, part] = hiddenNamed(t);
    for (const [el] of exact) el.setAttribute('data-dompilot-hx', 'e');
    for (const [el] of part) el.setAttribute('data-dompilot-hx', 'p');
    return { exact: exact.length, part: part.length };
  }
  function findHidden(text) {
    const t = lower(text);
    for (const e of ORDER) if (e.hasAttribute('data-dompilot-hover')) e.removeAttribute('data-dompilot-hover');
    if (!t) return null;
    const [exact, part] = hiddenNamed(t);
    for (const [el, l] of [...exact, ...part]) {
      let a = up(el);
      while (a && a !== document.body && !visible(a)) a = up(a);
      if (a && a !== document.body) {
        a.setAttribute('data-dompilot-hover', '1');
        return { anchor: '[data-dompilot-hover="1"]', label: l.slice(0, 80) };
      }
    }
    return null;
  }
  if (hover !== null) return typeof hover === 'object' ? markHidden(hover.copies) : findHidden(hover);

  // E37 (bench F6): inside an open dialog. `modal` (E39): one that blocks the page behind it - aria-modal, an
  // alertdialog, a <dialog> opened with showModal(). E39 (review #25, #28): only a dialog really shown counts - not
  // faded out (opacity 0 up the chain), on screen, not aria-hidden or inert (a closed cookie banner left in the page
  // is no dialog) - and the walk goes up through shadow roots and slots, where component libraries (Shoelace,
  // Material's md-dialog) keep their dialog panels.
  const DIALOG = '[role="dialog"], [role="alertdialog"], dialog[open], [aria-modal="true"]';
  const inView = (r) => r.width > 1 && r.height > 1 && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight;

  // E41 (bench F11, yt-channel-tab): page chrome - the site's navigation, banner and footer. YouTube's sidebar
  // "Shorts" (ytd-mini-guide-renderer[role=navigation]) is not the channel's Shorts tab. A <header> / <footer> of an
  // article or section is that part's own, not the page's (HTML-AAM); aside / complementary is not chrome (YouTube's
  // player sits in one). Walks up through shadow roots and slots.
  // E45 (integration findings 3, 7): a nav / role=navigation is the SITE's navigation only outside the page's content.
  // One inside main / article / section / dialog (a pager, breadcrumbs, a tab strip, a table of contents), or one that
  // names itself a pager or breadcrumb trail (Bootstrap's <nav aria-label="Page navigation"> on a page without
  // <main>), is part of the content. Every nav was chrome, and the chrome rule (runtime exact_match / page_copy) sent
  // `click "Next"` to a carousel's "Next" button, the one copy left outside the "chrome", with no model call.
  // (Not aside: a site's sidebar navigation sits in one.)
  const CHROME = '[role="banner"], [role="contentinfo"]';
  const NAV = 'nav, [role="navigation"]';
  const SECTION = 'article, aside, main, section, dialog, [role="main"], [role="article"], [role="region"], [role="dialog"]';
  const NAV_CONTENT = 'article, main, section, dialog, [role="main"], [role="article"], [role="region"], [role="dialog"], ' +
    '[role="alertdialog"]';
  const CONTENT_NAV = /pagina|pager|paging|page navigation|breadcrumb|crumbs|\btabs?\b|tablist|table of contents|\btoc\b|on this page|stepper/i;
  const chromeMemo = new Map();
  function sectioned(x, within = SECTION) {
    for (let a = up(x); a; a = up(a)) if (a.matches(within)) return true;
    return false;
  }
  function contentNav(x) {
    if (sectioned(x, NAV_CONTENT)) return true;
    const own = [x.getAttribute('aria-label'), refText(x, 'aria-labelledby'), x.id,
                 typeof x.className === 'string' ? x.className : ''].join(' ').replace(/[-_]+/g, ' ');
    return CONTENT_NAV.test(own) || !!x.querySelector('[class*="pagination" i], [class*="pager" i], [class*="breadcrumb" i]');
  }
  function chromeOf(n) {
    const path = [];
    let v = false;
    for (let x = n; x; x = up(x)) {
      if (chromeMemo.has(x)) { v = chromeMemo.get(x); break; }
      path.push(x);
      if (x.matches(CHROME) || (x.matches('header, footer') && !sectioned(x)) || (x.matches(NAV) && !contentNav(x))) {
        v = true;
        break;
      }
    }
    for (const p of path) chromeMemo.set(p, v);
    return v;
  }

  // E41 (bench F12, yt-filter-upload-date): popups that are no role=dialog - a custom element named *dialog*
  // (YouTube's tp-yt-paper-dialog) and a fixed-position panel above the page at the middle of the screen (an ad or
  // offer modal, a backdrop's wrapper). Not: fixed headers, side bars, chat launchers, cookie bars at an edge, or an
  // opaque full-screen app shell. Read once per frame: the middle of the viewport, a few style lookups.
  const isCustomDialog = (n) => n.tagName.includes('-') && /dialog/i.test(n.tagName);
  const ANY_CUSTOM = ORDER.some((n) => n.tagName.includes('-') && isCustomDialog(n));
  const alphaOf = (c) => {
    const m = /rgba?\(([^)]*)\)/.exec(c || '');
    if (!m) return 0;
    const p = m[1].split(/[\s,/]+/).filter(Boolean);
    return p.length > 3 ? parseFloat(p[3]) : 1;
  };
  function backdropAt(x, y) {                // a see-through full-screen layer: a modal's backdrop
    for (const n of document.elementsFromPoint(x, y)) {
      const s = getComputedStyle(n);
      if (s.position !== 'fixed') continue;
      const r = n.getBoundingClientRect();
      if (r.width < innerWidth * 0.9 || r.height < innerHeight * 0.9) continue;
      const a = alphaOf(s.backgroundColor);
      if ((a > 0 && (a < 1 || parseFloat(s.opacity) < 1)) || (s.backdropFilter && s.backdropFilter !== 'none')) return true;
    }
    return false;
  }
  function centreOverlay() {
    const cx = innerWidth / 2, cy = innerHeight / 2;
    let top = document.elementFromPoint(cx, cy);
    for (let i = 0; top && top.shadowRoot && i < 30; i++) {
      const inner = top.shadowRoot.elementFromPoint(cx, cy);
      if (!inner || inner === top) break;
      top = inner;
    }
    for (let n = top; n && n !== document.body && n !== document.documentElement; n = up(n)) {
      const s = getComputedStyle(n);
      if (s.position !== 'fixed') continue;
      if (chromeOf(n)) return null;
      const r = n.getBoundingClientRect();
      if (r.width >= innerWidth * 0.9 && r.height >= innerHeight * 0.9) return backdropAt(cx, cy) ? n : null;
      const z = parseInt(s.zIndex, 10);
      if (!(z >= 1 && r.width >= 120 && r.height >= 60 && r.width * r.height <= innerWidth * innerHeight * 0.7)) return null;
      // re-review: a panel docked to the viewport's side (a split-view map, a fixed detail pane) reaches the middle
      // too, and as a modal it took the page's clicks (`click "Share"` -> "Share map"). A popup is a box centred
      // across the page, not spanning it top to bottom or side to side - or it has a see-through backdrop (a drawer).
      const E = 2;
      const centred = Math.abs((r.left + r.right) / 2 - cx) <= innerWidth * 0.1;
      const spans = (r.top <= E && r.bottom >= innerHeight - E) || (r.left <= E && r.right >= innerWidth - E);
      return (centred && !spans) || backdropAt(cx, cy) ? n : null;
    }
    return null;
  }
  const OVERLAY = window === window.top && hover === null ? centreOverlay() : null;
  const ANY_DIALOG = ROOTS.some((r) => r.querySelector(DIALOG)) || ANY_CUSTOM || !!OVERLAY;
  const isBoxOf = (n) => n.matches(DIALOG) || n === OVERLAY || isCustomDialog(n);
  const coversMiddle = (r) => r.left <= innerWidth / 2 && r.right >= innerWidth / 2 && r.top <= innerHeight / 2 && r.bottom >= innerHeight / 2;
  const boxShown = new Map();
  function dialogShown(box) {
    if (!boxShown.has(box)) {
      let ok = getComputedStyle(box).visibility !== 'hidden';
      for (let n = box; ok && n; n = up(n)) {
        if (n.getAttribute('aria-hidden') === 'true' || n.hasAttribute('inert') || getComputedStyle(n).opacity === '0') ok = false;
      }
      boxShown.set(box, ok);
    }
    return boxShown.get(box);
  }
  function isModal(box) {
    if (box.getAttribute('aria-modal') === 'true' || box.getAttribute('role') === 'alertdialog') return true;
    if (box === OVERLAY) return true;                     // E41: it covers the middle of the page
    if (isCustomDialog(box) && !box.matches(DIALOG)) return coversMiddle(box.getBoundingClientRect());
    try { return box.tagName === 'DIALOG' && box.matches(':modal'); } catch (e) { return false; }
  }
  const boxOf = new Map();                               // element -> nearest dialog box at or above it (null: none)
  function dialogBox(n) {
    const path = [];
    let box = null;
    for (; n; n = up(n)) {
      if (boxOf.has(n)) { box = boxOf.get(n); break; }
      path.push(n);
      if (isBoxOf(n)) { box = n; break; }
    }
    for (const p of path) boxOf.set(p, box);
    return box;
  }
  function dialogOf(target) {
    const f = { dialog: false, modal: false };
    if (!ANY_DIALOG) return f;
    for (let box = dialogBox(target); box; box = dialogBox(up(box))) {
      // on screen: the dialog box, or the element itself (Headless UI's dialog is a zero-height wrapper of fixed panels)
      if (!dialogShown(box) || !(inView(box.getBoundingClientRect()) || inView(target.getBoundingClientRect()))) break;
      f.dialog = true;
      if (isModal(box)) f.modal = true;                  // a popover dialog inside a modal: still in the modal
    }
    return f;
  }

  // E41 (pta-table-filter, ti-checkboxes): what a control shows now, read from the live element (a hidden input
  // clicked through its label too). Labels stay as they were: the state is a field of its own.
  function stateOf(el) {
    const s = [];
    const a = (n) => el.getAttribute(n);
    const tri = (v) => (v === 'true' ? 'checked' : v === 'mixed' ? 'mixed' : 'unchecked');
    if (isBox(el)) s.push(el.indeterminate ? 'mixed' : el.checked ? 'checked' : 'unchecked');
    else if (a('aria-checked') !== null) s.push(tri(a('aria-checked')));
    else if (a('aria-pressed') !== null) s.push(tri(a('aria-pressed')));
    else if (/^(checkbox|switch|radio|menuitemcheckbox|menuitemradio)$/.test(a('role') || '')) {
      const c = typeof el.className === 'string' ? el.className : '';     // state kept only in a class (rc-tree)
      s.push(/indeterminate|half/i.test(c) ? 'mixed' : /checked/i.test(c) && !/unchecked/i.test(c) ? 'checked' : 'unchecked');
    }
    if (a('aria-selected') === 'true') s.push('selected');
    if (el.matches(':disabled') || a('aria-disabled') === 'true') s.push('disabled');
    if (a('aria-expanded') === 'true') s.push('expanded');
    else if (a('aria-expanded') === 'false') s.push('collapsed');
    return s.join(',');
  }
  const optionsOf = (el) => [...el.options].slice(0, 300).map((o) => clean(o.label || o.text).slice(0, 80));

  // E41 (dq-date-picker): calendar days are role=gridcell with a roving tabindex - only the focused day (tabindex 0)
  // was read, so "Choose Tuesday, May 20th, 2025" did not exist and the 28th was clicked. A gridcell counts when it
  // is not disabled and has an aria-label, or a short text (a day number) in a grid that says it is a calendar - the
  // cells of a data grid (ag-grid: "24", "Yes") are not listed. Other items of a composite widget with a roving
  // tabindex (tabindex=-1) count when they look like its focusable item (same tag and first class); not in grids.
  const COMPOSITE = '[role="listbox"], [role="tree"], [role="menu"], [role="menubar"], [role="toolbar"], ' +
    '[role="tablist"], [role="radiogroup"]';
  const CALENDAR = /day|date|calendar|month|picker/i;
  const sig = (n) => n.tagName + '.' + ((typeof n.className === 'string' ? n.className : '').trim().split(/\s+/)[0] || '');
  const focusables = new Map();                  // composite widget -> signatures of its tabindex=0 items
  const calendarGrid = new Map();
  function extra(el) {
    if (el.getAttribute('role') === 'gridcell') {
      if (el.getAttribute('aria-disabled') === 'true') return false;
      if (clean(el.getAttribute('aria-label'))) return true;
      const t = clean(el.innerText);
      if (!(t.length > 0 && t.length <= 3)) return false;
      if (CALENDAR.test(typeof el.className === 'string' ? el.className : '')) return true;
      const g = el.closest('[role="grid"]');
      if (!g) return false;
      if (!calendarGrid.has(g)) calendarGrid.set(g, CALENDAR.test(`${g.className} ${g.getAttribute('aria-label') || ''}`));
      return calendarGrid.get(g);
    }
    if (el.getAttribute('tabindex') !== '-1') return false;
    const w = el.parentElement && el.parentElement.closest(COMPOSITE);
    if (!w) return false;
    if (!focusables.has(w)) focusables.set(w, new Set([...w.querySelectorAll('[tabindex="0"]')].map(sig)));
    return focusables.get(w).has(sig(el));
  }

  // E41 (ak-dub): JS-only controls - a <span class="tab"> "Dub" or "Server 1" with a click listener has no role,
  // tabindex or onclick; only its pointer cursor shows it can be clicked. Bounded for big pages (YouTube): nothing
  // inside an element already listed (no style lookup for it), the outermost pointer element only (the cursor is
  // inherited), visible, a short text (<= 40 characters), no real control inside, at most POINTER_CAP per read.
  // Re-review: bounded in work too. A control is reached through its words: only an element with text of its own is
  // looked up (a card or wrapper costs nothing), and when its cursor is the pointer, its outermost pointer ancestor is
  // the candidate (<div class="tab"><span>Dub</span></div> -> the div), judged once. At most POINTER_LOOKUPS cursor
  // lookups per read (headless Chromium, 8000 short cards: a read took 66 ms without the pass, 131 ms with it - 28,000
  // lookups for 7000 cards; now 69 ms, 2000 lookups).
  const POINTER_CAP = 50, POINTER_LOOKUPS = 2000;
  const POINTER_SKIP = /^(HTML|HEAD|BODY|SCRIPT|STYLE|NOSCRIPT|TEMPLATE|LINK|META|BR|HR|IMG|PICTURE|SOURCE|VIDEO|AUDIO|CANVAS|IFRAME|OPTION|OPTGROUP|SLOT)$/;
  const cursors = new Map();
  let lookups = 0;
  const cursorOf = (n) => {
    if (!cursors.has(n)) { lookups++; cursors.set(n, getComputedStyle(n).cursor); }
    return cursors.get(n);
  };
  const listedAbove = new Map();                 // element -> an ancestor of it is listed (pre-order: final)
  function insideListed(n) {
    const p = up(n);
    if (!p) return false;
    if (seen.has(p)) return true;
    if (!listedAbove.has(p)) listedAbove.set(p, insideListed(p));
    return listedAbove.get(p);
  }
  function ownText(el) {
    for (let c = el.firstChild; c; c = c.nextSibling) if (c.nodeType === 3 && /\S/.test(c.data)) return true;
    return false;
  }
  const judged = new Set();                      // pointer candidates already looked at
  // the pointer control `el`'s words belong to, or null
  function pointerItem(el) {
    if (lookups >= POINTER_LOOKUPS && !cursors.has(el)) return null;         // the budget is spent: no work at all
    if (el instanceof SVGElement || POINTER_SKIP.test(el.tagName) || !ownText(el) || insideListed(el)) return null;
    if (cursorOf(el) !== 'pointer') return null;
    let c = el;
    for (let p = up(c); p && cursorOf(p) === 'pointer'; p = up(p)) c = p;   // inherited: the outermost is the control
    if (judged.has(c)) return null;
    judged.add(c);
    if (c instanceof SVGElement || POINTER_SKIP.test(c.tagName) || c.matches(SELECTOR) || extra(c)) return null;
    for (let a = c; a; a = up(a)) if (seen.has(a)) return null;            // listed itself or inside a listed one
    if (c.childElementCount > 10) return null;
    const raw = c.textContent;
    if (!raw || raw.length > 400) return null;
    const t0 = raw.trim();
    if (!t0 || t0.length > 120) return null;
    if (c.tagName === 'LABEL' && c.control) return null;      // clicking it ticks its input, listed already
    if (c.querySelector(SELECTOR) || !visible(c)) return null;
    const t = clean(c.innerText);
    return t.length > 0 && t.length <= 40 ? c : null;
  }

  // E41 (dq-checkbox-tree): rc-tree's expand toggle is a bare <span class="rc-tree-switcher"> (pointer cursor, no
  // role, no text) before the title; the row (role=treeitem) does nothing when clicked, its checkbox is the control.
  // The toggle is listed as "Expand <title>" / "Collapse <title>"; a row with its own checkbox is not listed (unless
  // the row itself shows a pointer cursor). Returns true when the row is not to be listed.
  function treeRow(row) {
    const ownPart = (d) => {                    // the row's own parts, not a nested child row or group
      const g = d.closest('[role="group"]');
      return d.closest('[role="treeitem"]') === row && !(g && g !== row && row.contains(g));
    };
    const exp = row.getAttribute('aria-expanded');
    if ((exp === 'true' || exp === 'false') && !seen.has(row)) {
      const skip = '[role="group"], [role="treeitem"]';
      const title = (row.querySelector(skip) ? textWithout(row, skip) : clean(row.innerText)).slice(0, 60)
        || clean(row.getAttribute('aria-label'));
      let tog = null;
      for (const d of row.querySelectorAll('*')) {
        if (!ownPart(d) || d.matches(SELECTOR) || (d.parentElement.closest(SELECTOR) || row) !== row) continue;
        if (clean(d.innerText)) {
          if (d.querySelector(SELECTOR) || [...d.children].some((c) => !clean(c.innerText))) continue;   // a wrapper
          break;                                              // the title: a toggle comes before it
        }
        const p = d.parentElement;
        if (cursorOf(d) === 'pointer' && (p === row || cursorOf(p) !== 'pointer') && visible(d)) { tog = d; break; }
      }
      if (tog && title && !seen.has(tog)) push(tog, tog, 'button', `${exp === 'true' ? 'Collapse' : 'Expand'} ${title}`,
                                               exp === 'true' ? 'expanded' : 'collapsed');
    }
    const box = [...row.querySelectorAll('input[type="checkbox" i], [role="checkbox"]')].some(ownPart);
    if (box && cursorOf(row) !== 'pointer') { seen.add(row); return true; }
    return false;
  }

  // E41: a JS-only control that navigates by script (the bench shop's category tile <div data-href="/shop/c/bags">,
  // found by the pointer pass) leads where its data-href says - the same place as the nav link "Bags", so the two are
  // one choice (E34 exact path). Re-review: only for those - a real control's data-href / data-url is often an
  // endpoint many buttons share (3 x "Remove" data-url="/cart/change"), and one href made the copies "one choice"
  // (E30: never guess one; `next` walked them as one item). data-url / data-link name endpoints: never read.
  function dataHref(el) {
    const raw = (el.getAttribute('data-href') || '').trim();
    if (!raw || /^(#|javascript:)/i.test(raw)) return '';
    const x = document.createElement('a');
    x.href = raw;                                             // resolved like a link's href
    return x.href;
  }

  // clear stamps from an earlier extract on this page, so one stamp = one element
  for (const e of ORDER) if (e.hasAttribute('data-dompilot')) e.removeAttribute('data-dompilot');
  const out = [];
  const seen = new Set();
  function push(el, target, r, l, state = null, pointer = false) {
    seen.add(el);
    seen.add(target);
    const id = String(start + out.length);
    target.setAttribute('data-dompilot', id);                // stable handle for later
    const d = dialogOf(target);
    const href = typeof el.href === 'string' ? el.href : pointer ? dataHref(el) : '';   // SVG links: an object here
    const item = { role: r, label: l.slice(0, 80), selector: `[data-dompilot="${id}"]`, href,
                   path: path(target), dialog: d.dialog, modal: d.modal };
    // E41 fields only when not their default (false / "" / []): every key costs Playwright's serializer time on big
    // pages; the readers (extractor.extract, panel.js readPage) fill the defaults
    const st = state === null ? stateOf(el) : state;
    if (chromeOf(target)) item.chrome = true;
    if (st) item.state = st;
    if (el.tagName === 'SELECT') item.options = optionsOf(el);
    out.push(item);
  }
  // Re-review (pta-table-filter/dropdown): a custom dropdown's container (div role=listbox tabindex=0) and the
  // aria-expanded toggle inside it got the same name, "Minimum enrollments: Any" twice with no href - an ambiguous pair
  // (exact_match and Laya defer on such copies). One control: the toggle is listed, the container is not.
  function hasOwnTrigger(el, l) {
    const r = el.getAttribute('role');
    if (!(r === 'listbox' || r === 'combobox' || el.getAttribute('aria-haspopup') === 'listbox')) return false;
    for (const t of el.querySelectorAll('[aria-expanded], [aria-haspopup]')) {
      const pop = t.closest(POPUP);
      if ((pop && pop !== el) || !t.matches(SELECTOR)) continue;       // an option, or inside the list it opens
      if (visible(t) && label(t) === l) return true;
    }
    return false;
  }

  let pointers = 0;
  for (const el of ORDER) {
    if (el.getAttribute('role') === 'treeitem' && treeRow(el)) continue;
    let item = el, pointer = false;
    if (!el.matches(SELECTOR) && !extra(el)) {
      item = pointers < POINTER_CAP ? pointerItem(el) : null;
      if (!item) continue;
      pointer = true;
    }
    const [target, shown] = targetOf(item);
    if (!shown || seen.has(target)) continue;     // a hidden element costs one visible(), as before E38 (review #30)
    const r = pointer ? 'button' : role(item);
    if (!r) continue;
    const l = label(item);
    if (!l) continue;              // unlabeled elements are useless to the model
    if (!pointer && hasOwnTrigger(item, l)) continue;
    push(item, target, r, l, null, pointer);
    if (pointer) pointers++;
  }
  return out;
};
