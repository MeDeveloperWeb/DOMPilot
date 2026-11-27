/* Tasky - a Trello-like kanban board (client routes /tasky/ and /tasky/card/<id>).
 * Cards are sortable-library divs (role=button, aria-roledescription=sortable). The quick "Card actions" button
 * shows only while hovering a card. State: sessionStorage tasky_board. */
(function () {
  'use strict';
  const { store, esc, toast } = Kit;
  const root = document.getElementById('root');
  const COLS = [['todo', 'To do'], ['progress', 'In progress'], ['review', 'Review'], ['done', 'Done']];
  const COLNAME = Object.fromEntries(COLS);
  const MEMBERS = ['Prakash Kumar', 'Riya Singh', 'Aman Verma', 'Neha Gupta'];
  const LABELS = ['Frontend', 'Backend', 'Bug', 'Docs', 'Research'];
  const card = (id, title, col, labels, assignee, desc, checklist) => ({ id, title, col, labels, assignee, desc: desc || '', checklist: checklist || [], comments: [] });
  window.TASKY_SEED = [
    card('update-readme', 'Update README', 'todo', ['Docs'], 'Prakash Kumar', 'Add setup steps and a screenshot.', [{ text: 'Install steps', done: true }, { text: 'Screenshot', done: false }]),
    card('design-login-page', 'Design login page', 'todo', ['Frontend'], null, 'Simple form, error states, mobile first.'),
    card('set-up-ci-pipeline', 'Set up CI pipeline', 'todo', ['Backend'], 'Aman Verma', 'Run tests on every push.'),
    card('write-parser-tests', 'Write unit tests for parser', 'todo', ['Backend'], null),
    card('fix-login-bug', 'Fix login bug', 'progress', ['Bug', 'Frontend'], 'Riya Singh', 'Users stay on the login page after a correct password.'),
    card('api-rate-limiting', 'API rate limiting', 'progress', [], null, '100 requests per minute per token.'),
    card('collect-training-data', 'Collect training data', 'progress', [], 'Prakash Kumar', 'Record 500 pages from practice sites.'),
    card('refactor-extractor', 'Refactor extractor', 'review', ['Backend'], 'Prakash Kumar'),
    card('dark-mode-styles', 'Dark mode styles', 'review', ['Frontend'], 'Neha Gupta'),
    card('project-synopsis', 'Project synopsis', 'done', ['Docs'], 'Prakash Kumar'),
    card('choose-dataset', 'Choose dataset', 'done', ['Research'], 'Prakash Kumar'),
    card('old-design-mockups', 'Old design mockups', 'done', ['Frontend'], 'Neha Gupta'),
  ];
  const board = () => store.init('tasky_board', { cards: window.TASKY_SEED });
  const save = (b) => store.set('tasky_board', b);
  board();
  const initials = (n) => n.split(' ').map((w) => w[0]).join('');
  let filter = '';
  const composerOpen = {};                                  // column id -> composer visible

  function boardView() {
    document.title = 'Minor Project · Tasky';
    const b = board();
    root.innerHTML = `
      <header class="top"><span class="logo">Tasky</span><h1 class="board-title">Minor Project</h1>
        <input type="search" id="card-filter" placeholder="Filter cards" aria-label="Filter cards" value="${esc(filter)}">
        <span class="spacer"></span>
        <div class="members">${MEMBERS.map((m) => `<span class="avatar" title="${esc(m)}">${initials(m)}</span>`).join('')}</div>
        <button type="button" class="btn">Share</button></header>
      <main class="board" id="board">${COLS.map(([k, name]) => {
        const cards = b.cards.filter((c) => c.col === k && (!filter || c.title.toLowerCase().includes(filter.toLowerCase())));
        return `<section class="column" data-col="${k}" aria-label="${name}">
          <header class="col-head"><h2>${name}</h2><span class="count">${b.cards.filter((c) => c.col === k).length}</span></header>
          <div class="cards">${cards.map(cardHtml).join('')}</div>
          <footer class="col-foot">${composerOpen[k] ? `<div class="composer"><textarea placeholder="Enter a title for this card…" aria-label="Card title"></textarea>
            <div class="row"><button type="button" class="btn btn-primary" data-add="${k}">Add card</button><button type="button" class="icon-btn" aria-label="Cancel" data-close-composer="${k}">×</button></div></div>`
            : `<button type="button" class="add-card-btn" data-open-composer="${k}">+ Add a card</button>`}</footer>
        </section>`;
      }).join('')}</main>
      <div id="overlay-host"></div>`;
    document.getElementById('card-filter').addEventListener('input', Kit.debounce((e) => {
      filter = e.target.value;
      const pos = e.target.selectionStart;
      boardView();
      const f = document.getElementById('card-filter');
      f.focus();
      f.setSelectionRange(pos, pos);
    }, 200));
    const ta = document.querySelector('.composer textarea');
    if (ta) {
      ta.focus();
      ta.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); addCard(ta.closest('.column').dataset.col, ta.value); } });
    }
  }
  function cardHtml(c) {
    const done = c.checklist.filter((x) => x.done).length;
    return `<div class="card" role="button" tabindex="0" aria-roledescription="sortable" data-card="${c.id}">
      ${c.labels.length ? `<div class="labels">${c.labels.map((l) => `<span class="lbl lbl-${l.toLowerCase()}">${l}</span>`).join('')}</div>` : ''}
      <div class="card-title">${esc(c.title)}</div>
      <div class="card-foot">${c.checklist.length ? `<span class="muted small">☑ ${done}/${c.checklist.length}</span>` : ''}<span class="spacer"></span>${c.assignee ? `<span class="avatar sm" title="${esc(c.assignee)}">${initials(c.assignee)}</span>` : ''}</div>
      <button type="button" class="icon-btn card-actions" aria-label="Card actions" data-actions="${c.id}">⋯</button>
    </div>`;
  }
  function addCard(col, title) {
    title = (title || '').trim();
    if (!title) return;
    const b = board();
    let id = Kit.slugify(title) || 'card';
    while (b.cards.some((c) => c.id === id)) id += '-2';
    b.cards.push(card(id, title, col, [], null));
    save(b);
    toast('Card added to ' + COLNAME[col]);
    boardView();
  }
  function moveCard(id, col) {
    const b = board();
    const c = b.cards.find((x) => x.id === id);
    if (!c || c.col === col) return;
    c.col = col;
    b.cards = b.cards.filter((x) => x.id !== id).concat([c]);       // goes to the bottom of the list
    save(b);
    toast('Moved “' + c.title + '” to ' + COLNAME[col]);
  }
  function deleteCard(id) {
    const b = board();
    const idx = b.cards.findIndex((x) => x.id === id);
    if (idx < 0) return;
    const [gone] = b.cards.splice(idx, 1);
    save(b);
    toast('Card deleted', { ms: 15000, action: 'Undo', onAction: () => {
      const bb = board();
      bb.cards.splice(Math.min(idx, bb.cards.length), 0, gone);
      save(bb);
      if (location.pathname.replace(/\/$/, '') === '/tasky') boardView();
    } });
  }

  document.addEventListener('click', (e) => {
    if (!document.getElementById('board')) return;
    const act = e.target.closest('[data-actions]');
    if (act) { e.stopPropagation(); openActions(act); return; }
    const mv = e.target.closest('[data-move]');
    if (mv) { moveCard(mv.dataset.cardId, mv.dataset.move); boardView(); return; }
    const del = e.target.closest('[data-quick-delete]');
    if (del) { deleteCard(del.dataset.quickDelete); boardView(); return; }
    const oc = e.target.closest('[data-open-composer]');
    if (oc) { composerOpen[oc.dataset.openComposer] = true; boardView(); return; }
    const cc = e.target.closest('[data-close-composer]');
    if (cc) { composerOpen[cc.dataset.closeComposer] = false; boardView(); return; }
    const add = e.target.closest('[data-add]');
    if (add) { addCard(add.dataset.add, add.closest('.composer').querySelector('textarea').value); return; }
    if (e.target.closest('.actions-menu')) return;
    const c = e.target.closest('.card[data-card]');
    if (c && !e.target.closest('#overlay-host')) r.go('/tasky/card/' + c.dataset.card);
  });
  document.addEventListener('keydown', (e) => {
    const c = e.target.closest && e.target.closest('.card[data-card]');
    if (c && (e.key === 'Enter' || e.key === ' ') && e.target === c) { e.preventDefault(); r.go('/tasky/card/' + c.dataset.card); }
  });

  function openActions(btn) {
    document.querySelectorAll('.actions-menu').forEach((x) => x.remove());
    const id = btn.dataset.actions;
    const c = board().cards.find((x) => x.id === id);
    const menu = document.createElement('div');
    menu.className = 'actions-menu';
    menu.innerHTML = `<div class="muted small menu-title">Card actions</div>` +
      COLS.filter(([k]) => k !== c.col).map(([k, n]) => `<button type="button" class="menu-item" data-move="${k}" data-card-id="${id}">Move to ${n}</button>`).join('') +
      `<button type="button" class="menu-item danger" data-quick-delete="${id}">Delete card</button>`;
    btn.closest('.card').appendChild(menu);
    const off = (e) => { if (!menu.contains(e.target)) { menu.remove(); document.removeEventListener('mousedown', off); } };
    setTimeout(() => document.addEventListener('mousedown', off), 0);
  }

  // ---------- card detail (overlay route) ----------
  function cardView(params) {
    if (!document.getElementById('board')) boardView();
    const c = board().cards.find((x) => x.id === params.id);
    const host = document.getElementById('overlay-host');
    if (!c) { host.innerHTML = ''; r.go('/tasky/', { replace: true }); return; }
    document.title = c.title + ' · Tasky';
    const update = (fn, msg) => {
      const b = board();
      const x = b.cards.find((y) => y.id === c.id);
      fn(x);
      save(b);
      if (msg) toast(msg);
      boardView();
      cardView(params);
    };
    host.innerHTML = `<div class="overlay" id="overlay"><div class="detail" role="dialog" aria-modal="true" aria-labelledby="detail-title">
      <div class="detail-head"><h2 id="detail-title">${esc(c.title)}</h2><button type="button" class="icon-btn" aria-label="Close" id="detail-close">×</button></div>
      <div class="detail-body"><div class="detail-main">
        <div class="field inline"><label for="card-list">In list</label><select id="card-list">${COLS.map(([k, n]) => `<option value="${k}"${k === c.col ? ' selected' : ''}>${n}</option>`).join('')}</select></div>
        <div class="field"><span class="label">Assignee</span><div class="assign"><button type="button" class="btn" id="assign-btn" aria-haspopup="true">${c.assignee ? esc(c.assignee) : 'Assign'}</button>
          <div class="member-pop" id="member-pop" hidden>${MEMBERS.map((m) => `<button type="button" class="member-opt" data-member="${esc(m)}"><span class="avatar sm">${initials(m)}</span> ${esc(m)}</button>`).join('')}
          <button type="button" class="member-opt muted" data-member="">Unassign</button></div></div></div>
        <div class="field"><span class="label">Labels</span><div class="label-row">${LABELS.map((l) => `<button type="button" class="label-chip lbl-${l.toLowerCase()}" aria-pressed="${c.labels.includes(l)}" data-label="${l}">${l}</button>`).join('')}</div></div>
        <div class="field"><label for="card-desc">Description</label><textarea id="card-desc" placeholder="Add a more detailed description…">${esc(c.desc)}</textarea>
          <div><button type="button" class="btn" id="desc-save">Save</button></div></div>
        <div class="field"><span class="label">Checklist ${c.checklist.length ? `(${c.checklist.filter((x) => x.done).length}/${c.checklist.length})` : ''}</span>
          <div class="checklist">${c.checklist.map((it, i) => `<label class="check-item"><input type="checkbox" data-check="${i}"${it.done ? ' checked' : ''}> ${esc(it.text)}</label>`).join('') || '<p class="muted small">No items yet.</p>'}</div>
          <div class="row"><input type="text" id="checklist-input" placeholder="Add an item" aria-label="Add a checklist item"><button type="button" class="btn" id="checklist-add">Add</button></div></div>
      </div><aside class="detail-side">
        <div class="muted small">Actions</div>
        <button type="button" class="btn" id="dup-btn">Duplicate</button>
        <button type="button" class="btn btn-danger" id="delete-btn">Delete card</button>
        <div id="del-confirm" hidden class="del-confirm"><p class="small">Delete this card? You can undo for a few seconds.</p><button type="button" class="btn btn-danger" id="delete-yes">Delete</button></div>
      </aside></div></div></div>`;
    const close = () => r.go('/tasky/');
    document.getElementById('detail-close').addEventListener('click', close);
    document.getElementById('overlay').addEventListener('mousedown', (e) => { if (e.target.id === 'overlay') close(); });
    document.getElementById('card-list').addEventListener('change', (e) => { moveCard(c.id, e.target.value); boardView(); cardView(params); });
    const pop = document.getElementById('member-pop');
    document.getElementById('assign-btn').addEventListener('click', () => { pop.hidden = !pop.hidden; });
    pop.addEventListener('click', (e) => {
      const m = e.target.closest('[data-member]');
      if (m) update((x) => { x.assignee = m.dataset.member || null; }, m.dataset.member ? 'Assigned to ' + m.dataset.member : 'Unassigned');
    });
    document.querySelector('.label-row').addEventListener('click', (e) => {
      const l = e.target.closest('[data-label]');
      if (l) update((x) => { const k = l.dataset.label; x.labels = x.labels.includes(k) ? x.labels.filter((y) => y !== k) : x.labels.concat([k]); });
    });
    document.getElementById('desc-save').addEventListener('click', () => update((x) => { x.desc = document.getElementById('card-desc').value.trim(); }, 'Description saved'));
    document.querySelector('.checklist').addEventListener('change', (e) => {
      const i = e.target.dataset.check;
      if (i != null) update((x) => { x.checklist[Number(i)].done = e.target.checked; });
    });
    const addItem = () => {
      const v = document.getElementById('checklist-input').value.trim();
      if (v) update((x) => { x.checklist.push({ text: v, done: false }); });
    };
    document.getElementById('checklist-add').addEventListener('click', addItem);
    document.getElementById('checklist-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') addItem(); });
    document.getElementById('dup-btn').addEventListener('click', () => {
      const b = board();
      const x = b.cards.find((y) => y.id === c.id);
      b.cards.push(Object.assign(JSON.parse(JSON.stringify(x)), { id: x.id + '-copy', title: x.title + ' (copy)' }));
      save(b);
      toast('Card duplicated');
      boardView();
      cardView(params);
    });
    document.getElementById('delete-btn').addEventListener('click', () => { document.getElementById('del-confirm').hidden = false; });
    document.getElementById('delete-yes').addEventListener('click', () => { deleteCard(c.id); r.go('/tasky/'); });
    const esc2 = (e) => { if (e.key === 'Escape' && document.getElementById('overlay')) { document.removeEventListener('keydown', esc2); close(); } };
    document.addEventListener('keydown', esc2);
  }

  const r = Kit.router('/tasky', [
    ['/', boardView],
    ['/card/:id', cardView],
  ], () => r.go('/tasky/', { replace: true }));
  r.resolve();
})();
