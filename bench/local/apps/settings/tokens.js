/* <api-tokens> - a web component with an OPEN shadow root (like a design-system widget).
 * Its buttons and inputs live inside the shadow tree, so document.querySelectorAll() cannot see them.
 * State: sessionStorage nimbus_tokens. */
(function () {
  'use strict';
  const KEY = 'nimbus_tokens';
  const SEED = [{ name: 'local-dev', scope: 'Read & write', expiry: 'No expiry', created: '12 Oct 2026' }];
  const load = () => Kit.store.init(KEY, SEED);
  const save = (t) => Kit.store.set(KEY, t);
  const fakeToken = (name) => {
    let h = 2166136261;
    for (const ch of name) { h ^= ch.charCodeAt(0); h = Math.imul(h, 16777619) >>> 0; }
    return 'nmb_' + h.toString(16).padStart(8, '0') + 'f3a9c1d7e2b4';
  };

  class ApiTokens extends HTMLElement {
    connectedCallback() {
      if (this.shadowRoot) return;
      const root = this.attachShadow({ mode: 'open' });
      root.innerHTML = `
        <style>
          :host { display: block; font: inherit; color: #1f2933; }
          section { background: #fff; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px; }
          header { display: flex; align-items: center; gap: 12px; margin-bottom: 6px; }
          h3 { margin: 0; font-size: 15px; flex: 1; }
          button { font: inherit; padding: 6px 12px; border-radius: 6px; border: 1px solid #d1d5db; background: #fff; cursor: pointer; }
          button.primary { background: #0369a1; border-color: #0369a1; color: #fff; }
          button.danger { color: #b91c1c; }
          form { display: grid; grid-template-columns: 120px 1fr; gap: 8px 12px; align-items: center; padding: 12px; background: #f8fafc; border-radius: 8px; margin: 10px 0; }
          form[hidden], .created[hidden] { display: none; }
          input, select { font: inherit; padding: 6px 8px; border: 1px solid #cbd2d9; border-radius: 6px; }
          .err { grid-column: 2; color: #b91c1c; font-size: 12px; min-height: 14px; }
          .btns { grid-column: 2; display: flex; gap: 8px; }
          .created { background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 10px; margin: 10px 0; }
          code { background: #fff; padding: 2px 6px; border-radius: 4px; border: 1px solid #d1d5db; }
          table { width: 100%; border-collapse: collapse; margin-top: 8px; }
          th, td { text-align: left; padding: 8px; border-bottom: 1px solid #edf0f3; }
          th { font-size: 12px; color: #6b7280; text-transform: uppercase; }
          .muted { color: #6b7280; }
        </style>
        <section>
          <header><h3>Personal API tokens</h3><button type="button" class="primary" id="new">Generate new token</button></header>
          <p class="muted">Tokens let scripts call the Nimbus API as you. Treat them like passwords.</p>
          <form id="form" hidden novalidate>
            <label for="name">Token name</label><input id="name" placeholder="e.g. ci-bot" autocomplete="off">
            <label for="scope">Access</label>
            <select id="scope"><option>Read only</option><option selected>Read &amp; write</option><option>Admin</option></select>
            <label for="expiry">Expires</label>
            <select id="expiry"><option>30 days</option><option selected>90 days</option><option>1 year</option><option>No expiry</option></select>
            <div class="err" id="err"></div>
            <div class="btns"><button type="submit" class="primary">Create token</button><button type="button" id="cancel">Cancel</button></div>
          </form>
          <div class="created" id="created" hidden></div>
          <table><thead><tr><th>Name</th><th>Access</th><th>Expires</th><th>Created</th><th></th></tr></thead><tbody id="rows"></tbody></table>
        </section>`;
      const $ = (s) => root.querySelector(s);
      const form = $('#form');
      $('#new').addEventListener('click', () => {
        form.hidden = false;
        $('#created').hidden = true;
        $('#name').value = '';
        $('#scope').value = 'Read & write';
        $('#expiry').value = '90 days';
        $('#err').textContent = '';
        $('#name').focus();
      });
      $('#cancel').addEventListener('click', () => { form.hidden = true; });
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        const name = $('#name').value.trim();
        const err = $('#err');
        if (!name) { err.textContent = 'Give the token a name.'; return; }
        if (!/^[a-z0-9-]+$/.test(name)) { err.textContent = 'Use lowercase letters, numbers and dashes only.'; return; }
        const all = load();
        if (all.some((t) => t.name === name)) { err.textContent = 'A token with this name already exists.'; return; }
        all.push({ name, scope: $('#scope').value, expiry: $('#expiry').value, created: '1 Dec 2026' });
        save(all);
        form.hidden = true;
        const c = $('#created');
        c.innerHTML = `Token <b>${Kit.esc(name)}</b> created: <code>${fakeToken(name)}</code> Copy it now, you will not see it again. <button type="button" id="copy">Copy</button>`;
        c.hidden = false;
        c.querySelector('#copy').addEventListener('click', () => Kit.toast('Token copied to clipboard'));
        this.paint();
        Kit.toast('API token "' + name + '" created', { kind: 'success' });
      });
      $('#rows').addEventListener('click', (e) => {
        const b = e.target.closest('[data-revoke]');
        if (!b) return;
        const name = b.dataset.revoke;
        if (b.dataset.confirm !== '1') { b.dataset.confirm = '1'; b.textContent = 'Click again to revoke'; return; }
        save(load().filter((t) => t.name !== name));
        this.paint();
        Kit.toast('Token "' + name + '" revoked');
      });
      this.paint();
    }
    paint() {
      const rows = this.shadowRoot.querySelector('#rows');
      const all = load();
      rows.innerHTML = all.length ? all.map((t) => `<tr><td><b>${Kit.esc(t.name)}</b></td><td>${Kit.esc(t.scope)}</td><td>${Kit.esc(t.expiry)}</td><td class="muted">${Kit.esc(t.created)}</td>
        <td><button type="button" class="danger" data-revoke="${Kit.esc(t.name)}">Revoke</button></td></tr>`).join('')
        : '<tr><td colspan="5" class="muted">No tokens yet.</td></tr>';
    }
  }
  customElements.define('api-tokens', ApiTokens);
})();
