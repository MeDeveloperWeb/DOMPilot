/* Nimbus account settings - tabs are client routes /settings/<tab>.
 * State: sessionStorage nimbus_profile, nimbus_prefs, nimbus_appearance, nimbus_security, nimbus_apps, nimbus_tokens. */
(function () {
  'use strict';
  const { store, esc, toast, modal } = Kit;
  const root = document.getElementById('root');

  const AVATARS = { Mountain: '#475569', Ocean: '#0369a1', Forest: '#15803d', Sunset: '#c2410c', Desert: '#a16207' };
  const profile = () => store.init('nimbus_profile', { displayName: 'Prakash Kumar', username: 'prakash', email: 'prakash@nimbus.test',
    bio: 'Learning web dev and ML.', location: 'Lucknow, India', website: '', avatar: 'Forest' });
  const PREF_SEED = { email_product: true, email_digest: true, email_marketing: true, email_security: true,
    push_mentions: true, push_comments: false, push_reminders: true, sms_login: false, sms_orders: false };
  const prefs = () => store.init('nimbus_prefs', PREF_SEED);
  const appearance = () => store.init('nimbus_appearance', { theme: 'System', fontSize: 'Medium', reduceMotion: false });
  const security = () => store.init('nimbus_security', { password: 'Current@123', recent: ['Spring@2026', 'Winter@2025', 'Current@123'],
    lastChanged: '3 months ago', twoFactor: false, searchable: true, onlineStatus: true });
  const APPS_SEED = [
    { name: 'GitHub', desc: 'Connected as prakash-dev · repository access', color: '#111827' },
    { name: 'Google Drive', desc: 'Connected 2 months ago · file picker', color: '#16a34a' },
    { name: 'Slack', desc: 'Workspace: lu-cs-2026 · notifications', color: '#7c3aed' },
    { name: 'Old Portfolio', desc: 'Last used 1 year ago · read profile', color: '#9ca3af' },
    { name: 'Zapier', desc: '3 zaps · read and write', color: '#ea580c' },
    { name: 'Figma', desc: 'Connected last week · embeds', color: '#db2777' },
  ];
  const apps = () => store.init('nimbus_apps', APPS_SEED);
  [profile, prefs, appearance, security, apps].forEach((f) => f());       // seed this tab
  Kit.store.init('nimbus_tokens', [{ name: 'local-dev', scope: 'Read & write', expiry: 'No expiry', created: '12 Oct 2026' }]);

  const TABS = [['profile', 'Profile'], ['notifications', 'Notifications'], ['appearance', 'Appearance'], ['security', 'Security'],
    ['apps', 'Connected apps'], ['developer', 'Developer']];
  let dirty = false;                                     // profile form has unsaved edits

  function applyTheme() {
    const a = appearance();
    document.body.classList.toggle('theme-dark', a.theme === 'Dark');
    document.body.dataset.font = a.fontSize.toLowerCase();
  }

  function shell(tab, inner) {
    const p = profile();
    root.innerHTML = `
      <header class="top"><span class="logo">Nimbus</span><span class="spacer"></span>
        <span class="who"><span class="mini-avatar" style="background:${p.avatar ? AVATARS[p.avatar] : '#9ca3af'}">${esc(p.displayName[0] || '?')}</span>${esc(p.displayName)}</span></header>
      <div class="page">
        <aside><h2>Settings</h2><nav class="tabs-nav" id="tabs-nav">${TABS.map(([k, l]) => `<a href="/settings/${k}" class="${k === tab ? 'active' : ''}"${k === tab ? ' aria-current="page"' : ''}>${l}</a>`).join('')}</nav></aside>
        <main class="panel" id="panel">${inner}</main>
      </div>`;
    document.title = TABS.find((t) => t[0] === tab)[1] + ' · Settings · Nimbus';
    // unsaved-changes guard (runs before the router's document-level click handler)
    document.getElementById('tabs-nav').addEventListener('click', (e) => {
      const a = e.target.closest('a[href]');
      if (!a || !dirty) return;
      e.preventDefault();
      e.stopPropagation();
      const m = modal({
        title: 'Discard unsaved changes?', role: 'alertdialog',
        body: '<p>You have unsaved changes on your profile. If you leave now they will be lost.</p>',
        footer: '<button type="button" class="btn" data-m="keep">Keep editing</button><button type="button" class="btn btn-danger" data-m="discard">Discard changes</button>',
      });
      m.el.querySelector('[data-m=keep]').addEventListener('click', () => m.close('keep'));
      m.el.querySelector('[data-m=discard]').addEventListener('click', () => { dirty = false; m.close('discard'); r.go(a.pathname); });
    });
    applyTheme();
    return document.getElementById('panel');
  }

  // ---------- profile ----------
  function profileTab() {
    dirty = false;
    const p = profile();
    const avatar = p.avatar
      ? `<div class="avatar" style="background:${AVATARS[p.avatar]}" role="img" aria-label="Profile photo: ${esc(p.avatar)}"></div>`
      : `<div class="avatar initials" role="img" aria-label="No profile photo">${esc((p.displayName[0] || '?').toUpperCase())}</div>`;
    shell('profile', `
      <h1>Profile</h1><p class="muted">This is how others see you on Nimbus.</p>
      <div class="avatar-wrap" id="avatar-wrap">${avatar}
        <div class="avatar-overlay"><button type="button" class="ov-btn" id="change-photo">Change photo</button>${p.avatar ? '<button type="button" class="ov-btn" id="remove-photo">Remove photo</button>' : ''}</div>
      </div>
      <form id="profile-form" class="card-box" novalidate>
        <div class="field"><label for="displayName">Display name</label><input type="text" id="displayName" value="${esc(p.displayName)}"><div class="error-text"></div></div>
        <div class="field"><label for="username">Username</label><input type="text" id="username" value="${esc(p.username)}" disabled><div class="muted small">Usernames cannot be changed.</div></div>
        <div class="field"><label for="bio">Bio</label><textarea id="bio" maxlength="160">${esc(p.bio)}</textarea><div class="muted small"><span id="bio-count">${p.bio.length}</span>/160</div></div>
        <div class="grid2"><div class="field"><label for="location">Location</label><input type="text" id="location" value="${esc(p.location)}"><div class="error-text"></div></div>
        <div class="field"><label for="website">Website</label><input type="url" id="website" value="${esc(p.website)}" placeholder="https://"><div class="error-text"></div></div></div>
        <div class="row"><button type="submit" class="btn btn-primary" id="save-profile" disabled>Save changes</button><button type="button" class="btn" id="cancel-profile">Cancel</button>
          <span class="muted small" id="save-status"></span></div>
      </form>`);
    const form = document.getElementById('profile-form');
    const save = document.getElementById('save-profile');
    form.addEventListener('input', () => {
      dirty = true;
      save.disabled = false;
      document.getElementById('bio-count').textContent = document.getElementById('bio').value.length;
      document.getElementById('save-status').textContent = 'Unsaved changes';
    });
    document.getElementById('cancel-profile').addEventListener('click', () => profileTab());
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const v = (id) => document.getElementById(id).value.trim();
      const setErr = (id, msg) => { const f = document.getElementById(id).closest('.field'); f.classList.toggle('has-error', !!msg); f.querySelector('.error-text').textContent = msg || ''; };
      let ok = true;
      if (!v('displayName')) { setErr('displayName', 'Display name cannot be empty'); ok = false; } else setErr('displayName', '');
      if (v('website') && !/^https?:\/\/[^\s.]+\.[^\s]+$/.test(v('website'))) { setErr('website', 'Enter a valid URL starting with https://'); ok = false; } else setErr('website', '');
      if (!ok) return;
      store.set('nimbus_profile', Object.assign(profile(), { displayName: v('displayName'), bio: document.getElementById('bio').value.trim(), location: v('location'), website: v('website') }));
      dirty = false;
      save.disabled = true;
      document.getElementById('save-status').textContent = 'Saved just now';
      document.querySelector('.who').lastChild.textContent = v('displayName');
      toast('Profile updated', { kind: 'success' });
    });
    document.getElementById('change-photo').addEventListener('click', () => {
      let pick = profile().avatar || null;
      const m = modal({
        title: 'Choose a profile photo',
        body: `<p class="muted">Pick one of the preset photos.</p><div class="presets">${Object.keys(AVATARS).map((k) =>
          `<button type="button" class="preset" aria-label="${k}" title="${k}" data-preset="${k}" aria-pressed="${k === pick}" style="background:${AVATARS[k]}"></button>`).join('')}</div>`,
        footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-primary" data-m="save">Save photo</button>',
      });
      m.el.querySelector('.presets').addEventListener('click', (e) => {
        const b = e.target.closest('[data-preset]');
        if (!b) return;
        pick = b.dataset.preset;
        m.el.querySelectorAll('[data-preset]').forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
      });
      m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
      m.el.querySelector('[data-m=save]').addEventListener('click', () => {
        if (!pick) return;
        store.set('nimbus_profile', Object.assign(profile(), { avatar: pick }));
        m.close('save');
        toast('Profile photo updated', { kind: 'success' });
        profileTab();
      });
    });
    const rm = document.getElementById('remove-photo');
    if (rm) rm.addEventListener('click', () => {
      const m = modal({
        title: 'Remove profile photo?', role: 'alertdialog',
        body: '<p>Your initials will be shown instead.</p>',
        footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-danger" data-m="ok">Remove</button>',
      });
      m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
      m.el.querySelector('[data-m=ok]').addEventListener('click', () => {
        store.set('nimbus_profile', Object.assign(profile(), { avatar: null }));
        m.close('ok');
        toast('Profile photo removed');
        profileTab();
      });
    });
  }

  // ---------- notifications ----------
  const PREF_GROUPS = [
    ['Email', [['email_product', 'Product updates', 'New features and improvements'], ['email_digest', 'Weekly digest', 'A summary of activity every Monday'],
      ['email_marketing', 'Marketing emails', 'Offers, events and surveys'], ['email_security', 'Security alerts', 'Always on for your safety']]],
    ['Push', [['push_mentions', 'Mentions', 'When someone @mentions you'], ['push_comments', 'Comments', 'Replies on your posts'],
      ['push_reminders', 'Reminders', 'Things you asked us to remind you about']]],
    ['SMS', [['sms_login', 'Login alerts by SMS', 'A text when someone signs in from a new device'], ['sms_orders', 'Order updates by SMS', 'Shipping and delivery texts']]],
  ];
  function notificationsTab() {
    const p = prefs();
    shell('notifications', `
      <h1>Notifications</h1><p class="muted">Choose how we contact you. Changes save automatically.</p>
      ${PREF_GROUPS.map(([g, rows]) => `<section class="card-box pref-group"><h3>${g}</h3>
        ${rows.map(([k, title, desc]) => `<div class="pref-row"><div><label for="pref-${k}" class="pref-title">${title}</label><div class="muted small">${desc}</div></div>
          <input type="checkbox" role="switch" class="switch" id="pref-${k}" data-pref="${k}"${p[k] ? ' checked' : ''}${k === 'email_security' ? ' disabled' : ''}></div>`).join('')}
      </section>`).join('')}`);
    document.getElementById('panel').addEventListener('change', (e) => {
      const k = e.target.dataset.pref;
      if (!k) return;
      store.set('nimbus_prefs', Object.assign(prefs(), { [k]: e.target.checked }));
      toast('Notification preferences saved');
    });
  }

  // ---------- appearance ----------
  function appearanceTab() {
    const a = appearance();
    shell('appearance', `
      <h1>Appearance</h1><p class="muted">Customise how Nimbus looks on this device.</p>
      <section class="card-box"><h3 id="theme-label">Theme</h3>
        <div role="radiogroup" aria-labelledby="theme-label" class="themes">${['Light', 'Dark', 'System'].map((t) =>
          `<button type="button" role="radio" class="theme-opt" data-theme="${t}" aria-checked="${a.theme === t}" tabindex="${a.theme === t ? 0 : -1}">
            <span class="preview preview-${t.toLowerCase()}"></span><span>${t}</span></button>`).join('')}</div></section>
      <section class="card-box"><div class="field"><label for="font-size">Font size</label>
        <select id="font-size">${['Small', 'Medium', 'Large'].map((s) => `<option${a.fontSize === s ? ' selected' : ''}>${s}</option>`).join('')}</select></div>
        <div class="pref-row"><div><label for="reduce-motion" class="pref-title">Reduce motion</label><div class="muted small">Turn off animations</div></div>
        <input type="checkbox" role="switch" class="switch" id="reduce-motion"${a.reduceMotion ? ' checked' : ''}></div></section>`);
    const set = (patch, msg) => { store.set('nimbus_appearance', Object.assign(appearance(), patch)); applyTheme(); toast(msg); };
    document.querySelector('.themes').addEventListener('click', (e) => {
      const b = e.target.closest('[data-theme]');
      if (!b) return;
      document.querySelectorAll('.theme-opt').forEach((x) => { const on = x === b; x.setAttribute('aria-checked', String(on)); x.tabIndex = on ? 0 : -1; });
      set({ theme: b.dataset.theme }, 'Theme set to ' + b.dataset.theme);
    });
    document.getElementById('font-size').addEventListener('change', (e) => set({ fontSize: e.target.value }, 'Font size set to ' + e.target.value));
    document.getElementById('reduce-motion').addEventListener('change', (e) => set({ reduceMotion: e.target.checked }, 'Appearance updated'));
  }

  // ---------- security ----------
  function securityTab() {
    const s = security();
    // privacy switches: Headless-UI style <button role="switch" aria-labelledby> with no text of their own
    const hswitch = (k, label, desc) => `<div class="pref-row"><div><span class="pref-title" id="lbl-${k}">${label}</span><div class="muted small">${desc}</div></div>
      <button type="button" role="switch" class="hswitch" aria-checked="${!!s[k]}" aria-labelledby="lbl-${k}" data-sec="${k}"><span class="knob"></span></button></div>`;
    shell('security', `
      <h1>Security</h1>
      <section class="card-box"><h3>Change password</h3><p class="muted small">Last changed ${esc(s.lastChanged)}</p>
        <form id="pw-form" novalidate>
          <div class="form-error" id="pw-error" hidden></div>
          <div class="field"><label for="cur-pw">Current password</label><input type="password" id="cur-pw" autocomplete="current-password"></div>
          <div class="field"><label for="new-pw">New password</label><input type="password" id="new-pw" autocomplete="new-password"></div>
          <div class="field"><label for="new-pw2">Confirm new password</label><input type="password" id="new-pw2" autocomplete="new-password"></div>
          <button type="submit" class="btn btn-primary">Update password</button>
        </form></section>
      <section class="card-box"><h3>Two-factor authentication</h3>
        <div class="pref-row"><div><label for="twofa" class="pref-title">Require a code from an authenticator app</label><div class="muted small">${s.twoFactor ? 'Enabled' : 'Not enabled'}</div></div>
        <input type="checkbox" role="switch" class="switch" id="twofa"${s.twoFactor ? ' checked' : ''}></div></section>
      <section class="card-box"><h3>Privacy</h3>${hswitch('searchable', 'Show my profile in search results', 'People can find you by name')}${hswitch('onlineStatus', 'Show when I am online', 'A green dot next to your name')}</section>
      <section class="card-box"><h3>Sessions</h3><ul class="sessions"><li>Chrome on Windows · Lucknow · <b>this device</b></li><li>Safari on iPhone · Lucknow · 2 days ago</li><li>Firefox on Linux · Delhi · 3 weeks ago</li></ul>
        <button type="button" class="btn" id="signout-all">Sign out of all other sessions</button></section>`);
    document.getElementById('pw-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const cur = document.getElementById('cur-pw').value;
      const nw = document.getElementById('new-pw').value;
      const nw2 = document.getElementById('new-pw2').value;
      const box = document.getElementById('pw-error');
      const bad = (m) => { box.textContent = m; box.hidden = false; };
      const sec = security();
      if (cur !== sec.password) return bad('Current password is incorrect.');
      if (nw.length < 8 || !/[A-Z]/.test(nw) || !/[0-9]/.test(nw) || !/[^A-Za-z0-9]/.test(nw)) return bad('Use at least 8 characters with an uppercase letter, a number and a symbol.');
      if (sec.recent.includes(nw)) return bad('You used this password recently. Choose a different one.');
      if (nw !== nw2) return bad('Passwords do not match.');
      store.set('nimbus_security', Object.assign(sec, { password: nw, recent: sec.recent.concat([nw]).slice(-3), lastChanged: 'just now' }));
      toast('Password updated', { kind: 'success' });
      securityTab();
    });
    document.getElementById('twofa').addEventListener('change', (e) => {
      if (!e.target.checked) { store.set('nimbus_security', Object.assign(security(), { twoFactor: false })); toast('Two-factor authentication turned off'); securityTab(); return; }
      e.target.checked = false;
      const m = modal({
        title: 'Set up two-factor authentication',
        body: '<p>Scan the QR code with your authenticator app, then enter the 6-digit code. <span class="muted">(Demo code: 123456)</span></p><div class="qr" aria-hidden="true"></div><div class="field"><label for="otp">6-digit code</label><input type="text" id="otp" inputmode="numeric" maxlength="6"></div><div class="error-text" id="otp-err"></div>',
        footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-primary" data-m="ok">Verify and enable</button>',
      });
      m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
      m.el.querySelector('[data-m=ok]').addEventListener('click', () => {
        if (m.el.querySelector('#otp').value.trim() !== '123456') { m.el.querySelector('#otp-err').textContent = 'That code is not valid. Try again.'; return; }
        store.set('nimbus_security', Object.assign(security(), { twoFactor: true }));
        m.close('ok');
        toast('Two-factor authentication enabled', { kind: 'success' });
        securityTab();
      });
    });
    document.querySelectorAll('[data-sec]').forEach((b) => b.addEventListener('click', () => {
      const k = b.dataset.sec;
      const on = b.getAttribute('aria-checked') !== 'true';
      b.setAttribute('aria-checked', String(on));
      store.set('nimbus_security', Object.assign(security(), { [k]: on }));
      toast('Privacy settings saved');
    }));
    document.getElementById('signout-all').addEventListener('click', () => {
      const m = modal({ title: 'Sign out of other sessions?', role: 'alertdialog', body: '<p>You will stay signed in on this device.</p>',
        footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-danger" data-m="ok">Sign out others</button>' });
      m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
      m.el.querySelector('[data-m=ok]').addEventListener('click', () => { m.close('ok'); toast('Signed out of 2 other sessions'); });
    });
  }

  // ---------- connected apps ----------
  function appsTab() {
    const list = apps();
    shell('apps', `
      <h1>Connected apps</h1><p class="muted">Apps you have allowed to use your Nimbus account.</p>
      <div class="card-box flush">${list.length ? list.map((a) => `<div class="app-row" data-app="${esc(a.name)}">
          <span class="app-logo" style="background:${a.color}" aria-hidden="true">${esc(a.name[0])}</span>
          <div class="app-info"><b>${esc(a.name)}</b><div class="muted small">${esc(a.desc)}</div></div>
          <button type="button" class="btn" data-disconnect="${esc(a.name)}">Disconnect</button></div>`).join('') : '<div class="empty">No connected apps.</div>'}</div>`);
    document.getElementById('panel').addEventListener('click', (e) => {
      const b = e.target.closest('[data-disconnect]');
      if (!b) return;
      const name = b.dataset.disconnect;
      const m = modal({
        title: 'Disconnect ' + name + '?', role: 'alertdialog',
        body: `<p>${esc(name)} will lose access to your Nimbus account. To confirm, type <b>${esc(name)}</b> below.</p>
          <input type="text" id="confirm-name" placeholder="Type ${esc(name)} to confirm" aria-label="Type the app name to confirm" autocomplete="off">`,
        footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-danger" data-m="ok" disabled>Disconnect</button>',
      });
      const ok = m.el.querySelector('[data-m=ok]');
      m.el.querySelector('#confirm-name').addEventListener('input', (ev) => { ok.disabled = ev.target.value.trim() !== name; });
      m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
      ok.addEventListener('click', () => {
        store.set('nimbus_apps', apps().filter((x) => x.name !== name));
        m.close('ok');
        toast(name + ' disconnected');
        appsTab();
      });
    });
  }

  // ---------- developer ----------
  function developerTab() {
    shell('developer', `<h1>Developer</h1><p class="muted">Build on top of Nimbus with the REST API.</p><api-tokens></api-tokens>
      <section class="card-box"><h3>Webhooks</h3><p class="muted">No webhooks configured.</p></section>`);
  }

  const r = Kit.router('/settings', [
    ['/', () => r.go('/settings/profile', { replace: true })],
    ['/profile', profileTab], ['/notifications', notificationsTab], ['/appearance', appearanceTab],
    ['/security', securityTab], ['/apps', appsTab], ['/developer', developerTab],
  ], () => r.go('/settings/profile', { replace: true }));
  r.resolve();
})();
