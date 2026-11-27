/* Acme Admin - an admin console SPA behind a login (client routes under /admin).
 * State: sessionStorage acme_session, acme_users, acme_orders. */
(function () {
  'use strict';
  const { store, esc, inr, toast, modal } = Kit;
  const PER_PAGE = 10;
  const root = document.getElementById('root');

  const session = () => store.get('acme_session');
  const users = () => store.init('acme_users', () => window.ACME_SEED_USERS);
  const setUsers = (u) => store.set('acme_users', u);
  const orders = () => store.init('acme_orders', () => window.ACME_SEED_ORDERS);
  const setOrders = (o) => store.set('acme_orders', o);
  users(); orders();                                    // seed on first load in this tab
  const canEdit = () => { const s = session(); return !!s && s.role !== 'Viewer'; };

  const ICON = {
    edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
    dots: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/></svg>',
  };
  const statusBadge = (s) => `<span class="badge ${({ Active: 'badge-green', Suspended: 'badge-red', Invited: 'badge-amber',
    Pending: 'badge-amber', Shipped: 'badge-blue', Delivered: 'badge-green', Refunded: 'badge-red', Cancelled: '' })[s] || ''}">${esc(s)}</span>`;
  const initials = (n) => n.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();

  // ---------- shell ----------
  function shell(active, title, inner) {
    const s = session();
    root.innerHTML = `
      <div class="layout">
        <aside class="sidebar">
          <div class="brand">Acme<span>Admin</span></div>
          <nav class="side-nav">
            <a href="/admin/dashboard" class="${active === 'dashboard' ? 'active' : ''}">Dashboard</a>
            <a href="/admin/users" class="${active === 'users' ? 'active' : ''}">Users</a>
            <a href="/admin/orders" class="${active === 'orders' ? 'active' : ''}">Orders</a>
          </nav>
          <div class="side-foot muted small">v2.14.0</div>
        </aside>
        <div class="main">
          <header class="topbar"><h1>${esc(title)}</h1><span class="spacer"></span>
            <div class="acct">
              <button type="button" class="avatar-btn" id="acct-btn" aria-label="Account menu" aria-haspopup="menu" aria-expanded="false">${esc(initials(s.name))}</button>
              <div class="acct-menu" id="acct-menu" role="menu" hidden>
                <div class="acct-who"><b>${esc(s.name)}</b><div class="muted small">${esc(s.email)} · ${esc(s.role)}</div></div>
                <button type="button" class="menu-item" role="menuitem" id="sign-out">Sign out</button>
              </div>
            </div>
          </header>
          <div class="content" id="content">${inner}</div>
        </div>
      </div>`;
    const btn = document.getElementById('acct-btn');
    const menu = document.getElementById('acct-menu');
    btn.addEventListener('click', () => { menu.hidden = !menu.hidden; btn.setAttribute('aria-expanded', String(!menu.hidden)); });
    document.getElementById('sign-out').addEventListener('click', () => {
      sessionStorage.removeItem('acme_session');
      r.go('/admin/login', { replace: true });
    });
    document.title = title + ' · Acme Admin';
    return document.getElementById('content');
  }

  function guard(fn) {
    return (params, query) => {
      if (!session()) {
        r.go('/admin/login?next=' + encodeURIComponent(location.pathname + location.search), { replace: true });
        return;
      }
      fn(params, query);
    };
  }

  // ---------- login ----------
  function login(params, query) {
    if (session()) { r.go(query.get('next') || '/admin/dashboard', { replace: true }); return; }
    document.title = 'Sign in · Acme Admin';
    root.innerHTML = `
      <div class="login-wrap">
        <form class="card-box login" id="login-form" novalidate>
          <div class="brand big">Acme<span>Admin</span></div>
          <h2>Sign in to your account</h2>
          <div class="form-error" id="login-error" hidden></div>
          <div class="field"><label for="email">Work email</label><input type="email" id="email" name="email" autocomplete="username"></div>
          <div class="field"><label for="password">Password</label>
            <div class="pw"><input type="password" id="password" name="password" autocomplete="current-password">
            <button type="button" class="icon-btn" id="pw-eye" aria-label="Show password">\u{1F441}</button></div></div>
          <div class="row"><label class="check"><input type="checkbox" id="remember"> Remember me</label><span class="spacer"></span>
            <a href="/admin/forgot">Forgot password?</a></div>
          <button type="submit" class="btn btn-primary btn-block">Sign in</button>
          <p class="muted small center">Protected area. Access is logged.</p>
        </form>
      </div>`;
    document.getElementById('pw-eye').addEventListener('click', (e) => {
      const p = document.getElementById('password');
      p.type = p.type === 'password' ? 'text' : 'password';
      e.currentTarget.setAttribute('aria-label', p.type === 'password' ? 'Show password' : 'Hide password');
    });
    document.getElementById('login-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const email = document.getElementById('email').value.trim().toLowerCase();
      const pw = document.getElementById('password').value;
      const box = document.getElementById('login-error');
      if (!email || !pw) { box.textContent = 'Enter your email and password.'; box.hidden = false; return; }
      const acct = window.ACME_ACCOUNTS.find((a) => a.email === email && a.password === pw);
      if (!acct) { box.textContent = 'Invalid email or password.'; box.hidden = false; return; }
      store.set('acme_session', { email: acct.email, name: acct.name, role: acct.role });
      const next = query.get('next');
      r.go(next && next.startsWith('/admin/') && !next.startsWith('/admin/login') ? next : '/admin/dashboard', { replace: true });
    });
  }

  function forgot() {
    document.title = 'Reset password · Acme Admin';
    root.innerHTML = `<div class="login-wrap"><div class="card-box login"><h2>Reset password</h2>
      <p class="muted">Password reset is turned off for this workspace. Ask an owner to reset it for you.</p>
      <a href="/admin/login">Back to sign in</a></div></div>`;
  }

  // ---------- dashboard ----------
  function dashboard() {
    const u = users();
    const o = orders();
    const revenue = o.filter((x) => x.status === 'Delivered' || x.status === 'Shipped').reduce((s, x) => s + x.amount, 0);
    const c = shell('dashboard', 'Dashboard', `
      <p class="muted">Welcome back, ${esc(session().name)}.</p>
      <div class="stats">
        <div class="stat card-box"><div class="muted">Total users</div><div class="num">${u.length}</div></div>
        <div class="stat card-box"><div class="muted">Active users</div><div class="num">${u.filter((x) => x.status === 'Active').length}</div></div>
        <div class="stat card-box"><div class="muted">Open orders</div><div class="num">${o.filter((x) => x.status === 'Pending').length}</div></div>
        <div class="stat card-box"><div class="muted">Revenue (Nov)</div><div class="num">${inr(revenue)}</div></div>
      </div>
      <div class="card-box"><div class="row"><h3>Recent orders</h3><span class="spacer"></span><a href="/admin/orders">View all</a></div>
        <table class="data"><thead><tr><th>Order</th><th>Customer</th><th>Amount</th><th>Status</th></tr></thead><tbody>
        ${o.slice(0, 5).map((x) => `<tr><td><a href="/admin/orders/${x.id}">${x.id}</a></td><td>${esc(x.customer)}</td><td>${inr(x.amount)}</td><td>${statusBadge(x.status)}</td></tr>`).join('')}
        </tbody></table></div>`);
    return c;
  }

  // ---------- users ----------
  const TEAM_ITEMS = [{ value: '', label: 'All teams' }].concat(window.ACME_TEAMS.map((t) => ({ value: t.toLowerCase(), label: t })));
  const STATUS_ITEMS = [{ value: '', label: 'Any status' }, { value: 'active', label: 'Active' }, { value: 'suspended', label: 'Suspended' }, { value: 'invited', label: 'Invited' }];

  function usersPage(params, query) {
    const f = { q: query.get('q') || '', team: query.get('team') || '', status: query.get('status') || '', page: Math.max(1, Number(query.get('page')) || 1) };
    const c = shell('users', 'Users', `
      <div class="toolbar">
        <input type="search" id="user-search" placeholder="Search by name or email" value="${esc(f.q)}" aria-label="Search users">
        <div id="team-dd"></div><div id="status-dd"></div>
        <span class="spacer"></span>
        ${canEdit() ? '<button type="button" class="btn btn-primary" id="invite-btn">+ Invite user</button>' : ''}
      </div>
      <div class="card-box flush"><table class="data" id="users-table"><thead><tr>
        <th class="w-check"><input type="checkbox" aria-label="Select all rows" id="sel-all"></th><th>Name</th><th>Team</th><th>Role</th><th>Status</th><th>Last active</th><th class="w-actions"><span class="sr-only">Actions</span></th>
      </tr></thead><tbody id="users-body"></tbody></table>
      <div class="table-foot"><span class="muted" id="page-info"></span><span class="spacer"></span><div class="pagination" id="pager"></div></div></div>`);
    function url(nf) {
      const p = new URLSearchParams();
      if (nf.q) p.set('q', nf.q);
      if (nf.team) p.set('team', nf.team);
      if (nf.status) p.set('status', nf.status);
      if (nf.page > 1) p.set('page', String(nf.page));
      const s = p.toString();
      return '/admin/users' + (s ? '?' + s : '');
    }
    function update(nf, replace) {
      Object.assign(f, nf);
      history[replace ? 'replaceState' : 'pushState']({}, '', url(f));
      paint();
    }
    function filtered() {
      const q = f.q.trim().toLowerCase();
      return users().filter((u) => (!q || u.name.toLowerCase().includes(q) || u.email.includes(q)) &&
        (!f.team || u.team.toLowerCase() === f.team) && (!f.status || u.status.toLowerCase() === f.status))
        .sort((a, b) => a.name.localeCompare(b.name));
    }
    function paint() {
      const list = filtered();
      const pages = Math.max(1, Math.ceil(list.length / PER_PAGE));
      if (f.page > pages) f.page = pages;
      const slice = list.slice((f.page - 1) * PER_PAGE, f.page * PER_PAGE);
      const ro = !canEdit();
      document.getElementById('users-body').innerHTML = slice.length ? slice.map((u) => `
        <tr data-id="${u.id}">
          <td><input type="checkbox" aria-label="Select row"></td>
          <td><div class="user-cell"><span class="avatar">${esc(initials(u.name))}</span><div><a href="/admin/users/${u.id}" class="user-link">${esc(u.name)}</a><div class="muted small">${esc(u.email)}</div></div></div></td>
          <td>${esc(u.team)}</td><td>${esc(u.role)}</td><td>${statusBadge(u.status)}</td><td class="muted">${esc(u.lastActive)}</td>
          <td class="actions">
            <button type="button" class="icon-btn" aria-label="Edit" title="${ro ? 'You do not have permission' : 'Edit user'}" data-act="edit"${ro ? ' disabled' : ''}>${ICON.edit}</button>
            <button type="button" class="icon-btn danger" aria-label="Delete" title="${ro ? 'You do not have permission' : 'Delete user'}" data-act="delete"${ro ? ' disabled' : ''}>${ICON.trash}</button>
          </td></tr>`).join('') : '<tr><td colspan="7" class="empty">No users match these filters.</td></tr>';
      const from = list.length ? (f.page - 1) * PER_PAGE + 1 : 0;
      document.getElementById('page-info').textContent = `Showing ${from}–${Math.min(f.page * PER_PAGE, list.length)} of ${list.length} users`;
      let pager = `<button type="button" class="icon-btn" aria-label="Previous page" data-page="${f.page - 1}"${f.page <= 1 ? ' disabled' : ''}>‹</button>`;
      for (let i = 1; i <= pages; i++) pager += `<button type="button" class="page-btn${i === f.page ? ' current' : ''}" data-page="${i}"${i === f.page ? ' aria-current="page"' : ''}>${i}</button>`;
      pager += `<button type="button" class="icon-btn" aria-label="Next page" data-page="${f.page + 1}"${f.page >= pages ? ' disabled' : ''}>›</button>`;
      document.getElementById('pager').innerHTML = pager;
    }
    Kit.dropdown(document.getElementById('team-dd'), { label: 'Team', name: 'team', items: TEAM_ITEMS, value: f.team, onChange: (v) => update({ team: v, page: 1 }) });
    Kit.dropdown(document.getElementById('status-dd'), { label: 'Status', name: 'status', items: STATUS_ITEMS, value: f.status, onChange: (v) => update({ status: v, page: 1 }) });
    document.getElementById('user-search').addEventListener('input', Kit.debounce((e) => update({ q: e.target.value, page: 1 }, true), 200));
    document.getElementById('pager').addEventListener('click', (e) => {
      const b = e.target.closest('[data-page]');
      if (b && !b.disabled) update({ page: Number(b.dataset.page) });
    });
    document.getElementById('sel-all').addEventListener('change', (e) => {
      document.querySelectorAll('#users-body input[type=checkbox]').forEach((x) => { x.checked = e.target.checked; });
    });
    document.getElementById('users-body').addEventListener('click', (e) => {
      const b = e.target.closest('[data-act]');
      if (!b) return;
      const id = b.closest('tr').dataset.id;
      if (b.dataset.act === 'edit') editUser(id, paint);
      if (b.dataset.act === 'delete') deleteUser(id, paint);
    });
    const inv = document.getElementById('invite-btn');
    if (inv) inv.addEventListener('click', () => inviteUser(paint));
    paint();
  }

  function editUser(id, after) {
    const u = users().find((x) => x.id === id);
    if (!u) return;
    const opt = (list, cur) => list.map((x) => `<option${x === cur ? ' selected' : ''}>${esc(x)}</option>`).join('');
    const m = modal({
      title: 'Edit user',
      body: `<div class="form-error" id="edit-error" hidden></div>
        <div class="field"><label for="edit-name">Full name</label><input type="text" id="edit-name" value="${esc(u.name)}"></div>
        <div class="field"><label for="edit-email">Email</label><input type="email" id="edit-email" value="${esc(u.email)}"></div>
        <div class="grid2"><div class="field"><label for="edit-team">Team</label><select id="edit-team">${opt(window.ACME_TEAMS, u.team)}</select></div>
        <div class="field"><label for="edit-role">Role</label><select id="edit-role">${opt(window.ACME_ROLES, u.role)}</select></div></div>
        <div class="row"><input type="checkbox" class="switch" id="edit-active"${u.status === 'Active' ? ' checked' : ''}${u.status === 'Invited' ? ' disabled' : ''}>
          <label for="edit-active">Account active</label>${u.status === 'Invited' ? '<span class="muted small">(pending invitation)</span>' : ''}</div>`,
      footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-primary" data-m="save">Save changes</button>',
    });
    m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
    m.el.querySelector('[data-m=save]').addEventListener('click', () => {
      const name = m.el.querySelector('#edit-name').value.trim();
      const email = m.el.querySelector('#edit-email').value.trim().toLowerCase();
      const err = m.el.querySelector('#edit-error');
      if (!name) { err.textContent = 'Name is required.'; err.hidden = false; return; }
      if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(email)) { err.textContent = 'Enter a valid email address.'; err.hidden = false; return; }
      const all = users();
      const x = all.find((y) => y.id === id);
      x.name = name; x.email = email;
      x.team = m.el.querySelector('#edit-team').value;
      x.role = m.el.querySelector('#edit-role').value;
      if (x.status !== 'Invited') x.status = m.el.querySelector('#edit-active').checked ? 'Active' : 'Suspended';
      setUsers(all);
      m.close('save');
      toast('Changes saved for ' + name, { kind: 'success' });
      after();
    });
  }

  function deleteUser(id, after) {
    const u = users().find((x) => x.id === id);
    if (!u) return;
    const m = modal({
      title: 'Delete user?', role: 'alertdialog',
      body: `<p><b>${esc(u.name)}</b> (${esc(u.email)}) will lose access immediately. This can’t be undone.</p>`,
      footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-danger" data-m="ok">Delete user</button>',
    });
    m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
    m.el.querySelector('[data-m=ok]').addEventListener('click', () => {
      setUsers(users().filter((x) => x.id !== id));
      m.close('ok');
      toast('User deleted: ' + u.name);
      after();
    });
  }

  function inviteUser(after) {
    const m = modal({
      title: 'Invite a new user',
      body: `<div class="form-error" id="inv-error" hidden></div>
        <div class="field"><label for="inv-name">Full name</label><input type="text" id="inv-name"></div>
        <div class="field"><label for="inv-email">Email address</label><input type="email" id="inv-email" placeholder="name@acme.test"></div>
        <div class="grid2"><div class="field"><label for="inv-role">Role</label><select id="inv-role"><option value="">Choose a role</option>${window.ACME_ROLES.map((x) => `<option>${x}</option>`).join('')}</select></div>
        <div class="field"><span class="label">Team</span><div id="inv-team"></div></div></div>
        <p class="muted small">They will get an email with a link to set their password.</p>`,
      footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-primary" data-m="send">Send invite</button>',
    });
    const teamDd = Kit.dropdown(m.el.querySelector('#inv-team'), {
      label: 'Team', name: 'invite-team', optionTag: 'button',
      items: [{ value: '', label: 'Select team' }].concat(window.ACME_TEAMS.map((t) => ({ value: t, label: t }))), value: '',
    });
    m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
    m.el.querySelector('[data-m=send]').addEventListener('click', () => {
      const name = m.el.querySelector('#inv-name').value.trim();
      const email = m.el.querySelector('#inv-email').value.trim().toLowerCase();
      const role = m.el.querySelector('#inv-role').value;
      const team = teamDd.value;
      const err = m.el.querySelector('#inv-error');
      const bad = (t) => { err.textContent = t; err.hidden = false; };
      if (!name) return bad('Enter the person’s name.');
      if (!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/.test(email)) return bad('Enter a valid email address.');
      if (users().some((x) => x.email === email)) return bad('A user with this email already exists.');
      if (!role) return bad('Choose a role.');
      if (!team) return bad('Choose a team.');
      const all = users();
      const max = all.reduce((mx, x) => Math.max(mx, Number(x.id.slice(2))), 100);
      all.push({ id: 'u-' + (max + 1), name, email, team, role, status: 'Invited', lastActive: 'Never', joined: 'Dec 2026' });
      setUsers(all);
      m.close('send');
      toast('Invitation sent to ' + email, { kind: 'success' });
      after();
    });
  }

  function userDetail(params) {
    const u = users().find((x) => x.id === params.id);
    if (!u) {
      shell('users', 'User not found', '<div class="empty card-box">This user does not exist or was deleted. <a href="/admin/users">Back to users</a></div>');
      return;
    }
    const c = shell('users', u.name, `
      <a href="/admin/users" class="back">← All users</a>
      <div class="card-box profile">
        <div class="user-cell"><span class="avatar big">${esc(initials(u.name))}</span><div><h2>${esc(u.name)}</h2><div class="muted">${esc(u.email)}</div></div>
          <span class="spacer"></span>${canEdit() ? '<button type="button" class="btn" id="p-edit">Edit user</button><button type="button" class="btn btn-danger" id="p-del">Delete user</button>' : ''}</div>
        <dl class="kv"><dt>User ID</dt><dd>${esc(u.id)}</dd><dt>Team</dt><dd>${esc(u.team)}</dd><dt>Role</dt><dd>${esc(u.role)}</dd>
          <dt>Status</dt><dd>${statusBadge(u.status)}</dd><dt>Joined</dt><dd>${esc(u.joined)}</dd><dt>Last active</dt><dd>${esc(u.lastActive)}</dd></dl>
      </div>
      <div class="card-box"><h3>Recent activity</h3><ul class="muted"><li>Signed in from Chrome on Windows</li><li>Updated profile picture</li><li>Joined team ${esc(u.team)}</li></ul></div>`);
    const e = document.getElementById('p-edit');
    if (e) e.addEventListener('click', () => editUser(u.id, () => userDetail(params)));
    const d = document.getElementById('p-del');
    if (d) d.addEventListener('click', () => deleteUser(u.id, () => r.go('/admin/users')));
    return c;
  }

  // ---------- orders ----------
  const TABS = ['All', 'Pending', 'Shipped', 'Delivered', 'Refunded'];
  function ordersPage(params, query) {
    const f = { tab: TABS.includes(query.get('status')) ? query.get('status') : 'All', q: query.get('q') || '', page: Math.max(1, Number(query.get('page')) || 1) };
    shell('orders', 'Orders', `
      <div class="tabs" role="tablist">${TABS.map((t) => `<button type="button" role="tab" class="tab" data-tab="${t}" aria-selected="${t === f.tab}">${t}</button>`).join('')}</div>
      <div class="toolbar"><input type="search" id="order-search" placeholder="Search by order ID or customer" value="${esc(f.q)}" aria-label="Search orders"></div>
      <div class="card-box flush"><table class="data"><thead><tr><th>Order</th><th>Date</th><th>Customer</th><th>Item</th><th>Amount</th><th>Status</th><th class="w-actions"><span class="sr-only">Actions</span></th></tr></thead>
      <tbody id="orders-body"></tbody></table>
      <div class="table-foot"><span class="muted" id="o-info"></span><span class="spacer"></span><div class="pagination" id="o-pager"></div></div></div>`);
    function push(replace) {
      const p = new URLSearchParams();
      if (f.tab !== 'All') p.set('status', f.tab);
      if (f.q) p.set('q', f.q);
      if (f.page > 1) p.set('page', String(f.page));
      history[replace ? 'replaceState' : 'pushState']({}, '', '/admin/orders' + (p.toString() ? '?' + p : ''));
    }
    function paint() {
      const q = f.q.trim().toLowerCase();
      const list = orders().filter((o) => (f.tab === 'All' || o.status === f.tab) && (!q || o.id.toLowerCase().includes(q) || o.customer.toLowerCase().includes(q)));
      const pages = Math.max(1, Math.ceil(list.length / PER_PAGE));
      if (f.page > pages) f.page = pages;
      const slice = list.slice((f.page - 1) * PER_PAGE, f.page * PER_PAGE);
      document.getElementById('orders-body').innerHTML = slice.length ? slice.map((o) => `
        <tr data-id="${o.id}"><td><a href="/admin/orders/${o.id}">${o.id}</a></td><td class="muted">${esc(o.date)}</td><td>${esc(o.customer)}</td>
          <td>${esc(o.item)}${o.qty > 1 ? ' × ' + o.qty : ''}</td><td>${inr(o.amount)}</td><td>${statusBadge(o.status)}</td>
          <td class="actions kebab"><button type="button" class="icon-btn" aria-label="More actions" aria-haspopup="menu" data-kebab="${o.id}">${ICON.dots}</button></td></tr>`).join('')
        : '<tr><td colspan="7" class="empty">No orders found.</td></tr>';
      document.getElementById('o-info').textContent = list.length ? `Showing ${(f.page - 1) * PER_PAGE + 1}–${Math.min(f.page * PER_PAGE, list.length)} of ${list.length} orders` : '0 orders';
      let pager = `<button type="button" class="icon-btn" aria-label="Previous page" data-page="${f.page - 1}"${f.page <= 1 ? ' disabled' : ''}>‹</button>`;
      for (let i = 1; i <= pages; i++) pager += `<button type="button" class="page-btn${i === f.page ? ' current' : ''}" data-page="${i}"${i === f.page ? ' aria-current="page"' : ''}>${i}</button>`;
      pager += `<button type="button" class="icon-btn" aria-label="Next page" data-page="${f.page + 1}"${f.page >= pages ? ' disabled' : ''}>›</button>`;
      document.getElementById('o-pager').innerHTML = pager;
    }
    document.querySelector('.tabs').addEventListener('click', (e) => {
      const t = e.target.closest('[data-tab]');
      if (!t) return;
      f.tab = t.dataset.tab; f.page = 1;
      document.querySelectorAll('.tab').forEach((x) => x.setAttribute('aria-selected', String(x === t)));
      push(); paint();
    });
    document.getElementById('order-search').addEventListener('input', Kit.debounce((e) => { f.q = e.target.value; f.page = 1; push(true); paint(); }, 200));
    document.getElementById('o-pager').addEventListener('click', (e) => {
      const b = e.target.closest('[data-page]');
      if (b && !b.disabled) { f.page = Number(b.dataset.page); push(); paint(); }
    });
    document.getElementById('orders-body').addEventListener('click', (e) => {
      const k = e.target.closest('[data-kebab]');
      if (k) { e.stopPropagation(); openKebab(k, k.dataset.kebab, paint); }
    });
    paint();
  }

  // a Radix-style dropdown menu: role=menu with role=menuitem divs (roving focus, tabindex -1)
  function openKebab(anchor, id, after) {
    document.querySelectorAll('.kebab-menu').forEach((x) => x.remove());
    const o = orders().find((x) => x.id === id);
    const canRefund = canEdit() && (o.status === 'Shipped' || o.status === 'Delivered');
    const items = [['view', 'View details', true], ['ship', 'Mark as shipped', canEdit() && o.status === 'Pending'],
      ['refund', 'Issue refund', canRefund], ['cancel', 'Cancel order', canEdit() && o.status === 'Pending']];
    const menu = document.createElement('div');
    menu.className = 'kebab-menu';
    menu.setAttribute('role', 'menu');
    menu.innerHTML = items.map(([k, label, on]) => `<div role="menuitem" tabindex="-1" class="menu-item${on ? '' : ' disabled'}" data-mi="${k}" aria-disabled="${!on}">${label}</div>`).join('');
    anchor.parentElement.appendChild(menu);
    const close = () => { menu.remove(); document.removeEventListener('mousedown', outside); };
    const outside = (e) => { if (!menu.contains(e.target) && e.target !== anchor) close(); };
    setTimeout(() => document.addEventListener('mousedown', outside), 0);
    menu.addEventListener('click', (e) => {
      const it = e.target.closest('[data-mi]');
      if (!it || it.classList.contains('disabled')) return;
      close();
      if (it.dataset.mi === 'view') r.go('/admin/orders/' + id);
      if (it.dataset.mi === 'refund') refundOrder(id, after);
      if (it.dataset.mi === 'ship') { setStatus(id, 'Shipped'); toast(id + ' marked as shipped'); after(); }
      if (it.dataset.mi === 'cancel') { setStatus(id, 'Cancelled'); toast(id + ' cancelled'); after(); }
    });
  }
  function setStatus(id, s) { const all = orders(); all.find((x) => x.id === id).status = s; setOrders(all); }

  function refundOrder(id, after) {
    const o = orders().find((x) => x.id === id);
    const m = modal({
      title: 'Refund ' + id,
      body: `<p class="muted">${esc(o.customer)} · ${esc(o.item)} · paid ${inr(o.amount)}</p>
        <div class="form-error" id="rf-error" hidden></div>
        <div class="field"><label for="rf-amount">Refund amount (₹)</label><input type="number" id="rf-amount" value="${o.amount}" min="1" max="${o.amount}"></div>
        <div class="field"><label for="rf-reason">Reason</label><select id="rf-reason"><option value="">Select a reason</option>${window.ACME_REFUND_REASONS.map((x) => `<option>${x}</option>`).join('')}</select></div>
        <div class="field"><label for="rf-note">Note to customer (optional)</label><textarea id="rf-note"></textarea></div>`,
      footer: '<button type="button" class="btn" data-m="cancel">Cancel</button><button type="button" class="btn btn-danger" data-m="ok">Confirm refund</button>',
    });
    m.el.querySelector('[data-m=cancel]').addEventListener('click', () => m.close('cancel'));
    m.el.querySelector('[data-m=ok]').addEventListener('click', () => {
      const amount = Number(m.el.querySelector('#rf-amount').value);
      const reason = m.el.querySelector('#rf-reason').value;
      const err = m.el.querySelector('#rf-error');
      if (!amount || amount < 1 || amount > o.amount) { err.textContent = 'Refund amount must be between ₹1 and ' + inr(o.amount) + '.'; err.hidden = false; return; }
      if (!reason) { err.textContent = 'Select a reason for the refund.'; err.hidden = false; return; }
      const all = orders();
      const x = all.find((y) => y.id === id);
      x.status = 'Refunded';
      x.refund = { amount, reason, note: m.el.querySelector('#rf-note').value.trim() };
      setOrders(all);
      m.close('ok');
      toast('Refund of ' + inr(amount) + ' issued for ' + id, { kind: 'success' });
      after();
    });
  }

  function orderDetail(params) {
    const o = orders().find((x) => x.id === params.id);
    if (!o) { shell('orders', 'Order not found', '<div class="empty card-box">No such order. <a href="/admin/orders">Back to orders</a></div>'); return; }
    const canRefund = canEdit() && (o.status === 'Shipped' || o.status === 'Delivered');
    shell('orders', 'Order ' + o.id, `
      <a href="/admin/orders" class="back">← All orders</a>
      <div class="card-box profile">
        <div class="row"><h2>${o.id}</h2>${statusBadge(o.status)}<span class="spacer"></span>
          ${canEdit() && o.status === 'Pending' ? '<button type="button" class="btn" id="od-ship">Mark as shipped</button>' : ''}
          ${canRefund ? '<button type="button" class="btn btn-danger" id="od-refund">Issue refund</button>' : ''}</div>
        <dl class="kv"><dt>Customer</dt><dd>${esc(o.customer)}</dd><dt>Date</dt><dd>${esc(o.date)}</dd><dt>Item</dt><dd>${esc(o.item)} × ${o.qty}</dd>
          <dt>Amount</dt><dd>${inr(o.amount)}</dd>${o.refund ? `<dt>Refund</dt><dd>${inr(o.refund.amount)} · ${esc(o.refund.reason)}</dd>` : ''}</dl>
      </div>`);
    const rf = document.getElementById('od-refund');
    if (rf) rf.addEventListener('click', () => refundOrder(o.id, () => orderDetail(params)));
    const sh = document.getElementById('od-ship');
    if (sh) sh.addEventListener('click', () => { setStatus(o.id, 'Shipped'); toast(o.id + ' marked as shipped'); orderDetail(params); });
  }

  function notFound() {
    if (!session()) { r.go('/admin/login', { replace: true }); return; }
    shell('dashboard', 'Page not found', '<div class="empty card-box">This page does not exist. <a href="/admin/dashboard">Go to dashboard</a></div>');
  }

  const r = Kit.router('/admin', [
    ['/', () => r.go(session() ? '/admin/dashboard' : '/admin/login', { replace: true })],
    ['/login', login], ['/forgot', forgot],
    ['/dashboard', guard(dashboard)], ['/users', guard(usersPage)], ['/users/:id', guard(userDetail)],
    ['/orders', guard(ordersPage)], ['/orders/:id', guard(orderDetail)],
  ], notFound);
  r.resolve();
})();
