// DOMPilot side panel: read the current tab -> ask the local server -> do the action -> repeat.
// The server (dompilot/server.py) decides; this file only reads pages and acts on them.

const SERVER = 'http://127.0.0.1:8765';
const MAX_ACTIONS = 10;      // per run
const MAX_ROUNDS = 20;       // requests per run (failed actions also use a round)

const $ = (id) => document.getElementById(id);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let stopRequested = false;
let controller = null;

function log(line) {
  const box = $('log');
  box.textContent += line + '\n';
  box.scrollTop = box.scrollHeight;
}

async function checkServer() {
  try {
    const res = await fetch(`${SERVER}/health`);
    const data = await res.json();
    if (!res.ok || !data.ok) throw new Error(data.error || res.status);
    $('status').textContent = `Server: connected (${data.model})`;
    $('status').className = '';
    return true;
  } catch {
    $('status').textContent = 'Server: not running. Start it: .venv\\Scripts\\python dompilot\\server.py';
    $('status').className = 'bad';
    return false;
  }
}

// ---- functions injected into the page (they run inside the tab, not here) ----

function highlightInPage(index) {
  if (globalThis.__dompilotWake) globalThis.__dompilotWake();    // video controls hide when idle (E31)
  // the element may be inside an open shadow root (E38)
  const deepQuery = (sel) => {
    let found = document.querySelector(sel);
    const stack = [document];
    while (!found && stack.length) {
      const r = stack.pop();
      for (const e of r.querySelectorAll('*')) {
        if (!e.shadowRoot) continue;
        found = e.shadowRoot.querySelector(sel);
        if (found) break;
        stack.push(e.shadowRoot);
      }
    }
    return found;
  };
  const el = deepQuery(`[data-dompilot="${index}"]`);
  if (!el) return false;
  el.scrollIntoView({ block: 'center' });
  const old = el.style.outline;
  el.style.outline = '3px solid #d93025';
  setTimeout(() => { el.style.outline = old; }, 1200);
  return true;
}

function actInPage(index, op, value, pressEnter) {
  if (globalThis.__dompilotWake) globalThis.__dompilotWake();    // video controls hide when idle (E31)
  // the element may be inside an open shadow root (E38)
  const deepQuery = (sel) => {
    let found = document.querySelector(sel);
    const stack = [document];
    while (!found && stack.length) {
      const r = stack.pop();
      for (const e of r.querySelectorAll('*')) {
        if (!e.shadowRoot) continue;
        found = e.shadowRoot.querySelector(sel);
        if (found) break;
        stack.push(e.shadowRoot);
      }
    }
    return found;
  };
  const el = deepQuery(`[data-dompilot="${index}"]`);
  if (!el) return { ok: false, error: 'element not found (the page changed)' };
  el.scrollIntoView({ block: 'center' });
  const fire = (type) => el.dispatchEvent(new Event(type, { bubbles: true }));
  if (op === 'CLICK') {
    // the events of a real click, in order, at the element's centre. el.click() sends a bare click
    // (no position, no down/up) that some widgets ignore (E31: JW Player's caption menu). A dispatched
    // click still follows links, ticks checkboxes and submits forms (tests/test_panel_click.py).
    const r = el.getBoundingClientRect();
    const o = { bubbles: true, cancelable: true, composed: true, view: window, button: 0,
                clientX: r.x + r.width / 2, clientY: r.y + r.height / 2, pointerType: 'mouse', pointerId: 1, isPrimary: true };
    el.dispatchEvent(new PointerEvent('pointerdown', o));
    el.dispatchEvent(new MouseEvent('mousedown', o));
    el.dispatchEvent(new PointerEvent('pointerup', o));
    el.dispatchEvent(new MouseEvent('mouseup', o));
    el.dispatchEvent(new MouseEvent('click', o));
  } else if (op === 'TYPE') {
    el.focus();
    if (el.isContentEditable) {
      el.textContent = value;
    } else {
      // native setter, so frameworks like React notice the change
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
      if (setter) setter.call(el, value); else el.value = value;
    }
    fire('input');
    fire('change');
    if (pressEnter) {                                   // plan language `search`: type + Enter
      const down = new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true, cancelable: true });
      el.dispatchEvent(down);
      el.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
      if (!down.defaultPrevented && el.form) el.form.requestSubmit();
    }
  } else if (op === 'SELECT') {
    const v = value.trim().toLowerCase();
    const opts = Array.from(el.options || []);
    const o = opts.find((x) => x.label.trim().toLowerCase() === v)
      || opts.find((x) => x.label.toLowerCase().includes(v))
      || opts.find((x) => x.value.toLowerCase() === v);
    if (!o) return { ok: false, error: `no option "${value}"` };
    el.value = o.value;
    fire('input');
    fire('change');
  } else {
    return { ok: false, error: `unknown op ${op}` };
  }
  return { ok: true };
}

