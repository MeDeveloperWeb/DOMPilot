/* HelpHub - a help center (client routes under /helpdesk) with a support chat widget that lives in a
 * CROSS-ORIGIN iframe (page on localhost, widget on 127.0.0.1, or the other way round).
 * State: sessionStorage helphub_feedback. */
(function () {
  'use strict';
  const { store, esc, toast } = Kit;
  const A = window.HH_ARTICLES;
  const BY = Object.fromEntries(A.map((a) => [a.slug, a]));
  const CATS = window.HH_CATEGORIES;
  const CAT = Object.fromEntries(CATS.map((c) => [c.slug, c]));
  const PER = 5;
  const byDate = (a, b) => b.updated - a.updated;
  const root = document.getElementById('root');

  root.innerHTML = `
    <header class="top"><a class="logo" href="/helpdesk/">HelpHub <span>Help Center</span></a>
      <nav class="topnav"><a href="/helpdesk/articles">All articles</a><a href="/helpdesk/#faq">FAQ</a><a href="/helpdesk/status">System status</a></nav></header>
    <main id="view" class="wrap"></main>
    <footer class="foot muted small">HelpHub bench fixture. Need more help? Use the chat bubble.</footer>
    <button type="button" class="launcher" id="launcher" aria-label="Chat with support" aria-expanded="false">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 5h16v11H8l-4 4z"/></svg></button>
    <iframe id="hh-widget" class="widget-frame" title="HelpHub support chat" hidden></iframe>`;
  const view = document.getElementById('view');

  // ---------- chat widget (cross-origin iframe) ----------
  const otherHost = location.hostname === '127.0.0.1' ? 'localhost' : '127.0.0.1';
  const frame = document.getElementById('hh-widget');
  frame.src = location.protocol + '//' + otherHost + (location.port ? ':' + location.port : '') + '/helpdesk/widget.html';
  const launcher = document.getElementById('launcher');
  function openWidget(on) {
    frame.hidden = !on;
    launcher.setAttribute('aria-expanded', String(on));
    launcher.classList.toggle('open', on);
  }
  launcher.addEventListener('click', () => openWidget(frame.hidden));
  window.addEventListener('message', (e) => {
    if (e.source !== frame.contentWindow || !e.data) return;
    if (e.data.type === 'hh-close') openWidget(false);
  });

  // ---------- search ----------
  function search(q) {
    const toks = q.toLowerCase().split(/\s+/).filter(Boolean);
    return A.map((a) => {
      const t = a.title.toLowerCase();
      const k = a.keywords;
      const score = toks.reduce((s, w) => s + (t.includes(w) ? 3 : 0) + (k.includes(w) ? 1 : 0), 0);
      return { a, score };
    }).filter((x) => x.score > 0).sort((x, y) => y.score - x.score || byDate(x.a, y.a)).map((x) => x.a);
  }
  const searchBox = (q) => `<form class="hh-search" id="hh-search-form" role="search"><input type="search" id="hh-search" name="q" placeholder="Search for answers" aria-label="Search the help center" value="${esc(q || '')}">
    <button type="submit" class="btn btn-primary">Search</button></form>`;
  function wireSearch() {
    const f = document.getElementById('hh-search-form');
    if (!f) return;
    f.addEventListener('submit', (e) => {
      e.preventDefault();
      const q = document.getElementById('hh-search').value.trim();
      if (q) r.go('/helpdesk/search?q=' + encodeURIComponent(q));
    });
  }
  const item = (a) => `<li class="art-item"><a href="/helpdesk/articles/${a.slug}">${esc(a.title)}</a><div class="muted small">${esc(CAT[a.cat].name)} · Updated ${a.updated} Nov 2026</div></li>`;

  // ---------- views ----------
  function home() {
    document.title = 'HelpHub Help Center';
    const popular = ['welcome-to-helphub', 'change-your-plan', 'enable-two-factor', 'export-data-csv'].map((s) => BY[s]);
    view.innerHTML = `
      <section class="hero"><h1>How can we help?</h1>${searchBox('')}</section>
      <section><h2>Browse by category</h2><div class="cat-grid">${CATS.map((c) => `<a class="cat-card" href="/helpdesk/articles?category=${c.slug}"><b>${esc(c.name)}</b>
        <span class="muted small">${esc(c.blurb)}</span><span class="muted small">${A.filter((a) => a.cat === c.slug).length} articles</span></a>`).join('')}</div></section>
      <section class="card-box"><h2>Popular articles</h2><ul class="art-list">${popular.map(item).join('')}</ul></section>
      <section class="card-box" id="faq"><h2>Frequently asked questions</h2><div class="faq">${window.HH_FAQ.map(([q, ans], i) => `
        <div class="faq-item"><h3><button type="button" class="faq-q" id="faq-q-${i}" aria-expanded="false" aria-controls="faq-a-${i}">${esc(q)}<span class="chev" aria-hidden="true">▾</span></button></h3>
        <div class="faq-a" id="faq-a-${i}" role="region" aria-labelledby="faq-q-${i}" hidden>${esc(ans)}</div></div>`).join('')}</div></section>`;
    wireSearch();
    view.querySelector('.faq').addEventListener('click', (e) => {
      const b = e.target.closest('.faq-q');
      if (!b) return;
      const open = b.getAttribute('aria-expanded') !== 'true';
      view.querySelectorAll('.faq-q').forEach((x) => {                  // accordion: one open at a time
        const on = x === b && open;
        x.setAttribute('aria-expanded', String(on));
        document.getElementById(x.getAttribute('aria-controls')).hidden = !on;
      });
    });
    if (location.hash === '#faq') setTimeout(() => document.getElementById('faq').scrollIntoView(), 0);
  }

  function articles(params, query) {
    const cat = CAT[query.get('category')] ? query.get('category') : '';
    const list = A.filter((a) => !cat || a.cat === cat).sort(byDate);
    const pages = Math.max(1, Math.ceil(list.length / PER));
    const page = Math.min(pages, Math.max(1, Number(query.get('page')) || 1));
    const name = cat ? CAT[cat].name : 'All articles';
    document.title = name + ' · HelpHub';
    const qs = (p) => '/helpdesk/articles?' + (cat ? 'category=' + cat + '&' : '') + 'page=' + p;
    view.innerHTML = `
      <nav class="crumbs"><a href="/helpdesk/">Help Center</a> / <span>${esc(name)}</span></nav>
      <div class="two-col"><aside class="cat-side"><h3>Categories</h3><a href="/helpdesk/articles" class="${cat ? '' : 'active'}">All articles</a>
        ${CATS.map((c) => `<a href="/helpdesk/articles?category=${c.slug}" class="${c.slug === cat ? 'active' : ''}">${esc(c.name)}</a>`).join('')}</aside>
      <section class="card-box"><h1>${esc(name)}</h1><p class="muted">${list.length} articles · newest first</p>
        <ul class="art-list">${list.slice((page - 1) * PER, page * PER).map(item).join('')}</ul>
        <nav class="pager" aria-label="Pagination">${page > 1 ? `<a href="${qs(page - 1)}" rel="prev">← Previous</a>` : '<span></span>'}
          <span class="muted">Page ${page} of ${pages}</span>${page < pages ? `<a href="${qs(page + 1)}" rel="next">Next →</a>` : '<span></span>'}</nav>
      </section></div>`;
  }

  function searchView(params, query) {
    const q = (query.get('q') || '').trim();
    document.title = 'Search: ' + q + ' · HelpHub';
    const res = q ? search(q) : [];
    view.innerHTML = `<nav class="crumbs"><a href="/helpdesk/">Help Center</a> / <span>Search</span></nav>
      <section class="hero small-hero">${searchBox(q)}</section>
      <section class="card-box"><h1>${res.length} results for “${esc(q)}”</h1>${res.length ? `<ul class="art-list">${res.map(item).join('')}</ul>`
        : '<p class="muted">No articles found. Try different words, or ask us in the chat.</p>'}</section>`;
    wireSearch();
  }

  const REASONS = ['Steps are outdated', 'Hard to understand', 'Missing information', 'Did not solve my problem'];
  function article(params) {
    const a = BY[params.slug];
    if (!a) return notFound();
    document.title = a.title + ' · HelpHub';
    const fb = store.get('helphub_feedback', {})[a.slug];
    const related = A.filter((x) => x.cat === a.cat && x.slug !== a.slug).sort(byDate).slice(0, 3);
    const words = a.keywords.split(' ');
    view.innerHTML = `
      <nav class="crumbs"><a href="/helpdesk/">Help Center</a> / <a href="/helpdesk/articles?category=${a.cat}">${esc(CAT[a.cat].name)}</a> / <span>${esc(a.title)}</span></nav>
      <div class="two-col"><article class="card-box art">
        <h1>${esc(a.title)}</h1><p class="muted small">Updated ${a.updated} Nov 2026 · ${2 + (a.updated % 4)} min read</p>
        <p>This guide explains ${esc(a.title.toLowerCase().replace(/\?$/, ''))} step by step. It covers ${esc(words.slice(0, 3).join(', '))}.</p>
        <ol><li>Open <b>Settings</b> from the menu in the top right corner.</li><li>Choose the section for ${esc(words[0])}.</li>
          <li>Follow the on-screen steps and click <b>Save</b>.</li></ol>
        <p>If you still need help, contact us from the chat bubble and mention this article.</p>
        <div class="feedback" id="feedback">${fb ? '<p class="thanks">Thanks for your feedback!</p>' : `
          <span>Was this article helpful?</span> <button type="button" class="btn" id="fb-yes">Yes</button> <button type="button" class="btn" id="fb-no">No</button>`}</div>
      </article>
      <aside class="card-box related"><h3>Related articles</h3><ul class="art-list">${related.map((x) => `<li><a href="/helpdesk/articles/${x.slug}">${esc(x.title)}</a></li>`).join('')}</ul></aside></div>`;
    const box = document.getElementById('feedback');
    const record = (v) => {
      const all = store.get('helphub_feedback', {});
      all[a.slug] = v;
      store.set('helphub_feedback', all);
      box.innerHTML = '<p class="thanks">Thanks for your feedback!</p>';
      toast('Feedback sent');
    };
    const yes = document.getElementById('fb-yes');
    if (!yes) return;
    yes.addEventListener('click', () => record({ helpful: true }));
    document.getElementById('fb-no').addEventListener('click', () => {
      box.innerHTML = `<form id="fb-form" novalidate><p><b>Sorry about that. What went wrong?</b></p>
        ${REASONS.map((x, i) => `<label class="radio" for="fb-r${i}"><input type="radio" name="fb-reason" id="fb-r${i}" value="${x}"> ${x}</label>`).join('')}
        <div class="field"><label for="fb-comment">Anything else? (optional)</label><textarea id="fb-comment"></textarea></div>
        <div class="error-text" id="fb-err"></div><button type="submit" class="btn btn-primary">Send feedback</button></form>`;
      document.getElementById('fb-form').addEventListener('submit', (e) => {
        e.preventDefault();
        const pick = document.querySelector('input[name=fb-reason]:checked');
        if (!pick) { document.getElementById('fb-err').textContent = 'Choose a reason.'; return; }
        record({ helpful: false, reason: pick.value, comment: document.getElementById('fb-comment').value.trim() });
      });
    });
  }

  function status() {
    document.title = 'System status · HelpHub';
    view.innerHTML = '<section class="card-box"><h1>System status</h1><p>All systems operational.</p></section>';
  }
  function notFound() { view.innerHTML = '<div class="empty"><h1>Page not found</h1><a href="/helpdesk/">Help Center home</a></div>'; }

  const r = Kit.router('/helpdesk', [
    ['/', home], ['/articles', articles], ['/articles/:slug', article], ['/search', searchView], ['/status', status],
  ], notFound);
  r.resolve();
})();
