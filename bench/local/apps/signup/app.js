/* Joinly - a 4-step signup wizard (client routes /signup/account|profile|plan|review|welcome).
 * State: sessionStorage joinly_draft (in progress), joinly_account (created account, no password kept). */
(function () {
  'use strict';
  const { store, esc, toast } = Kit;
  const root = document.getElementById('root');
  const TAKEN = ['prakash@test.dev', 'riya@test.dev', 'admin@test.dev', 'test@test.dev', 'hello@test.dev'];
  const COUNTRIES = ['Afghanistan', 'Argentina', 'Australia', 'Austria', 'Bangladesh', 'Belgium', 'Bhutan', 'Brazil', 'Canada',
    'Chile', 'China', 'Denmark', 'Dominica', 'Dominican Republic', 'Egypt', 'Finland', 'France', 'Germany', 'Ghana', 'Greece',
    'India', 'Indonesia', 'Ireland', 'Italy', 'Japan', 'Kenya', 'Malaysia', 'Maldives', 'Mexico', 'Nepal', 'Netherlands',
    'New Zealand', 'Niger', 'Nigeria', 'Norway', 'Pakistan', 'Portugal', 'Singapore', 'South Africa', 'Spain', 'Sri Lanka',
    'Sweden', 'Switzerland', 'Thailand', 'United Arab Emirates', 'United Kingdom', 'United States', 'Vietnam'];
  const PERSONAS = ['Student', 'Working professional', 'Freelancer', 'Hobbyist'];
  const PLANS = [
    { id: 'Free', monthly: 0, yearly: 0, blurb: '1 project · community support' },
    { id: 'Pro', monthly: 499, yearly: 4790, blurb: '10 projects · email support · custom domain' },
    { id: 'Team', monthly: 1299, yearly: 12470, blurb: 'Unlimited projects · 5 seats · priority support' },
  ];
  const STEPS = [['account', 'Account'], ['profile', 'Profile'], ['plan', 'Plan'], ['review', 'Review']];

  const draft = () => store.get('joinly_draft', {});
  const saveDraft = (patch) => store.set('joinly_draft', Object.assign(draft(), patch));

  function frame(step, inner) {
    const d = draft();
    const done = { account: !!d.accountDone, profile: !!d.profileDone, plan: !!d.planDone, review: false };
    const idx = STEPS.findIndex((s) => s[0] === step);
    root.innerHTML = `
      <header class="top"><span class="logo">joinly</span><span class="spacer"></span><span class="muted">Already have an account? <a href="/signup/signin">Sign in</a></span></header>
      <main class="wizard">
        <ol class="stepper">${STEPS.map(([k, label], i) => `<li class="${k === step ? 'current' : done[k] ? 'done' : ''}">
          ${done[k] && k !== step ? `<a href="/signup/${k}">${i + 1}. ${label}</a>` : `<span>${i + 1}. ${label}</span>`}</li>`).join('')}</ol>
        <div class="card-box step-card"><div class="muted small">Step ${idx + 1} of 4</div>${inner}</div>
      </main>`;
    document.title = STEPS[idx][1] + ' · Create your Joinly account';
  }
  const fieldErr = (id, msg) => {
    const f = document.getElementById(id).closest('.field');
    f.classList.toggle('has-error', !!msg);
    f.querySelector('.error-text').textContent = msg || '';
  };

  function firstIncomplete() {
    const d = draft();
    if (!d.accountDone) return 'account';
    if (!d.profileDone) return 'profile';
    if (!d.planDone) return 'plan';
    return 'review';
  }
  function guard(step, fn) {
    return () => {
      const order = STEPS.map((s) => s[0]);
      const need = firstIncomplete();
      if (order.indexOf(step) > order.indexOf(need)) { r.go('/signup/' + need, { replace: true }); return; }
      fn();
    };
  }

  // ---------- step 1 ----------
  function account() {
    const d = draft();
    frame('account', `
      <h1>Create your account</h1>
      <form id="f-account" novalidate>
        <div class="field"><label for="su-email">Email address</label><input type="email" id="su-email" value="${esc(d.email || '')}" autocomplete="email"><div class="error-text"></div></div>
        <div class="field"><label for="su-password">Password</label>
          <div class="pw"><input type="password" id="su-password" value="${esc(d.password || '')}" autocomplete="new-password">
          <button type="button" class="icon-btn eye" aria-label="Show password" data-eye="su-password">\u{1F441}</button></div>
          <div class="muted small">At least 8 characters with an uppercase letter, a number and a symbol.</div><div class="error-text"></div></div>
        <div class="field"><label for="su-confirm">Confirm password</label><input type="password" id="su-confirm" value="${esc(d.password || '')}" autocomplete="new-password"><div class="error-text"></div></div>
        <div class="actions"><span class="spacer"></span><button type="submit" class="btn btn-primary" id="continue">Continue</button></div>
      </form>`);
    document.querySelector('[data-eye]').addEventListener('click', (e) => {
      const p = document.getElementById('su-password');
      p.type = p.type === 'password' ? 'text' : 'password';
      e.currentTarget.setAttribute('aria-label', p.type === 'password' ? 'Show password' : 'Hide password');
    });
    const form = document.getElementById('f-account');
    let busy = false;
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      if (busy) return;
      const email = document.getElementById('su-email').value.trim().toLowerCase();
      const pw = document.getElementById('su-password').value;
      const cf = document.getElementById('su-confirm').value;
      let ok = true;
      if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(email)) { fieldErr('su-email', 'Enter a valid email address'); ok = false; } else fieldErr('su-email', '');
      if (pw.length < 8 || !/[A-Z]/.test(pw) || !/[0-9]/.test(pw) || !/[^A-Za-z0-9]/.test(pw)) {
        fieldErr('su-password', 'Password must be at least 8 characters and include an uppercase letter, a number and a symbol'); ok = false;
      } else fieldErr('su-password', '');
      if (cf !== pw) { fieldErr('su-confirm', 'Passwords do not match'); ok = false; } else fieldErr('su-confirm', '');
      if (!ok) return;
      busy = true;
      const btn = document.getElementById('continue');
      btn.innerHTML = '<span class="spinner"></span> Checking…';
      setTimeout(() => {                                   // "server" check for an existing account
        busy = false;
        btn.textContent = 'Continue';
        if (TAKEN.includes(email)) { fieldErr('su-email', 'An account with this email already exists. Try signing in instead.'); return; }
        saveDraft({ email, password: pw, accountDone: true });
        r.go('/signup/profile');
      }, 400);
    });
  }

  // ---------- step 2 ----------
  function profile() {
    const d = draft();
    frame('profile', `
      <h1>Tell us about you</h1>
      <form id="f-profile" novalidate>
        <div class="field"><label for="su-name">Full name</label><input type="text" id="su-name" value="${esc(d.name || '')}" autocomplete="name"><div class="error-text"></div></div>
        <div class="field combo"><label for="su-country">Country</label>
          <input type="text" id="su-country" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="country-list" placeholder="Start typing a country" value="${esc(d.country || '')}" autocomplete="off">
          <ul id="country-list" class="combo-list" role="listbox" hidden></ul><div class="error-text"></div></div>
        <div class="field" id="persona-field"><span class="label">What describes you best?</span>
          <div class="radios">${PERSONAS.map((p) => { const id = 'persona-' + Kit.slugify(p); return `<label for="${id}"><input type="radio" name="persona" id="${id}" value="${esc(p)}"${d.persona === p ? ' checked' : ''}> ${esc(p)}</label>`; }).join('')}</div>
          <input type="hidden" id="persona-anchor"><div class="error-text"></div></div>
        <div class="actions"><a class="btn" href="/signup/account">Back</a><span class="spacer"></span><button type="submit" class="btn btn-primary">Continue</button></div>
      </form>`);
    const input = document.getElementById('su-country');
    const list = document.getElementById('country-list');
    let chosen = d.country && COUNTRIES.includes(d.country) ? d.country : null;
    let active = 0;
    let matches = [];
    function show() {
      const q = input.value.trim().toLowerCase();
      matches = q ? COUNTRIES.filter((c) => c.toLowerCase().startsWith(q)).concat(COUNTRIES.filter((c) => !c.toLowerCase().startsWith(q) && c.toLowerCase().includes(q))) : COUNTRIES.slice();
      matches = matches.slice(0, 8);
      active = 0;
      list.innerHTML = matches.length ? matches.map((c, i) => `<li role="option" class="combo-opt${i === 0 ? ' active' : ''}" data-c="${esc(c)}" aria-selected="${i === 0}">${esc(c)}</li>`).join('')
        : '<li class="combo-empty muted">No countries found</li>';
      list.hidden = false;
      input.setAttribute('aria-expanded', 'true');
    }
    function pick(c) { chosen = c; input.value = c; list.hidden = true; input.setAttribute('aria-expanded', 'false'); fieldErr('su-country', ''); }
    input.addEventListener('focus', show);
    input.addEventListener('input', () => { chosen = null; show(); });
    input.addEventListener('keydown', (e) => {
      if (list.hidden) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        active = (active + (e.key === 'ArrowDown' ? 1 : -1) + matches.length) % Math.max(1, matches.length);
        list.querySelectorAll('.combo-opt').forEach((li, i) => { li.classList.toggle('active', i === active); li.setAttribute('aria-selected', String(i === active)); });
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (matches[active]) pick(matches[active]);
      } else if (e.key === 'Escape') { list.hidden = true; }
    });
    list.addEventListener('mousedown', (e) => {
      const li = e.target.closest('.combo-opt');
      if (li) { e.preventDefault(); pick(li.dataset.c); }
    });
    input.addEventListener('blur', () => {
      setTimeout(() => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); }, 120);
      const exact = COUNTRIES.find((c) => c.toLowerCase() === input.value.trim().toLowerCase());
      if (exact) pick(exact);                       // "select on blur" for an exact match
    });
    document.getElementById('f-profile').addEventListener('submit', (e) => {
      e.preventDefault();
      const name = document.getElementById('su-name').value.trim();
      if (!chosen) {                                 // typed but never blurred / picked
        const exact = COUNTRIES.find((c) => c.toLowerCase() === input.value.trim().toLowerCase());
        if (exact) chosen = exact;
      }
      const persona = (document.querySelector('input[name=persona]:checked') || {}).value;
      let ok = true;
      if (!name) { fieldErr('su-name', 'Enter your full name'); ok = false; } else fieldErr('su-name', '');
      if (!chosen) { fieldErr('su-country', 'Select a country from the list'); ok = false; } else fieldErr('su-country', '');
      const pf = document.getElementById('persona-field');
      pf.classList.toggle('has-error', !persona);
      pf.querySelector('.error-text').textContent = persona ? '' : 'Tell us what describes you best';
      if (!persona) ok = false;
      if (!ok) return;
      saveDraft({ name, country: chosen, persona, profileDone: true });
      r.go('/signup/plan');
    });
  }

  // ---------- step 3 ----------
  function plan() {
    const d = draft();
    let billing = d.billing || 'monthly';
    let chosen = d.plan || null;
    frame('plan', `
      <h1>Choose your plan</h1>
      <div class="billing" role="group" aria-label="Billing cycle">
        <button type="button" class="seg" data-billing="monthly">Monthly</button>
        <button type="button" class="seg" data-billing="yearly">Yearly (save 20%)</button>
      </div>
      <div class="plans" id="plans"></div>
      <div class="error-text" id="plan-error"></div>
      <div class="actions"><a class="btn" href="/signup/profile">Back</a><span class="spacer"></span><button type="button" class="btn btn-primary" id="plan-continue">Continue</button></div>`);
    function paint() {
      document.querySelectorAll('[data-billing]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.billing === billing)));
      document.getElementById('plans').innerHTML = PLANS.map((p) => {
        const price = billing === 'yearly' ? p.yearly : p.monthly;
        return `<button type="button" class="plan-card" data-plan="${p.id}" aria-pressed="${chosen === p.id}">
          <span class="plan-name">${p.id}</span>
          <span class="plan-price">${Kit.inr(price)}<span class="muted"> / ${billing === 'yearly' ? 'year' : 'month'}</span></span>
          <span class="muted small">${p.blurb}</span></button>`;
      }).join('');
    }
    paint();
    document.querySelector('.billing').addEventListener('click', (e) => {
      const b = e.target.closest('[data-billing]');
      if (b) { billing = b.dataset.billing; paint(); }
    });
    document.getElementById('plans').addEventListener('click', (e) => {
      const c = e.target.closest('[data-plan]');
      if (c) { chosen = c.dataset.plan; document.getElementById('plan-error').textContent = ''; paint(); }
    });
    document.getElementById('plan-continue').addEventListener('click', () => {
      if (!chosen) { document.getElementById('plan-error').textContent = 'Choose a plan to continue'; return; }
      saveDraft({ plan: chosen, billing: chosen === 'Free' ? null : billing, planDone: true });
      r.go('/signup/review');
    });
  }

  // ---------- step 4 ----------
  function review() {
    const d = draft();
    const planText = d.plan + (d.billing ? ' (' + d.billing + ')' : '');
    frame('review', `
      <h1>Review and create</h1>
      <dl class="review">
        <dt>Email</dt><dd>${esc(d.email)} <a href="/signup/account">Edit</a></dd>
        <dt>Name</dt><dd>${esc(d.name)} <a href="/signup/profile">Edit</a></dd>
        <dt>Country</dt><dd>${esc(d.country)} <a href="/signup/profile">Edit</a></dd>
        <dt>About you</dt><dd>${esc(d.persona)} <a href="/signup/profile">Edit</a></dd>
        <dt>Plan</dt><dd>${esc(planText)} <a href="/signup/plan">Edit</a></dd>
      </dl>
      <label class="check"><input type="checkbox" id="su-news" checked> Send me product news and tips</label>
      <label class="check"><input type="checkbox" id="su-terms"> I agree to the <a href="/signup/terms" target="_blank">Terms of Service</a> and Privacy Policy</label>
      <div class="error-text" id="terms-error"></div>
      <div class="actions"><a class="btn" href="/signup/plan">Back</a><span class="spacer"></span><button type="button" class="btn btn-primary" id="create">Create account</button></div>`);
    document.getElementById('create').addEventListener('click', (e) => {
      if (!document.getElementById('su-terms').checked) {
        document.getElementById('terms-error').textContent = 'You must accept the Terms of Service to continue';
        return;
      }
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner"></span> Creating account…';
      setTimeout(() => {
        const dd = draft();
        store.set('joinly_account', { email: dd.email, name: dd.name, country: dd.country, persona: dd.persona, plan: dd.plan,
          billing: dd.billing, pwLen: (dd.password || '').length, newsletter: document.getElementById('su-news').checked });
        sessionStorage.removeItem('joinly_draft');
        r.go('/signup/welcome', { replace: true });
      }, 600);
    });
  }

  function welcome() {
    const a = store.get('joinly_account');
    if (!a) { r.go('/signup/account', { replace: true }); return; }
    document.title = 'Welcome to Joinly';
    root.innerHTML = `<header class="top"><span class="logo">joinly</span></header>
      <main class="wizard"><div class="card-box step-card center">
        <h1>Welcome aboard, ${esc(a.name.split(' ')[0])}!</h1>
        <p>Your ${esc(a.plan)} plan${a.billing ? ' (billed ' + esc(a.billing) + ')' : ''} is active.</p>
        <p class="muted">We sent a confirmation link to ${esc(a.email)}.</p>
        <a class="btn btn-primary" href="/signup/account">Go to dashboard</a></div></main>`;
    toast('Account created', { kind: 'success' });
  }

  function simple(title, text) {
    return () => {
      document.title = title + ' · Joinly';
      root.innerHTML = `<header class="top"><span class="logo">joinly</span></header><main class="wizard"><div class="card-box step-card"><h1>${title}</h1><p class="muted">${text}</p><a href="/signup/account">Back to sign up</a></div></main>`;
    };
  }

  const r = Kit.router('/signup', [
    ['/', () => r.go('/signup/' + firstIncomplete(), { replace: true })],
    ['/account', account], ['/profile', guard('profile', profile)], ['/plan', guard('plan', plan)],
    ['/review', guard('review', review)], ['/welcome', welcome],
    ['/signin', simple('Sign in', 'Sign in is not part of this demo.')],
    ['/terms', simple('Terms of Service', 'Be nice. Do not abuse the service.')],
  ], () => r.go('/signup/account', { replace: true }));
  r.resolve();
})();