// ---- talking to the tab ----

// Every frame is read (RESEARCH E31: video players are often another site's iframe). The server
// sees one numbered list - the page itself first, then the frames; frameOf[i] says where element i
// lives: { frameId, local } (its data-dompilot number inside that frame).
let frameOf = [];

async function collectFrames(tabId) {
  const func = () => (globalThis.__dompilotCollect ? globalThis.__dompilotCollect(0) : []);
  try {
    await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, files: ['collect.js'] });
    const res = await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, func });
    return res.sort((a, b) => (a.frameId === 0 ? -1 : b.frameId === 0 ? 1 : 0));   // page first
  } catch (e) {                                        // a frame refused: fall back to the page alone
    await chrome.scripting.executeScript({ target: { tabId }, files: ['collect.js'] });
    return await chrome.scripting.executeScript({ target: { tabId }, func });
  }
}

async function readPage(tabId) {
  const frames = await collectFrames(tabId);
  const [txt] = await chrome.scripting.executeScript({ target: { tabId },
    func: () => (document.body ? document.body.innerText : '').slice(0, 50000) });   // plan `if text`
  const tab = await chrome.tabs.get(tabId);
  const elements = [];
  frameOf = [];
  for (const f of frames) {
    (f.result || []).forEach((e, local) => {
      frameOf.push({ frameId: f.frameId || 0, local });
      elements.push({ index: elements.length, role: e.role, label: e.label, href: e.href || '', path: e.path || '',
                      dialog: !!e.dialog, modal: !!e.modal,
                      // E41: the shared element contract (collect.js): page chrome, live state, a select's options
                      chrome: !!e.chrome, state: e.state || '', options: Array.isArray(e.options) ? e.options : [] });
    });
  }
  return { url: tab.url, title: tab.title, elements, text: txt.result || '' };
}

// highlightInPage / actInPage for element `index` of the last readPage, inside its own frame
async function runOnElement(tabId, func, index, ...rest) {
  const where = frameOf[index] || { frameId: 0, local: index };
  const [res] = await chrome.scripting.executeScript({ target: { tabId, frameIds: [where.frameId] },
    func, args: [where.local, ...rest] });
  return res.result;
}

async function settle(tabId) {
  await sleep(600);                                   // let a click start its navigation
  for (let i = 0; i < 25; i++) {                      // then wait for the load to finish (<= 10 s)
    const t = await chrome.tabs.get(tabId);
    if (t.status === 'complete') break;
    await sleep(400);
  }
  await sleep(800);                                   // late JavaScript
}

let waitTimer = null;
function waiting(on) {                                 // a long planner step must not look like a hang
  clearInterval(waitTimer);
  if (!on) { $('status').textContent = 'Server: connected'; return; }
  const t0 = Date.now();
  waitTimer = setInterval(() => {
    $('status').textContent = `⏳ planner thinking… ${Math.round((Date.now() - t0) / 1000)} s`;
  }, 1000);
}

async function askServer(body, path = '/step') {
  controller = new AbortController();
  waiting(true);
  try { return await askServerNow(body, path); } finally { waiting(false); }
}

