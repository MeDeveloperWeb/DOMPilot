/* Kartly - a small shopping SPA (client routes under /shop). State: sessionStorage kartly_cart, kartly_orders. */
(function () {
  'use strict';
  const { store, esc, inr, toast } = Kit;
  const P = window.KARTLY_PRODUCTS;
  const CATS = window.KARTLY_CATEGORIES;
  const BY = Object.fromEntries(P.map((p) => [p.slug, p]));
  const CAT = Object.fromEntries(CATS.map((c) => [c.slug, c]));
  const FEATURED = window.KARTLY_FEATURED;
  const rank = (p) => FEATURED.indexOf(p.slug);
  const PAGE = 12;

  const COLOR_HEX = { Black: '#111827', White: '#f9fafb', Blue: '#2563eb', Grey: '#9ca3af', Navy: '#1e3a8a',
    Brown: '#78350f', Red: '#dc2626', 'Light Blue': '#93c5fd' };

  const root = document.getElementById('root');
  root.innerHTML = `
    <header class="topbar">
      <a class="logo" href="/shop/">Kartly</a>
      <form class="search" id="search-form" role="search" autocomplete="off">
        <input id="q" name="q" type="search" placeholder="Search for products, brands and more" aria-label="Search products">
        <button type="submit" class="icon-btn search-go" aria-label="Search">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>
        </button>
        <ul id="suggest" class="suggest" role="listbox" hidden></ul>
      </form>
      <div class="spacer"></div>
      <span class="hello muted">Hello, Guest</span>
      <a class="cart-link" href="/shop/cart" aria-label="Cart">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 4h2l2.4 11h11l2-8H6.2"/><circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/></svg>
        <span>Cart</span><span class="cart-badge" id="cart-badge" hidden>0</span>
      </a>
    </header>
    <nav class="catnav">
      <a href="/shop/">All products</a>
      ${CATS.map((c) => `<a href="/shop/c/${c.slug}">${esc(c.name)}</a>`).join('')}
      <span class="spacer"></span><span class="muted small">Free delivery on orders above ${inr(999)}</span>
    </nav>
    <main id="view" class="container"></main>
    <footer class="foot muted small">Kartly bench fixture. No real payments, no network.</footer>`;
  const view = document.getElementById('view');

  // ---------- state ----------
  const getCart = () => store.init('kartly_cart', { items: [], coupon: null });
  function setCart(c) { store.set('kartly_cart', c); renderBadge(); }
  function renderBadge() {
    const n = getCart().items.reduce((s, i) => s + i.qty, 0);
    const b = document.getElementById('cart-badge');
    b.textContent = n;
    b.hidden = n === 0;
    document.querySelector('.cart-link').setAttribute('aria-label', 'Cart, ' + n + (n === 1 ? ' item' : ' items'));
  }
  function addToCart(slug, size, color, qty) {
    const c = getCart();
    const hit = c.items.find((i) => i.slug === slug && i.size === size && i.color === color);
    if (hit) hit.qty += qty; else c.items.push({ slug, size, color, qty });
    setCart(c);
    toast('Added to cart: ' + BY[slug].name + (qty > 1 ? ' × ' + qty : ''), { action: 'View cart', onAction: () => r.go('/shop/cart'), kind: 'success' });
  }

  const COUPONS = {
    SAVE10: { kind: 'pct', value: 10, max: 500, desc: '10% off (up to ' + inr(500) + ')' },
    FLAT200: { kind: 'flat', value: 200, min: 1500, desc: inr(200) + ' off on orders above ' + inr(1500) },
    WELCOME20: { expired: true },
  };
  function totals(c, express) {
    const lines = c.items.map((i) => ({ ...i, p: BY[i.slug], total: BY[i.slug].price * i.qty }));
    const subtotal = lines.reduce((s, l) => s + l.total, 0);
    let discount = 0;
    const cp = c.coupon && COUPONS[c.coupon];
    if (cp && !cp.expired) {
      if (cp.kind === 'pct') discount = Math.min(Math.round(subtotal * cp.value / 100), cp.max);
      if (cp.kind === 'flat' && subtotal >= cp.min) discount = cp.value;
    }
    const after = subtotal - discount;
    const delivery = lines.length === 0 ? 0 : (after >= 999 ? 0 : 49) + (express ? 99 : 0);
    return { lines, subtotal, discount, delivery, total: after + delivery, count: c.items.reduce((s, i) => s + i.qty, 0) };
  }

  // ---------- search ----------
  function searchProducts(q) {
    const norm = (s) => s.toLowerCase().replace(/['’]/g, '');
    const toks = norm(q).split(/\s+/).filter(Boolean);
    const scored = P.map((p) => {
      const hay = norm(p.name + ' ' + p.brand + ' ' + p.tags + ' ' + CAT[p.cat].name);
      const score = toks.filter((t) => hay.includes(t) || (t.endsWith('s') && hay.includes(t.slice(0, -1)))).length;
      return { p, score };
    }).filter((x) => x.score > 0);
    const full = scored.filter((x) => x.score === toks.length);
    const use = full.length ? full : scored;
    return use.sort((a, b) => b.score - a.score || rank(a.p) - rank(b.p)).map((x) => x.p);
  }

  // ---------- pieces ----------
  const thumb = (p, big) => `<div class="thumb${big ? ' big' : ''}" style="background:${p.thumb}" aria-hidden="true">${esc(p.brand[0])}</div>`;
  const off = (p) => Math.round((1 - p.price / p.mrp) * 100);
  function card(p) {
    const quick = p.sizes || p.colors
      ? `<span class="muted small opts">${p.sizes ? p.sizes.length + ' sizes' : ''}${p.colors && p.colors.length > 1 ? ' · ' + p.colors.length + ' colours' : ''}</span>`
      : `<button type="button" class="icon-btn quick-add" aria-label="Add to cart" data-action="quick-add" data-slug="${p.slug}">
           <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 4h2l2.4 11h11l2-8H6.2"/><path d="M14 3v6M11 6h6"/></svg></button>`;
    return `<div class="product-card" data-href="/shop/p/${p.slug}">
        ${thumb(p)}
        <a class="product-title" href="/shop/p/${p.slug}">${esc(p.name)}</a>
        <div class="price-row"><b>${inr(p.price)}</b> <s class="muted">${inr(p.mrp)}</s> <span class="off">${off(p)}% off</span></div>
        <div class="rating-row"><span class="stars">★ ${p.rating.toFixed(1)}</span> <span class="muted">(${p.reviews.toLocaleString('en-IN')})</span>${quick}</div>
      </div>`;
  }
  const grid = (list) => list.length ? `<div class="grid">${list.map(card).join('')}</div>` : '<div class="empty">No products found.</div>';

  // ---------- views ----------
  function home() {
    document.title = 'Kartly - Online Shopping';
    let shown = PAGE;
    const all = P.slice().sort((a, b) => rank(a) - rank(b));
    view.innerHTML = `
      <section class="hero"><div><h1>Big Winter Sale</h1><p>Up to 70% off on top brands. Use code <b>SAVE10</b> for an extra 10% off.</p></div></section>
      <h2>Shop by category</h2>
      <div class="cat-tiles">${CATS.map((c) => `<div class="cat-tile" data-href="/shop/c/${c.slug}">${esc(c.name)}</div>`).join('')}</div>
      <div class="row section-head"><h2>All products</h2><span class="spacer"></span><span class="muted" id="shown-count"></span></div>
      <div id="all-grid"></div>
      <div class="load-more-wrap" id="more-wrap"></div>`;
    function paint() {
      document.getElementById('all-grid').innerHTML = grid(all.slice(0, shown));
      document.getElementById('shown-count').textContent = 'Showing ' + Math.min(shown, all.length) + ' of ' + all.length + ' products';
      document.getElementById('more-wrap').innerHTML = shown < all.length
        ? '<button type="button" class="btn" id="load-more">Load more products</button>' : '<p class="muted">You have seen all products.</p>';
      const lm = document.getElementById('load-more');
      if (lm) lm.addEventListener('click', () => {
        lm.disabled = true;
        lm.innerHTML = '<span class="spinner"></span> Loading…';
        setTimeout(() => { shown += PAGE; paint(); }, 350);      // pretend fetch
      });
    }
    paint();
  }

  const SORTS = [
    { value: 'featured', label: 'Featured' },
    { value: 'price-asc', label: 'Price: Low to High' },
    { value: 'price-desc', label: 'Price: High to Low' },
    { value: 'rating', label: 'Customer rating' },
  ];
  function sortList(list, how) {
    const l = list.slice();
    if (how === 'price-asc') l.sort((a, b) => a.price - b.price);
    else if (how === 'price-desc') l.sort((a, b) => b.price - a.price);
    else if (how === 'rating') l.sort((a, b) => b.rating - a.rating || b.reviews - a.reviews);
    else l.sort((a, b) => rank(a) - rank(b));
    return l;
  }
  function category(params, query) {
    const c = CAT[params.cat];
    if (!c) return notFound();
    document.title = c.name + ' - Kartly';
    const items = P.filter((p) => p.cat === c.slug);
    let sort = SORTS.some((s) => s.value === query.get('sort')) ? query.get('sort') : 'featured';
    view.innerHTML = `
      <nav class="crumbs"><a href="/shop/">Home</a> / <span>${esc(c.name)}</span></nav>
      <div class="row section-head"><h1>${esc(c.name)}</h1><span class="muted">${items.length} products</span><span class="spacer"></span><div id="sort-dd"></div></div>
      <div id="cat-grid"></div>`;
    const paint = () => { document.getElementById('cat-grid').innerHTML = grid(sortList(items, sort)); };
    Kit.dropdown(document.getElementById('sort-dd'), {
      label: 'Sort by', name: 'sort', items: SORTS, value: sort,
      onChange: (v) => { sort = v; history.replaceState({}, '', '/shop/c/' + c.slug + (v === 'featured' ? '' : '?sort=' + v)); paint(); },
    });
    paint();
  }

  function search(params, query) {
    const q = (query.get('q') || '').trim();
    document.getElementById('q').value = q;
    document.title = (q ? q + ' - ' : '') + 'Search - Kartly';
    const res = q ? searchProducts(q) : [];
    view.innerHTML = `<div class="row section-head"><h1>Results for “${esc(q)}”</h1><span class="muted">${res.length} ${res.length === 1 ? 'product' : 'products'}</span></div>${grid(res)}`;
  }

  function product(params) {
    const p = BY[params.slug];
    if (!p) return notFound();
    document.title = p.name + ' - Kartly';
    let size = null;
    let color = p.colors && p.colors.length === 1 ? p.colors[0] : null;
    let qty = 1;
    view.innerHTML = `
      <nav class="crumbs"><a href="/shop/">Home</a> / <a href="/shop/c/${p.cat}">${esc(CAT[p.cat].name)}</a> / <span>${esc(p.name)}</span></nav>
      <div class="pdp">
        <div>${thumb(p, true)}</div>
        <div class="pdp-info">
          <div class="muted">${esc(p.brand)}</div>
          <h1>${esc(p.name)}</h1>
          <div class="rating-row"><span class="stars">★ ${p.rating.toFixed(1)}</span> <span class="muted">${p.reviews.toLocaleString('en-IN')} ratings</span></div>
          <div class="pdp-price"><b>${inr(p.price)}</b> <s class="muted">M.R.P. ${inr(p.mrp)}</s> <span class="off">${off(p)}% off</span></div>
          <div class="muted small">Inclusive of all taxes</div>
          ${p.sizes ? `<div class="opt-group"><div class="opt-title">Size</div><div class="sizes">${p.sizes.map((s) =>
            `<button type="button" class="size-btn" aria-pressed="false" data-size="${esc(s)}">${esc(s)}</button>`).join('')}</div></div>` : ''}
          ${p.colors ? `<div class="opt-group"><div class="opt-title">Colour: <span id="color-name">${esc(color || 'Select')}</span></div><div class="swatches">${p.colors.map((c) =>
            `<button type="button" class="swatch${c === color ? ' on' : ''}" aria-label="Colour: ${esc(c)}" title="${esc(c)}" data-color="${esc(c)}" style="background:${COLOR_HEX[c]}"></button>`).join('')}</div></div>` : ''}
          <div class="opt-group"><div class="opt-title">Quantity</div>
            <div class="qty"><button type="button" class="icon-btn" aria-label="Decrease quantity" data-q="-1">&minus;</button>
            <span class="qty-n" id="qty-n">1</span><button type="button" class="icon-btn" aria-label="Increase quantity" data-q="1">+</button></div></div>
          <div class="form-error" id="pdp-error" hidden></div>
          <div class="row"><button type="button" class="btn btn-primary btn-lg" id="add-btn">Add to cart</button>
            <button type="button" class="btn btn-lg" id="buy-btn">Buy now</button></div>
          <div class="pin-check"><input type="text" id="pin" placeholder="Enter delivery PIN code" maxlength="6"> <button type="button" class="btn-link" id="pin-btn">Check</button> <span id="pin-msg" class="muted small"></span></div>
          <h3>About this item</h3>
          <ul class="muted"><li>${esc(p.brand)} quality with 1 year warranty${p.sizes ? ' (manufacturing defects)' : ''}.</li><li>Easy 7 day returns and exchanges.</li><li>Pay on delivery available.</li></ul>
        </div>
      </div>`;
    const err = document.getElementById('pdp-error');
    view.querySelectorAll('.size-btn').forEach((b) => b.addEventListener('click', () => {
      size = b.dataset.size;
      view.querySelectorAll('.size-btn').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      err.hidden = true;
    }));
    view.querySelectorAll('.swatch').forEach((b) => b.addEventListener('click', () => {
      color = b.dataset.color;
      view.querySelectorAll('.swatch').forEach((x) => x.classList.toggle('on', x === b));
      document.getElementById('color-name').textContent = color;
      err.hidden = true;
    }));
    view.querySelectorAll('[data-q]').forEach((b) => b.addEventListener('click', () => {
      qty = Math.max(1, Math.min(10, qty + Number(b.dataset.q)));
      document.getElementById('qty-n').textContent = qty;
    }));
    function tryAdd() {
      const miss = [];
      if (p.sizes && !size) miss.push('a size');
      if (p.colors && !color) miss.push('a colour');
      if (miss.length) { err.textContent = 'Please select ' + miss.join(' and ') + '.'; err.hidden = false; return false; }
      addToCart(p.slug, size, color, qty);
      return true;
    }
    document.getElementById('add-btn').addEventListener('click', tryAdd);
    document.getElementById('buy-btn').addEventListener('click', () => { if (tryAdd()) r.go('/shop/checkout'); });
    document.getElementById('pin-btn').addEventListener('click', () => {
      const v = document.getElementById('pin').value.trim();
      document.getElementById('pin-msg').textContent = /^\d{6}$/.test(v) ? 'Delivery by Fri, 4 Dec' : 'Enter a valid PIN code';
    });
  }

  function cartPage() {
    document.title = 'Your cart - Kartly';
    const c = getCart();
    if (!c.items.length) {
      view.innerHTML = '<h1>Your cart</h1><div class="empty card-box">Your cart is empty. <a href="/shop/">Continue shopping</a></div>';
      return;
    }
    const t = totals(c, false);
    const msg = cartPage.msg || '';
    cartPage.msg = '';
    view.innerHTML = `
      <h1>Your cart <span class="muted">(${t.count} ${t.count === 1 ? 'item' : 'items'})</span></h1>
      <div class="cart-layout">
        <div class="card-box cart-lines">
          ${t.lines.map((l, idx) => `<div class="cart-line" data-idx="${idx}">
              ${thumb(l.p)}
              <div class="cl-main"><a href="/shop/p/${l.slug}">${esc(l.p.name)}</a>
                <div class="muted small">${[l.size && 'Size: ' + l.size, l.color && 'Colour: ' + l.color].filter(Boolean).join(' · ') || '&nbsp;'}</div>
                <div class="qty"><button type="button" class="icon-btn" aria-label="Decrease quantity" data-line-q="-1">&minus;</button>
                <span class="qty-n">${l.qty}</span><button type="button" class="icon-btn" aria-label="Increase quantity" data-line-q="1">+</button></div></div>
              <div class="cl-price"><b>${inr(l.total)}</b>
                <button type="button" class="icon-btn" aria-label="Remove item" title="Remove" data-remove="1">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg></button></div>
            </div>`).join('')}
        </div>
        <aside class="card-box summary">
          <div class="coupon">
            ${c.coupon && COUPONS[c.coupon] && !COUPONS[c.coupon].expired
              ? `<div class="coupon-on"><b>${esc(c.coupon)}</b> applied — ${esc(COUPONS[c.coupon].desc)} <button type="button" class="btn-link" id="coupon-remove">Remove</button></div>`
              : `<div class="row"><input type="text" id="coupon" placeholder="Enter coupon code" aria-label="Coupon code"><button type="button" class="btn" id="coupon-apply">Apply</button></div>`}
            <div class="error-text" id="coupon-msg">${esc(msg)}</div>
          </div>
          <div class="sum-row"><span>Subtotal (${t.count} ${t.count === 1 ? 'item' : 'items'})</span><span>${inr(t.subtotal)}</span></div>
          <div class="sum-row"><span>Discount</span><span id="discount">${t.discount ? '−' + inr(t.discount) : inr(0)}</span></div>
          <div class="sum-row"><span>Delivery</span><span>${t.delivery ? inr(t.delivery) : 'FREE'}</span></div>
          <div class="sum-row total"><span>Total</span><span id="cart-total">${inr(t.total)}</span></div>
          <button type="button" class="btn btn-primary btn-block" id="to-checkout">Proceed to checkout</button>
        </aside>
      </div>`;
    view.querySelectorAll('.cart-line').forEach((row) => {
      const idx = Number(row.dataset.idx);
      row.querySelectorAll('[data-line-q]').forEach((b) => b.addEventListener('click', () => {
        const cc = getCart();
        cc.items[idx].qty = Math.max(1, Math.min(10, cc.items[idx].qty + Number(b.dataset.lineQ)));
        recheckCoupon(cc);
        setCart(cc);
        cartPage();
      }));
      row.querySelector('[data-remove]').addEventListener('click', () => {
        const cc = getCart();
        const gone = cc.items.splice(idx, 1)[0];
        recheckCoupon(cc);
        setCart(cc);
        toast('Removed ' + BY[gone.slug].name + ' from your cart');
        cartPage();
      });
    });
    const apply = document.getElementById('coupon-apply');
    if (apply) {
      const input = document.getElementById('coupon');
      const doApply = () => {
        const code = input.value.trim().toUpperCase();
        const out = document.getElementById('coupon-msg');
        const cp = COUPONS[code];
        if (!code) { out.textContent = 'Enter a coupon code'; return; }
        if (!cp) { out.textContent = 'Invalid coupon code'; return; }
        if (cp.expired) { out.textContent = 'This coupon has expired'; return; }
        const tt = totals(getCart(), false);
        if (cp.min && tt.subtotal < cp.min) {
          out.textContent = 'Add items worth ' + inr(cp.min - tt.subtotal) + ' more to use ' + code + ' (minimum order ' + inr(cp.min) + ')';
          return;
        }
        const cc = getCart();
        cc.coupon = code;
        setCart(cc);
        toast('Coupon ' + code + ' applied', { kind: 'success' });
        cartPage();
      };
      apply.addEventListener('click', doApply);
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter') doApply(); });
    }
    const rm = document.getElementById('coupon-remove');
    if (rm) rm.addEventListener('click', () => { const cc = getCart(); cc.coupon = null; setCart(cc); cartPage(); });
    document.getElementById('to-checkout').addEventListener('click', () => r.go('/shop/checkout'));
  }
  function recheckCoupon(cc) {
    const cp = cc.coupon && COUPONS[cc.coupon];
    if (cp && cp.min && totals(cc, false).subtotal < cp.min) {
      cartPage.msg = cc.coupon + ' was removed: minimum order ' + inr(cp.min);
      cc.coupon = null;
    }
  }

  function checkout() {
    document.title = 'Checkout - Kartly';
    const c = getCart();
    if (!c.items.length) { view.innerHTML = '<h1>Checkout</h1><div class="empty card-box">Your cart is empty. <a href="/shop/">Continue shopping</a></div>'; return; }
    const states = window.KARTLY_STATES;
    view.innerHTML = `
      <h1>Checkout</h1>
      <div class="cart-layout">
        <form class="card-box" id="co-form" novalidate>
          <h2>1. Delivery address</h2>
          <div class="grid2">
            <div class="field"><label for="co-name">Full name</label><input type="text" id="co-name" autocomplete="name"></div>
            <div class="field"><label for="co-phone">Mobile number</label><input type="tel" id="co-phone" placeholder="10-digit mobile number"></div>
          </div>
          <div class="field"><label for="co-address">Address (house no, street, area)</label><input type="text" id="co-address"></div>
          <div class="grid3">
            <div class="field"><label for="co-city">City</label><input type="text" id="co-city"></div>
            <div class="field"><label for="co-state">State</label><select id="co-state"><option value="">Select state</option>${states.map((s) => `<option>${esc(s)}</option>`).join('')}</select></div>
            <div class="field"><label for="co-pin">PIN code</label><input type="text" id="co-pin" maxlength="6" inputmode="numeric"></div>
          </div>
          <h2>2. Delivery speed</h2>
          <div class="radio-cards">
            <label class="radio-card"><input type="radio" class="sr-only" name="delivery" value="standard" checked>
              <span class="rc-title">Standard delivery</span><span class="muted small">4–6 days · Free above ${inr(999)}</span></label>
            <label class="radio-card"><input type="radio" class="sr-only" name="delivery" value="express">
              <span class="rc-title">Express delivery</span><span class="muted small">Tomorrow · ${inr(99)} extra</span></label>
          </div>
          <h2>3. Payment</h2>
          <div class="pay-opts">
            <label><input type="radio" name="pay" value="cod" checked> Cash on delivery</label>
            <label class="muted"><input type="radio" name="pay" value="upi" disabled> UPI (coming soon)</label>
            <label class="muted"><input type="radio" name="pay" value="card" disabled> Credit / debit card (coming soon)</label>
          </div>
          <div class="form-error" id="co-error" hidden></div>
          <button type="submit" class="btn btn-primary btn-lg" id="place-order">Place order</button>
        </form>
        <aside class="card-box summary" id="co-summary"></aside>
      </div>`;
    const form = document.getElementById('co-form');
    const express = () => form.querySelector('input[name=delivery]:checked').value === 'express';
    function paintSummary() {
      const t = totals(getCart(), express());
      document.getElementById('co-summary').innerHTML = `<h3>Order summary</h3>
        ${t.lines.map((l) => `<div class="sum-row"><span>${esc(l.p.name)} × ${l.qty}</span><span>${inr(l.total)}</span></div>`).join('')}
        <div class="sum-row"><span>Subtotal</span><span>${inr(t.subtotal)}</span></div>
        ${t.discount ? `<div class="sum-row"><span>Discount (${esc(getCart().coupon)})</span><span>−${inr(t.discount)}</span></div>` : ''}
        <div class="sum-row"><span>Delivery</span><span>${t.delivery ? inr(t.delivery) : 'FREE'}</span></div>
        <div class="sum-row total"><span>Total</span><span id="co-total">${inr(t.total)}</span></div>`;
    }
    form.querySelectorAll('input[name=delivery]').forEach((x) => x.addEventListener('change', () => {
      form.querySelectorAll('.radio-card').forEach((l) => l.classList.toggle('on', l.querySelector('input').checked));
      paintSummary();
    }));
    form.querySelector('.radio-card').classList.add('on');
    paintSummary();
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const v = (id) => document.getElementById(id).value.trim();
      const errs = [];
      form.querySelectorAll('.field').forEach((f) => f.classList.remove('has-error'));
      const bad = (id, msg) => { errs.push(msg); document.getElementById(id).closest('.field').classList.add('has-error'); };
      if (!v('co-name')) bad('co-name', 'Enter your full name');
      if (!/^[6-9]\d{9}$/.test(v('co-phone').replace(/\s+/g, ''))) bad('co-phone', 'Enter a valid 10-digit mobile number');
      if (!v('co-address')) bad('co-address', 'Enter your address');
      if (!v('co-city')) bad('co-city', 'Enter your city');
      if (!v('co-state')) bad('co-state', 'Select a state');
      if (!/^\d{6}$/.test(v('co-pin'))) bad('co-pin', 'Enter a valid 6-digit PIN code');
      const box = document.getElementById('co-error');
      if (errs.length) { box.innerHTML = errs.map(esc).join('<br>'); box.hidden = false; return; }
      const cc = getCart();
      const t = totals(cc, express());
      const orders = store.get('kartly_orders', []);
      const id = 'KRT-' + (10001 + orders.length);
      orders.push({
        id, items: t.lines.map((l) => ({ slug: l.slug, name: l.p.name, size: l.size, color: l.color, qty: l.qty, price: l.p.price })),
        ship: { name: v('co-name'), phone: v('co-phone').replace(/\s+/g, ''), address: v('co-address'), city: v('co-city'), state: v('co-state'), pin: v('co-pin') },
        delivery: express() ? 'express' : 'standard', payment: 'cod', coupon: cc.coupon,
        subtotal: t.subtotal, discount: t.discount, deliveryFee: t.delivery, total: t.total,
      });
      store.set('kartly_orders', orders);
      setCart({ items: [], coupon: null });
      r.go('/shop/order/' + id, { replace: true });
    });
  }

  function orderPage(params) {
    const o = store.get('kartly_orders', []).find((x) => x.id === params.id);
    if (!o) return notFound();
    document.title = 'Order placed - Kartly';
    view.innerHTML = `<div class="card-box order-done">
        <h1>Order placed!</h1>
        <p>Order <b>#${esc(o.id)}</b> · ${o.delivery === 'express' ? 'Express delivery: arriving tomorrow' : 'Standard delivery: arriving in 4–6 days'}</p>
        <p>Pay <b>${inr(o.total)}</b> on delivery.</p>
        <p class="muted">Shipping to ${esc(o.ship.name)}, ${esc(o.ship.address)}, ${esc(o.ship.city)}, ${esc(o.ship.state)} ${esc(o.ship.pin)} · ${esc(o.ship.phone)}</p>
        <ul>${o.items.map((i) => `<li>${esc(i.name)}${i.size ? ' (' + esc(i.size) + ')' : ''}${i.color ? ' – ' + esc(i.color) : ''} × ${i.qty}</li>`).join('')}</ul>
        <a class="btn" href="/shop/">Continue shopping</a></div>`;
  }

  function notFound() {
    document.title = 'Not found - Kartly';
    view.innerHTML = '<div class="empty"><h1>Page not found</h1><a href="/shop/">Go to home</a></div>';
  }

  const r = Kit.router('/shop', [
    ['/', home], ['/c/:cat', category], ['/search', search], ['/p/:slug', product],
    ['/cart', cartPage], ['/checkout', checkout], ['/order/:id', orderPage],
  ], notFound);

  // quick add buttons on cards (delegated, like a React root listener)
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-action="quick-add"]');
    if (b) { e.preventDefault(); addToCart(b.dataset.slug, null, null, 1); }
  });

  // search box with autocomplete
  const form = document.getElementById('search-form');
  const input = document.getElementById('q');
  const list = document.getElementById('suggest');
  let lastSubmit = 0;
  input.addEventListener('input', Kit.debounce(() => {
    const q = input.value.trim();
    if (q.length < 2 || Date.now() - lastSubmit < 500) { list.hidden = true; return; }
    const res = searchProducts(q).slice(0, 6);
    list.innerHTML = res.map((p) => `<li role="option" class="sugg" data-slug="${p.slug}">${esc(p.name)}</li>`).join('') +
      `<li role="option" class="sugg sugg-all" data-q="${esc(q)}">See all results for “${esc(q)}”</li>`;
    list.hidden = false;
  }, 120));
  list.addEventListener('mousedown', (e) => {                 // mousedown beats the input's blur
    const li = e.target.closest('.sugg');
    if (!li) return;
    e.preventDefault();
    list.hidden = true;
    if (li.dataset.slug) r.go('/shop/p/' + li.dataset.slug);
    else r.go('/shop/search?q=' + encodeURIComponent(li.dataset.q));
  });
  input.addEventListener('blur', () => setTimeout(() => { list.hidden = true; }, 150));
  input.addEventListener('keydown', (e) => { if (e.key === 'Escape') list.hidden = true; });
  r.onChange(() => { list.hidden = true; });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    lastSubmit = Date.now();
    list.hidden = true;
    r.go('/shop/search?q=' + encodeURIComponent(q));
  });

  renderBadge();
  r.resolve();
})();