async function askServerNow(body, path) {
  const res = await fetch(`${SERVER}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal: controller.signal,
  });
  const data = await res.json();
  if (res.status === 403) throw new Error(`server refused the request: ${data.error}`);
  return data;
}

// ---- the loop ----

async function run() {
  const goal = $('goal').value.trim();
  if (!goal) return;
  if (!(await checkServer())) return;
  const mode = $('mode').value;
  const usePlanner = mode === 'step';
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) return log('no active tab');
  if (mode === 'plan') return runPlan(tab, goal);

  stopRequested = false;
  $('run').disabled = true;
  $('stop').disabled = false;
  log(`\n▶ ${usePlanner ? 'goal' : 'command'}: ${goal}\n  tab: ${tab.url}`);

  const history = [];
  const doneSteps = [];
  let feedback = null;
  let actions = 0;
  const t0 = Date.now();
  try {
    for (let round = 0; round < MAX_ROUNDS && actions < MAX_ACTIONS && !stopRequested; round++) {
      const page = await readPage(tab.id);
      const reply = await askServer({
        goal, use_planner: usePlanner, url: page.url, title: page.title, text: page.text,
        elements: page.elements, history, done_steps: doneSteps, feedback,
      });
      (reply.log || []).forEach((l) => log('  ' + l));
      if (stopRequested) break;
      if (reply.status === 'done') { log(`✔ done. ${reply.note || ''}`); break; }
      if (reply.status !== 'act') { log(`■ stopped: ${reply.note || reply.status}`); break; }

      log(`  → ${reply.what}${reply.path === 'planner' ? '  (element named by the planner)' : ''}`);
      await runOnElement(tab.id, highlightInPage, reply.index);
      await sleep(700);
      const result = await runOnElement(tab.id, actInPage, reply.index, reply.op, reply.value);
      if (!result || !result.ok) {
        feedback = `the action for "${reply.command}" failed: ${result ? result.error : 'no result'}`;
        log(`  ✖ ${feedback}`);
        if (!usePlanner) break;
        continue;
      }
      actions++;
      history.push(reply.repr);
      doneSteps.push(`${reply.command} -> ${reply.what}`);
      feedback = null;
      if (!usePlanner) { log('✔ done (one command).'); break; }
      await settle(tab.id);
    }
    if (actions >= MAX_ACTIONS) log(`■ stopped: reached ${MAX_ACTIONS} actions`);
    if (stopRequested) log('■ stopped by you');
  } catch (e) {
    if (e.name === 'AbortError') log('■ stopped by you');
    else log(`✖ error: ${e.message}`);
  } finally {
    log(`  (${actions} action${actions === 1 ? '' : 's'}, ${((Date.now() - t0) / 1000).toFixed(1)} s)`);
    $('run').disabled = false;
    $('stop').disabled = true;
    controller = null;
  }
}

// ---- plan language: the server runs the LLM's program; we do one thing per reply ----

async function runPlan(tab, goal) {
  stopRequested = false;
  $('run').disabled = true;
  $('stop').disabled = false;
  log(`
▶ plan: ${goal}
  tab: ${tab.url}`);
  const t0 = Date.now();
  let actions = 0;
  let session = null;
  try {
    let page = await readPage(tab.id);
    let reply = await askServer({ goal, url: page.url, title: page.title, elements: page.elements, text: page.text }, '/plan/start');
    while (true) {
      session = reply.session || session;
      (reply.log || []).forEach((l) => log('  ' + l));
      if (reply.status) {
        const s = reply.stats;
        const icon = { done: '✔ done', ask: '❓ needs you' }[reply.status] || '■ ' + reply.status;
        log(`${icon}: ${reply.note || ''}`);
        if (s) log(`  LLM calls ${s.llm_calls} · actions ${s.actions} (${s.fast} by DOMPilot alone, ${s.slow} picked by the LLM)`);
        break;
      }
      if (stopRequested) {
        await askServer({ session, stop: true }, '/plan/next');
        log('■ stopped by you');
        break;
      }
      let ok = true, error = null;
      if (reply.need === 'act') {
        log(`  → ${reply.what}`);
        await runOnElement(tab.id, highlightInPage, reply.index);
        await sleep(500);
        const result = await runOnElement(tab.id, actInPage, reply.index, reply.op, reply.value, !!reply.press_enter);
        ok = !!(result && result.ok);
        error = ok ? null : (result ? result.error : 'no result');
        if (ok) actions++;
        else log(`  ✖ ${error}`);
      } else if (reply.need === 'back') {
        log('  ← back');
        try { await chrome.tabs.goBack(tab.id); } catch (e) { ok = false; error = e.message; }
      }
      if (reply.need !== 'read') await settle(tab.id);   // 'read': the server's snapshot got old (E31)
      page = await readPage(tab.id);
      reply = await askServer({ session, ok, error, url: page.url, title: page.title, elements: page.elements, text: page.text }, '/plan/next');
    }
  } catch (e) {
    if (e.name === 'AbortError') log('■ stopped by you');
    else log(`✖ error: ${e.message}`);
    if (session) {                                      // end the run on the server too
      fetch(`${SERVER}/plan/next`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session, stop: true }) }).catch(() => {});
    }
  } finally {
    log(`  (${actions} action${actions === 1 ? '' : 's'}, ${((Date.now() - t0) / 1000).toFixed(1)} s)`);
    $('run').disabled = false;
    $('stop').disabled = true;
    controller = null;
  }
}

$('run').addEventListener('click', run);
$('stop').addEventListener('click', () => { stopRequested = true; if (controller) controller.abort(); });
$('clear').addEventListener('click', () => { $('log').textContent = ''; });
$('goal').addEventListener('keydown', (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) run(); });
checkServer();
