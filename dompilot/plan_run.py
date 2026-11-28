r"""
Phase 8: run a task with the plan language. The LLM writes a short program once; DOMPilot
does the actions; the LLM is asked again only on `report`, `do` (first time) or when
DOMPilot is unsure. Spec: docs/plan-language.md.

    .venv\Scripts\python dompilot\plan_run.py books.toscrape.com "open the first three books in the Poetry category" --show
    .venv\Scripts\python dompilot\plan_run.py <url> <goal> --program my_plan.txt     (skip the LLM's first call)

Only on practice sites / logged out unless you mean every click. Irreversible-looking actions
(buy, pay, delete, send, ...) stop the run unless --allow-irreversible.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extractor import _JS_COLLECT, normalize_url, safe_extract                # noqa: E402
from plan_lang import COMMIT, CREATE, FRESH_S, LANGUAGE, RISKY, Interpreter, StepFailed   # noqa: E402
from runtime import DEFAULT_CKPT, UA, Runtime                            # noqa: E402

# LANGUAGE (the statements the planner may use) lives in plan_lang, next to the parser

SYSTEM = f"""You are the planner of a fast web agent. You do not click. You write a short program in
the language below; a small, fast executor model runs it on the page.

{LANGUAGE}

Rules:
- Use only the statements above. No other code, no comments needed.
- Write the WHOLE task in this one program, all the way to done - also the steps on pages you have
  not seen yet. Name their elements by the words you expect there (open "Death Note", open "Episode 5",
  click "Add to cart"); for "the first / next result" use open next result. Every call to you costs
  seconds, and the point of this agent is that you plan once.
- Do NOT use report to look at a page first. If a line cannot be done on the page, you are called back
  automatically with that page and fix just that line - so guessing costs nothing when it works.
  report only when the next steps cannot even be guessed without reading the page (rare).
- Do exactly what the goal asks, no more: "search for X" ends after the search; open a result only
  when the goal says so.
- Use `if found` only for things that may or may not be there (a cookie banner, a pop-up, "already logged
  in"). A step that must happen - the button in a confirm dialog, Next / Continue, Save - is a plain line: a
  wrong guess there is fixed for you, but inside `if found` a wrong guess is silently skipped.
- For ANY dropdown (also ones that are not real <select> menus) write select "<option>" from "<dropdown label>".
- For checkboxes, radio buttons and switches write check "<label>" / uncheck "<label>", never click: they act only
  when the control is not in that state yet, so the program works whatever the page starts with.
- open is for links and buttons that go somewhere (a product, a page); a filter checkbox is check "<label>".
- Use loops instead of repeating lines. Use open next / click next to go through results.
- One-time steps (create a playlist or list, log in, open a menu once) go BEFORE the loop. A do inside
  a loop must be the same small step every round (e.g. do "save this video to playlist X"), because
  its expansion is reused each round.
- Use do "<sub-goal>" for a small multi-step goal on a page you have not seen; it is expanded once and reused.
- If the user must act (sign in, captcha, a choice only they can make), use ask "..."; never use
  report for that - report only shows the page to you.
- End with done "<summary>" when the goal will be complete.
- To verify the outcome, do not end with report:
  use if text "<words you expect to see>": done "..." else: report "...".
Reply with the program text only, in the "program" field."""
# the done rule has a line of its own: if_text=False drops the verify lines, and the done rule used to share
# one with them (review of E36: the default prompt had no "End with done"; MCP run_test passes only on done)

SCHEMA = {"type": "object", "properties": {"program": {"type": "string"}}, "required": ["program"]}


class ClaudePlanner:
    """The LLM side, through the Claude Code CLI (`claude -p`, the user's login)."""

    def __init__(self, model: str = "haiku", near: bool = True, next_result: bool = True, if_text: bool = False):
        self.model = model
        # feature switches drop a statement from the prompt (baselines for RESEARCH E19 / E21)
        drop = ([] if near else ["near", "the copy closest to the anchor"]) + \
               ([] if next_result else ["next result", "no name needed"]) + \
               ([] if if_text else ["if text", "message, a result) - use it", "To verify the outcome"])
        self.system = "\n".join(line for line in SYSTEM.splitlines() if not any(d in line for d in drop))
        self.exe = shutil.which("claude")
        if self.exe is None:
            raise SystemExit("`claude` CLI not found on PATH")

    def _ask(self, prompt: str) -> str:
        cmd = [self.exe, "-p", "--model", self.model, "--tools", "", "--setting-sources", "local",
               "--strict-mcp-config", "--no-session-persistence", "--output-format", "json",
               "--system-prompt", self.system, "--json-schema", json.dumps(SCHEMA)]
        out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=180)
        data = json.loads(out.stdout)
        if data.get("is_error") or not data.get("structured_output"):
            raise RuntimeError(f"planner error: {data.get('result')}")
        return data["structured_output"]["program"]

    @staticmethod
    def _done(log) -> str:
        return "\n".join(f"- {x}" for x in log[-15:]) or "nothing yet"

    def write(self, goal, log, page, error="", known=""):
        # known = memory.SiteMemory.context(): pages of this site seen before and programs that worked here
        # (RESEARCH E33) - names the planner can trust instead of guessing
        mem = (f"\n\nWhat DOMPilot already learned on this site (exact element labels; adapt a program that "
               f"worked for a similar goal):\n{known}") if known else ""
        return self._ask(f"Goal: {goal}\n\n{page}{mem}\n\nWrite the program for this goal."
                         + (f"\n\nNote: {error}" if error else ""))

    def report(self, goal, log, message, program, page, error=""):
        return self._ask(f"Goal: {goal}\n\nThe program so far:\n{program}\n\nIt reported: {message}\n\n"
                         f"What happened so far:\n{self._done(log)}\n\nCurrent {page}\n\n"
                         "Write the next lines; they run right after the report. End with done \"...\" "
                         "when the goal will be complete." + (f"\n\nNote: {error}" if error else ""))

    def patch(self, goal, log, program, failing, error, page, tried=""):
        # E36 (audit x8): this used to say "You may also use report or done" - patches then answered with
        # report to see a page they already had (one more call each). done stays.
        # E41 (cross/patch-history): tried = the lines already written for this step that failed, with their errors;
        # without them the planner wrote the same failed lines again until the run was "stuck"
        tried = (f"\n\nAlready tried for this step (all failed) - do not write these again:\n{tried}"
                 if tried else "")
        return self._ask(f"Goal: {goal}\n\nThe program (-> marks the line that failed):\n{program}\n\n"
                         f"Failed line: {failing}\nWhy: {error}{tried}\n\nWhat happened so far:\n{self._done(log)}\n\n"
                         f"Current {page}\n\nWrite ONLY the replacement for the failed line (usually 1 line). "
                         "Lines before it already ran - do NOT repeat them; lines after it will still run. "
                         "Usually: a clearer description with the exact label from the list, "
                         "click \"<label>\" near \"<anchor>\" when several elements share the label, or "
                         "pick <number> \"...\" for the element you mean. If the goal is already complete, "
                         "write done \"...\". You already see the current page above, so do not use report.")

    def expand(self, goal, log, subgoal, page, error=""):
        return self._ask(f"Overall goal: {goal}\n\nSub-goal to expand: {subgoal}\n\nCurrent {page}\n\n"
                         "Write plain lines (search/click/open/type/select/check/uncheck/go back, loops allowed; no do, "
                         "report or pick) that achieve this sub-goal on this site. They will be reused on "
                         "similar pages, so describe elements by their visible labels, not by specific item names."
                         + (f"\n\nNote: {error}" if error else ""))


# E45 re-review (R1): -> {id, closer}. anchor = a text, or {id} of the anchor element (`near` an element: page order
# chose the copy). hidden: the label's hidden copies are stamped (data-dompilot-hx="e", _JS_HIDDEN_MARK) - closer =
# one of them shares a DEEPER ancestor with the anchor than the copy chosen: the anchor's own row hides a copy, so
# the shown one is another row's (row 2, slid under the mouse after row 1 was deleted, showed the only "Delete").
# A copy its hover did not show (data-dompilot-hfix, _hover_box: hidden for good, a mobile-only twin) does not count.
_JS_NEAREST = r"""([anchor, ids, hidden]) => {
  const norm = (s) => (s || '').toLowerCase().replace(/\s+/g, ' ').trim();
  const anchorId = anchor && typeof anchor === 'object' ? String(anchor.id) : null;
  const want = anchorId === null ? norm(anchor) : '';
  const shown = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
                          return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none'; };
  // E39 (review #7, #23): the page in rendered order with its open shadow roots - a host's shadow tree where the host
  // sits, light children where its <slot>s show them (web-component cards: slotted title, shadow-DOM "Add to cart")
  const nodes = [], done = new Set(), stack = document.body ? [document.body] : [];
  const push = (kids) => { for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]); };
  while (stack.length) {
    const n = stack.pop();
    if (done.has(n)) continue;
    done.add(n);
    nodes.push(n);
    if (n.nodeType !== 1) continue;
    push(n.childNodes);
    if (n.shadowRoot) push(n.shadowRoot.childNodes);
    else if (n.tagName === 'SLOT' && n.assignedNodes) push(n.assignedNodes());
  }
  const host = (n) => n.parentNode && n.parentNode.host;                       // the top of a shadow tree
  const up = (n) => n.assignedSlot || n.parentElement || host(n) || null;      // the parent on screen
  const byId = new Map();
  for (const n of nodes)
    if (n.nodeType === 1 && n.hasAttribute('data-dompilot') && !byId.has(n.getAttribute('data-dompilot')))
      byId.set(n.getAttribute('data-dompilot'), n);
  // where the text is: text nodes first (fast); a name split over tags ("<b>Red</b> Lamp") -> smallest element
  let anchors = anchorId === null ? [] : [byId.get(anchorId)].filter(Boolean);
  for (const n of (anchorId === null ? nodes : [])) {
    if (anchors.length >= 20) break;
    const p = n.nodeType === 3 && (n.parentElement || host(n));
    if (p && norm(n.textContent).includes(want) && shown(p)) anchors.push(p);
  }
  // E41 re-review (ti-hovers): the text must be SHOWN there - textContent also holds hidden text (card 2's caption,
  // display:none until hovered, made card 2 the anchor of card 1's shown copy); innerText leaves it out
  if (!anchors.length && anchorId === null) {
    const els = nodes.filter((e) => e.nodeType === 1 && e !== document.body && !['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(e.tagName)
      && norm(e.textContent).includes(want) && shown(e) && norm(e.innerText ?? e.textContent).includes(want));
    els.sort((a, b) => a.textContent.length - b.textContent.length);
    anchors = els.slice(0, 5);
  }
  if (!anchors.length) return null;
  const depth = (el) => { let d = 0; for (let n = el; n; n = up(n)) d++; return d; };
  const centre = (el) => { const r = el.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; };
  const chains = anchors.map((a) => { const s = new Set(); for (let n = a; n; n = up(n)) s.add(n); return s; });
  let best = null;
  for (const id of ids) {
    const c = byId.get(String(id));
    if (!c) continue;
    for (const [k, a] of anchors.entries()) {
      let lca = c; while (lca && !chains[k].has(lca)) lca = up(lca);         // deepest shared ancestor, across shadow roots
      const [x1, y1] = centre(a), [x2, y2] = centre(c);
      const score = [lca ? depth(lca) : 0, -Math.hypot(x1 - x2, y1 - y2)];
      if (!best || score[0] > best.score[0] || (score[0] === best.score[0] && score[1] > best.score[1])) best = { id, score };
    }
  }
  let closer = false;
  if (best && hidden)
    for (const h of nodes) {
      if (closer) break;
      if (h.nodeType !== 1 || h.getAttribute('data-dompilot-hx') !== 'e' || h.hasAttribute('data-dompilot-hfix')) continue;
      for (const chain of chains) {
        let lca = h; while (lca && !chain.has(lca)) lca = up(lca);
        if (lca && depth(lca) > best.score[0]) { closer = true; break; }
      }
    }
  return { id: best ? best.id : null, closer };
}"""


# E45 re-review (integration finding 2): `near` an anchor that IS an element - measured from that element (its
# data-dompilot stamp), not from a search for its text ("iPhone 15" is also inside card 1's "iPhone 15 Pro", "Sam" inside
# "Samantha"). The candidate sharing the deepest ancestor with the anchor element (its card / row), across open shadow
# roots and slots; two candidates equally deep (a flat list, a tie) -> null: the page does not say.
_JS_NEAREST_ELEMENT = r"""([aid, ids]) => {
  const nodes = [], done = new Set(), stack = document.body ? [document.body] : [];
  const push = (kids) => { for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]); };
  while (stack.length) {
    const n = stack.pop();
    if (done.has(n)) continue;
    done.add(n);
    nodes.push(n);
    push(n.children);
    if (n.shadowRoot) push(n.shadowRoot.children);
    else if (n.tagName === 'SLOT' && n.assignedElements) push(n.assignedElements());
  }
  const host = (n) => n.parentNode && n.parentNode.host;
  const up = (n) => n.assignedSlot || n.parentElement || host(n) || null;
  const byId = new Map();
  for (const n of nodes)
    if (n.hasAttribute('data-dompilot') && !byId.has(n.getAttribute('data-dompilot')))
      byId.set(n.getAttribute('data-dompilot'), n);
  const a = byId.get(String(aid));
  if (!a) return null;
  const chain = new Set();
  for (let n = a; n; n = up(n)) chain.add(n);
  const depth = (el) => { let d = 0; for (let n = el; n; n = up(n)) d++; return d; };
  let best = null, tie = false;
  for (const id of ids) {
    const c = byId.get(String(id));
    if (!c) return null;                                   // a candidate is gone: no answer
    let lca = c; while (lca && !chain.has(lca)) lca = up(lca);
    const d = lca ? depth(lca) : 0;
    if (!best || d > best.d) { best = { id, d }; tie = false; }
    else if (d === best.d) tie = true;
  }
  return best && !tie ? best.id : null;
}"""


# E45 re-review: `check X near "<text>"` when the text is not an element - which box is in that text's row must be
# certain (a wrong box before "Delete selected" deletes another user). The places showing the text EXACTLY ("Sam", not
# "Samantha" or "sam@x.test"), else every place containing it; each place's candidate is the one sharing its deepest
# ancestor (a tie -> no answer), and all places must agree. Otherwise null: the planner picks.
_JS_NEAREST_SURE = r"""([anchor, ids]) => {
  const norm = (s) => (s || '').toLowerCase().replace(/\s+/g, ' ').trim();
  const want = norm(anchor);
  if (!want) return null;
  const shown = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
                          return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const nodes = [], done = new Set(), stack = document.body ? [document.body] : [];
  const push = (kids) => { for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]); };
  while (stack.length) {
    const n = stack.pop();
    if (done.has(n)) continue;
    done.add(n);
    nodes.push(n);
    if (n.nodeType !== 1) continue;
    push(n.childNodes);
    if (n.shadowRoot) push(n.shadowRoot.childNodes);
    else if (n.tagName === 'SLOT' && n.assignedNodes) push(n.assignedNodes());
  }
  const host = (n) => n.parentNode && n.parentNode.host;
  const up = (n) => n.assignedSlot || n.parentElement || host(n) || null;
  const byId = new Map();
  for (const n of nodes)
    if (n.nodeType === 1 && n.hasAttribute('data-dompilot') && !byId.has(n.getAttribute('data-dompilot')))
      byId.set(n.getAttribute('data-dompilot'), n);
  const places = (same) => {
    const out = [];
    for (const n of nodes) {
      const p = n.nodeType === 3 && (n.parentElement || host(n));
      if (p && same(norm(n.textContent)) && shown(p)) out.push(p);
    }
    if (out.length) return out;
    const els = nodes.filter((e) => e.nodeType === 1 && e !== document.body && !['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(e.tagName)
      && shown(e) && same(norm(e.innerText ?? e.textContent)));
    return els.filter((e) => !els.some((o) => o !== e && e.contains(o)));     // the smallest: "<b>Red</b> Lamp"
  };
  let anchors = places((t) => t === want);
  if (!anchors.length) anchors = places((t) => t.includes(want));
  if (!anchors.length || anchors.length > 50) return null;
  const depth = (el) => { let d = 0; for (let n = el; n; n = up(n)) d++; return d; };
  let pick = null;
  for (const a of anchors) {
    const chain = new Set();
    for (let n = a; n; n = up(n)) chain.add(n);
    let best = null, tie = false;
    for (const id of ids) {
      const c = byId.get(String(id));
      if (!c) continue;
      let lca = c; while (lca && !chain.has(lca)) lca = up(lca);
      const d = lca ? depth(lca) : 0;
      if (!best || d > best.d) { best = { id, d }; tie = false; }
      else if (d === best.d) tie = true;
    }
    if (!best || tie || (pick !== null && pick !== best.id)) return null;
    pick = best.id;
  }
  return pick;
}"""


# E45 (integration finding 1): stamp the hidden copies of a label (data-dompilot-hx), found and named by the collector
# itself - its SELECTOR (role=switch / checkbox / radio too) and label() (an icon-only link's code name, "edit user")
_JS_HIDDEN_MARK = _JS_COLLECT.replace("(start) => {", "(text) => {", 1).replace(
    "return globalThis.__dompilotCollect(start || 0);", "return globalThis.__dompilotCollect(0, { copies: text });")

# E41 (ti-hovers): the hover boxes of hidden copies of one label. Stamps each box data-dompilot-hc=k and its hidden copy
# data-dompilot-hh=k; texts[k] = the box's text without the copy's own (captions hidden until hover count: "name: user2");
# pick = with an anchor text: the box holding it as words (the smallest), else the box closest on screen to it. With an
# anchor all copies count (up to 500, then capped = true and no closest-box guess); without one the first 20.
# E45: the copies are the ones _JS_HIDDEN_MARK stamped just before (exact names, else partial ones); holding = the boxes
# that hold the anchor as words (also with a single box: reveal hovers a lone copy only when its box holds the anchor).
_JS_HOVER_COPIES = r"""([text, near]) => {
  const norm = (s) => (s || '').toLowerCase().replace(/\s+/g, ' ').trim();
  const t = norm(text), want = norm(near);
  if (!t) return null;
  const nodes = [], done = new Set(), roots = [document], stack = document.body ? [document.body] : [];
  const push = (kids) => { for (let i = kids.length - 1; i >= 0; i--) stack.push(kids[i]); };
  while (stack.length) {
    const n = stack.pop();
    if (done.has(n)) continue;
    done.add(n);
    nodes.push(n);
    push(n.children);
    if (n.shadowRoot) { roots.push(n.shadowRoot); push(n.shadowRoot.children); }
    else if (n.tagName === 'SLOT' && n.assignedElements) push(n.assignedElements());
  }
  for (const r of roots)
    for (const e of r.querySelectorAll('[data-dompilot-hc], [data-dompilot-hh]')) {
      e.removeAttribute('data-dompilot-hc'); e.removeAttribute('data-dompilot-hh'); }
  const up = (n) => n.assignedSlot || n.parentElement || (n.parentNode && n.parentNode.host) || null;
  const shown = (el) => { const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0') return false;
    const r = el.getBoundingClientRect(); return r.width > 1 && r.height > 1; };
  const exact = [], part = [];
  for (const el of nodes) {
    const k = el.getAttribute('data-dompilot-hx');
    if (k === 'e') exact.push(el); else if (k === 'p') part.push(el);
  }
  // re-review of E41: with an anchor every copy is a candidate (cut at 20, "Person 23" hovered a box of the first 20)
  const boxes = [], items = [], cap = want ? 500 : 20;
  let capped = false;
  for (const el of (exact.length ? exact : part)) {
    let a = up(el);
    while (a && a !== document.body && !shown(a)) a = up(a);
    if (!a || a === document.body || boxes.includes(a)) continue;
    if (boxes.length >= cap) { capped = true; break; }
    boxes.push(a); items.push(el);
  }
  const flat = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const textOf = (el) => {                               // its text nodes apart ("name: user2" + "View profile")
    const out = [], w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let c = w.nextNode(); c; c = w.nextNode()) if (c.parentElement && !/^(SCRIPT|STYLE)$/.test(c.parentElement.tagName)) out.push(c.textContent);
    return flat(out.join(' ')); };
  const boxText = boxes.map((b) => textOf(b));
  const texts = boxes.map((b, k) => { const own = textOf(items[k]);
    return flat(own ? boxText[k].replace(own, ' ') : boxText[k]).slice(0, 60); });
  boxes.forEach((b, k) => { b.setAttribute('data-dompilot-hc', String(k)); items[k].setAttribute('data-dompilot-hh', String(k)); });
  let pick = null, holding = [], lone = '';
  if (want && boxes.length) {
    const esc = want.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const rx = new RegExp('(^|[^\\p{L}\\p{N}])' + esc + '($|[^\\p{L}\\p{N}])', 'u');
    holding = boxes.map((b, k) => [k, norm(boxText[k])]).filter(([, s]) => rx.test(s));
    if (boxes.length === 1) {
      // E45 re-review (R3): one copy. A copy hidden by opacity / visibility keeps its layout, so its tight wrapper is
      // shown and is the box (.actions div, its own <td>). Up from the box to the first element that holds the anchor
      // (the box itself when it does): "ok" = the copy is in no other row of a list there (a card's title and its
      // actions, a <tr>'s cells), "row" = it is (row 1's copy is not near row 2's name), "arow" = every place of the
      // anchor there is in a list row without the copy ("Recently viewed: Blue Lamp" beside Red Lamp's card, a list's
      // bulk "Delete" over its rows), "absent" = none holds it
      const holds = (n) => rx.test(norm(textOf(n)));
      const rowish = (n) => n.matches('tr, li, article, [role="row"], [role="listitem"], [role="article"]');
      const cell = (n) => n.matches('td, th, [role="cell"], [role="gridcell"], [role="columnheader"], [role="rowheader"]');
      const kin = (x, s) => x.tagName === s.tagName && (x.getAttribute('role') || '') === (s.getAttribute('role') || '')
        && (rowish(x) || (!cell(x) && (x.getAttribute('class') || '') === (s.getAttribute('class') || '')));
      const kinned = (x) => [...(x.parentNode ? x.parentNode.children : [])].some((s) => s !== x && kin(x, s));
      const mine = new Set();                            // the copy and the elements it is in
      for (let x = items[0]; x; x = up(x)) mine.add(x);
      const path = [];
      let a = boxes[0];
      while (a && a !== document.body && !holds(a)) { path.push(a); a = up(a); }
      // where the anchor text is in that element, each place: inside a row of a list (below it) the copy is not in
      const inRow = (s) => { for (let x = s; x && x !== a; x = up(x))
        if (rowish(x) && !mine.has(x) && kinned(x)) return true; return false; };
      const spots = [];
      if (a && holds(a)) {
        const tw = document.createTreeWalker(a, NodeFilter.SHOW_TEXT);
        for (let c = tw.nextNode(); c && spots.length < 20; c = tw.nextNode())
          if (c.parentElement && rx.test(norm(c.textContent))) spots.push(c.parentElement);
      }
      if (!a || !holds(a)) lone = 'absent';
      else if (path.some((x) => rowish(x) && kinned(x)) || (path.length && kinned(path[path.length - 1]))) lone = 'row';
      else lone = spots.length && spots.every(inRow) ? 'arow' : 'ok';
    }
    // (one box: no choice to make here - reveal reads `holding`)
    if (boxes.length > 1 && holding.length) pick = [...holding].sort((x, y) => x[1].length - y[1].length)[0][0];
    else if (boxes.length > 1 && !capped) {             // (capped: a box left out may be closer - no guess)
      const rects = [];                                  // where the anchor text is on screen (its own text box)
      for (const n of nodes) {
        if (rects.length >= 20) break;
        for (const c of n.childNodes)
          if (c.nodeType === 3 && rx.test(norm(c.textContent)) && shown(n)) {
            const rg = document.createRange(); rg.selectNodeContents(c); rects.push(rg.getBoundingClientRect()); break; }
      }
      if (!rects.length)
        for (const n of nodes.filter((e) => shown(e) && rx.test(norm(e.textContent)))
                             .sort((a, b) => a.textContent.length - b.textContent.length).slice(0, 5))
          rects.push(n.getBoundingClientRect());
      let best = Infinity;
      boxes.forEach((b, k) => { const r = b.getBoundingClientRect();
        for (const a of rects) {
          const dx = Math.max(0, a.left - r.right, r.left - a.right), dy = Math.max(0, a.top - r.bottom, r.top - a.bottom);
          const d = Math.hypot(dx, dy);
          if (d < best) { best = d; pick = k; }
        } });
    }
  }
  return { n: boxes.length, texts, pick, capped, holding: holding.map(([k]) => k), lone };
}"""
_JS_SHOWN = """(e) => { const s = getComputedStyle(e), r = e.getBoundingClientRect();
  return s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0' && r.width > 1 && r.height > 1; }"""

# E41: before a click, mark whether the click event reaches the element itself (an ad's capture listener or overlay eats
# it). E45 (integration finding 9): and watch what the press does besides - a control that acts on pointerdown /
# mousedown / pointerup has acted although no click arrived (Add to cart counted twice, Play paused again). From the
# press on (the first pointerdown / mousedown: what hovering changed before it does not count), any DOM change in the
# element's document and shadow roots, other than DOMPilot's own stamps, or a video / audio that started or stopped,
# is "changed". window.__dompilotPress.changed() -> true / false, null when the watch ended (20 s) before the check.
# E45 re-review: what is not the control acting is no change - (R2) attribute changes while focus moves (Angular
# Material's FocusMonitor adds cdk-focused at mousedown, a field typed into checks itself on blur), focus / hover /
# ripple STATE classes of the element and its ancestors ("cdk-focused", "Mui-focusVisible"; not "focus-mode"), ripple
# and ink nodes added INSIDE the element (MUI TouchRipple: text-less, laid over it) and their animation - a ripple-
# named element elsewhere ("btn waves-effect" enabled, "MuiSkeleton-wave" rows) is the control acting; (R4) the
# document and EVERY open shadow root are watched (x-btn's pointerup counted in x-status's shadow root). changed()
# -> {changed, pre}: pre = addresses of this frame's fetch / XHR calls that started BEFORE the first pointerdown (a
# prefetch on mouseenter): those are no call of the press (plan_run drops them from the calls it saw).
_JS_WATCH_PRESS = r"""(e) => {
  e.__dompilotClicked = false;
  e.addEventListener('click', () => { e.__dompilotClicked = true; }, { once: true, capture: true });
  const w = window;
  if (w.__dompilotPress) w.__dompilotPress.stop();
  const roots = [document], had = new Set(roots);
  for (let r = e.getRootNode(); r && r !== document && r.host && !had.has(r); r = r.host.getRootNode()) {
    had.add(r); roots.push(r); }
  for (let i = 0; i < roots.length && roots.length < 3000; i++)
    for (const x of roots[i].querySelectorAll('*'))
      if (x.shadowRoot && !had.has(x.shadowRoot)) { had.add(x.shadowRoot); roots.push(x.shadowRoot); }
  const media = () => roots.flatMap((r) => [...r.querySelectorAll('video, audio')]).map((m) => m.paused).join();
  const st = { changes: 0, armed: false, at: 0, t0: performance.now(), focusing: false, media: media(), live: true };
  const RIPPLE = /ripple|(^|[-_\s])waves?([-_\s]|$)|(^|[-_\s])ink([-_\s]|$)|splash/i;
  const STATE = /ripple|(^|[-_])waves?([-_]|$)|(^|[-_])(focus|focused|focus-?visible|focus-?within|hover|hovered|hovering)$/i;
  const deco = new WeakSet();                        // ripple nodes seen: their animation and removal are no action
  const up = (n) => n.assignedSlot || n.parentElement || (n.parentNode && n.parentNode.host) || null;
  const within = (n) => { for (let x = n; x; x = up(x)) if (x === e) return true; return false; };
  const above = new Set();                           // the element's ancestors (focus-within / hover state lands there)
  for (let x = up(e); x; x = up(x)) above.add(x);
  const cls = (n) => (n && n.getAttribute && n.getAttribute('class')) || '';
  // inside the element, below it: a ripple node seen, or in a ripple / ink layer (MuiTouchRipple-root, <md-ripple>)
  const inRipple = (n) => { for (let x = n; x && x !== e; x = up(x))
    if (deco.has(x) || RIPPLE.test(cls(x)) || RIPPLE.test(x.tagName || '')) return true; return false; };
  const MEDIA = 'img, svg, canvas, video, audio, iframe, input, select, textarea, button, a, [role]';
  const ripple = (n, added) => {                     // a text-less ripple / ink node (or blank text, a comment)
    if (n.nodeType === 3) return !n.textContent.trim();
    if (n.nodeType === 8) return true;
    if (n.nodeType !== 1 || (n.textContent || '').trim()) return false;
    if (deco.has(n) || RIPPLE.test(cls(n)) || RIPPLE.test(n.tagName)) return true;
    if (!added || !n.isConnected || !within(n) || n.matches(MEDIA) || n.querySelector(MEDIA)
        || /spin|load|progress|busy|check|icon/i.test(cls(n))) return false;
    // laid OVER the element, it or its layer (an icon or a spinner put in its line is the control acting: counts)
    for (let x = n; x && x !== e; x = up(x)) { const p = getComputedStyle(x).position; if (p === 'absolute' || p === 'fixed') return true; }
    return false;
  };
  const count = (recs) => { for (const m of recs) {
    const t = m.target;
    if (m.type === 'attributes') {
      // (a ripple's own animation inside the element; not the element's: a Materialize button is "waves-effect")
      if (/^data-dompilot/.test(m.attributeName || '') || st.focusing || (t !== e && within(t) && inRipple(t))) continue;
      if (m.attributeName === 'class' && (t === e || above.has(t) || within(t))) {
        const a = new Set((m.oldValue || '').split(/\s+/).filter(Boolean)), b = new Set(cls(t).split(/\s+/).filter(Boolean));
        const diff = [...a].filter((x) => !b.has(x)).concat([...b].filter((x) => !a.has(x)));
        if (diff.length && diff.every((x) => STATE.test(x))) continue;
      }
    } else if (m.type === 'childList' && within(t)) {
      const added = [...m.addedNodes], gone = [...m.removedNodes];
      if (added.length + gone.length && added.every((n) => ripple(n, true)) && gone.every((n) => ripple(n, false))) {
        for (const n of added) if (n.nodeType === 1) deco.add(n);
        continue;
      }
    }
    st.changes++;
  } };
  const mo = new MutationObserver(count);
  for (const r of roots)
    mo.observe(r, { subtree: true, childList: true, attributes: true, attributeOldValue: true, characterData: true });
  const flush = () => count(mo.takeRecords());
  const fin = (ev) => { flush(); if (ev.target !== w) { st.focusing = true; setTimeout(fout, 0); } };
  const fout = () => { if (!st.live) return; flush(); st.focusing = false; };
  const undo = [];                                   // (fetch / XHR as they were: put back at the press, or at stop)
  const unwrap = () => { while (undo.length) { try { undo.pop()(); } catch (_) {} } };
  const arm = () => { if (st.armed) return; st.armed = true; st.at = performance.now(); mo.takeRecords(); st.changes = 0;
    unwrap(); };
  // the calls of this frame that started after the watch began and before the press (hovering it: a prefetch on
  // mouseenter). Seen as they START - fetch and XMLHttpRequest.send are wrapped from the watch to the first
  // pointerdown, so a call still running at the check is known too - and, for one made through a fetch saved before
  // the watch (no wrapper), by its resource entry once it ends. Per address never more than either way saw: no call
  // of the press is taken for one.
  const early = {}, ended = {};
  const abs = (u) => { if (u === null || u === undefined) return '';
    try { const x = new URL(String(typeof u === 'object' && 'url' in u ? u.url : u), location.href); x.hash = ''; return x.href; }
    catch (_) { return ''; } };
  const started = (u) => { if (!st.live || st.armed) return; const a = abs(u); if (a) early[a] = (early[a] || 0) + 1; };
  try {
    const f0 = w.fetch;
    if (typeof f0 === 'function') {
      const f1 = function (input) { try { started(input); } catch (_) {} return f0.apply(this, arguments); };
      w.fetch = f1;
      undo.push(() => { if (w.fetch === f1) w.fetch = f0; });
    }
    const X = w.XMLHttpRequest && w.XMLHttpRequest.prototype;
    if (X && typeof X.open === 'function' && typeof X.send === 'function') {
      const o0 = X.open, s0 = X.send;
      const o1 = function (method, url) { try { this.__dompilotUrl = url; } catch (_) {} return o0.apply(this, arguments); };
      const s1 = function () { try { started(this.__dompilotUrl); } catch (_) {} return s0.apply(this, arguments); };
      X.open = o1; X.send = s1;
      undo.push(() => { if (X.open === o1) X.open = o0; if (X.send === s1) X.send = s0; });
    }
  } catch (_) {}
  const note = (list) => { for (const x of list)
    if (x.startTime >= st.t0 && (!st.armed || x.startTime < st.at) && /^(fetch|xmlhttprequest|beacon|other)$/.test(x.initiatorType)) {
      const a = abs(x.name); if (a) ended[a] = (ended[a] || 0) + 1; } };
  let po = null;
  try { po = new PerformanceObserver((l) => note(l.getEntries())); po.observe({ type: 'resource' }); } catch (_) { po = null; }
  const on = [['pointerdown', arm, true], ['mousedown', arm, true], ['focus', fin, true], ['blur', fin, true],
              ['focusin', fin, true], ['focusout', fin, true], ['focusin', fout, false], ['focusout', fout, false],
              ['pointerup', fout, true], ['mouseup', fout, true], ['click', fout, true]];
  for (const [t, f, c] of on) w.addEventListener(t, f, c);
  let timer = 0;
  const stop = () => { if (!st.live) return; flush(); clearTimeout(timer);
    if (po) { try { note(po.takeRecords()); po.disconnect(); } catch (_) {} po = null; }
    st.live = false; mo.disconnect();
    unwrap();
    for (const [t, f, c] of on) w.removeEventListener(t, f, c); };
  timer = setTimeout(stop, 20000);
  w.__dompilotPress = { stop, changed: () => { const live = st.live; stop();
    const pre = [];
    for (const a of new Set([...Object.keys(early), ...Object.keys(ended)]))
      for (let i = Math.max(early[a] || 0, ended[a] || 0); i > 0; i--) pre.push(a);
    return { changed: live ? st.changes > 0 || media() !== st.media : null, pre }; } };
}"""


class ClickTakenByPopUnder(Exception):
    """E45 (integration finding 9): a pop-under took the click on a control that commits, creates or cannot be undone
    (Save, Create playlist, Place order): it is not pressed again behind the interpreter's E23 / CREATE guards - the
    line fails, and the planner (or the E23 guard on a retry) decides."""


class PlaywrightEnv:
    """The browser side for the interpreter: read the page, act, go back."""

    def __init__(self, page, rt, tracer=None, say=None):
        self.page, self.rt = page, rt
        self._cache, self._read_at = None, 0.0
        self.tracer = tracer                                # mcp_server.RunTrace: reads, actions, screenshots
        self.say = say or (lambda *_: None)                 # the run's log lines (E41: "[recover] ...")
        self.near_note = ""                                 # why the last nearest() / hidden_copy_closer() said no

    @property
    def url(self):
        return self.page.url

    @property
    def title(self):
        try:
            return self.page.title()
        except Exception:
            return ""

    def observe(self):
        # read again after an action, and when the snapshot is old: the page keeps loading while
        # the planner thinks (E31: a player's "Play" had become "Pause" by the time it answered)
        if self._cache is None or time.monotonic() - self._read_at > FRESH_S:
            self._cache = safe_extract(self.page)         # a click may still be navigating
            self._read_at = time.monotonic()
            if self.tracer:
                self.tracer.read(self.page, self._cache)
        return self._cache

    def act(self, result, press_enter=False):
        # E41: the list the decision was made on goes along, so a re-rendered element is found again as the same copy
        seen, self._cache = self._cache, None
        opened, calls = [], []                              # pages the click opened (E41: pop-unders), its requests

        def on_page(p):                                     # (a def: Playwright stores a mark on its handlers)
            opened.append(p)

        def on_request(r):                                  # E45: a call or navigation of this page during the click
            try:
                if r.frame == self.page.main_frame and (r.is_navigation_request()
                                                        or r.resource_type in ("fetch", "xhr", "eventsource")):
                    calls.append((r.url, r.is_navigation_request()))
            except Exception:                               # (service-worker requests have no frame)
                pass
        # (re-review of E45: listening before the watch starts - every call the watch says began before the press
        # is then one seen here)
        listen = result.get("op") == "CLICK"
        if listen:
            self.page.on("request", on_request)
        ctx = self._watch_click(result, on_page) if listen else None
        if listen and ctx is None:
            try:
                self.page.remove_listener("request", on_request)
            except Exception:
                pass
        url, outcome = self.page.url, None
        try:
            self.rt.act(self.page, dict(result, press_enter=press_enter, seen=seen))
            if ctx is not None and opened:
                outcome = self._after_pop_under(result, opened, url, calls, press_enter, seen)
        except Exception as e:
            if self.tracer:
                self.tracer.act(self.page, result, press_enter, error=f"{type(e).__name__}: {e}")
            raise
        finally:
            if ctx is not None:
                for target, event, fn in ((ctx, "page", on_page), (self.page, "request", on_request)):
                    try:
                        target.remove_listener(event, fn)
                    except Exception:
                        pass
        if self.tracer:
            self.tracer.act(self.page, result, press_enter)
        return outcome

    def _after_pop_under(self, result, opened, url, calls, press_enter, seen) -> dict | None:
        """E41 (ak-episode-range): ad-heavy sites open a pop-under on the first click of a JS control and the click
        never reaches the page ("range next" stayed at 1-100) - close it and click once more. E45 (integration finding
        9): once more only when the first press changed nothing; never for a commit / create / irreversible control
        (ClickTakenByPopUnder: the second press would run past the interpreter's E23 and CREATE guards).
        Re-review of E45: a press that changed the page although its click never arrived is no plain success -
        {"unsure": why} goes back to the interpreter (it shows the planner before `done`)."""
        how = self._pop_under(result["element"], url, calls)
        if how is None:
            return None
        for p in list(opened):
            try:
                p.close()
            except Exception:
                pass
        n, label = len(opened), result["element"].label
        if how == "changed":
            # the control acted on pointerdown / mousedown / pointerup (or the ad changed the page): pressed once
            self.say(f"  [recover] pop-under: {n} new page(s) closed; the press may have acted (the page changed), "
                     "not clicked again")
            return {"unsure": f'a pop-under took the click on "{label[:50]}": the page changed, so it was not clicked '
                              "again, but the click itself never reached it - check it did what this step was for"}
        # (the words _do_action guards: RISKY in the label or the command, COMMIT / CREATE in the label)
        if RISKY.search(label) or RISKY.search(result.get("command", "")) or COMMIT.search(label) or CREATE.search(label):
            self.say(f"  [recover] pop-under: {n} new page(s) closed; \"{label[:50]}\" commits or creates, not clicked again")
            raise ClickTakenByPopUnder(f'a pop-under took the click on "{label[:50]}" and nothing happened; it commits '
                                       "or creates something, so it is not pressed again by itself")
        if self.rt.history:
            self.rt.history.pop()                           # one action, recorded once
        self.say(f"  [recover] pop-under: {n} new page(s) closed, clicked again")
        self.rt.act(self.page, dict(result, press_enter=press_enter, seen=seen))
        return None

    def _watch_click(self, result, on_page):
        """E41: before a click, listen for new pages and mark whether the click event reaches the element itself;
        E45: and watch what the press changes (_JS_WATCH_PRESS). The browser context, or None when that cannot be set
        up (the click then runs as before, never repeated)."""
        from extractor import locate
        try:
            loc = locate(self.page, result["element"])
            if not loc.count():
                return None
            loc.evaluate(_JS_WATCH_PRESS, timeout=1000)
            ctx = self.page.context
            ctx.on("page", on_page)
            return ctx
        except Exception:
            return None

    def _pop_under(self, el, url, calls=()) -> str | None:
        """New pages opened by a click are a pop-under when the click event never reached the element (an ad's
        overlay or capture listener ate it), this page did not navigate, the element is still there, and it is not a
        link or form meant to open a new tab (target=_blank). A click that reached its element is never repeated
        (a Play that also opened an ad would pause again). None = no pop-under; "eaten" = nothing happened (the
        click may be made again); "changed" (E45) = the press changed the page (a DOM change, a video started or
        stopped, a fetch / XHR / navigation of this page) - or that is not known - so it acted: no second press.
        calls: (address, is a navigation) of this page's requests during the click; re-review of E45: a fetch / XHR
        the watch saw START before the first pointerdown (a prefetch on mouseenter) is no call of the press."""
        from extractor import locate
        if self.page.url != url:
            return None
        try:
            loc = locate(self.page, el)
            if not loc.count():
                return None
            got, target, watch = loc.evaluate(
                "e => { const a = e.closest('a[href], area[href], form'), p = window.__dompilotPress; "
                "return [e.__dompilotClicked, a ? (a.getAttribute('target') || '') : '', p ? p.changed() : null]; }",
                timeout=2000)
        except Exception:
            return None
        # (got is None: not the node marked before the click - it was re-rendered: nothing is known, no second click)
        if got is not False or target.lower() not in ("", "_self", "_top", "_parent"):
            return None
        watch = watch if isinstance(watch, dict) else {}
        # (the watch sees its own frame's calls; `calls` are the page's: for an element in a frame, none is dropped)
        early = Counter((watch.get("pre") or []) if not getattr(el, "frame", "") else [])
        late = []
        for address, navigation in calls:
            if not navigation and early[address] > 0:
                early[address] -= 1                         # (one for one: the same call again after it counts)
                continue
            late.append(address)
        return "eaten" if watch.get("changed") is False and not late else "changed"

    def text(self) -> str:
        """Visible page text (plan language `if text`)."""
        try:
            return self.page.inner_text("body", timeout=5000)
        except Exception:
            return ""

    def reveal(self, text: str, near: str = "") -> bool:
        """E38: a hover menu - an element named `text` exists but is hidden until the mouse is over its container
        ("Remove photo" on a profile picture). Hover the container and read the page again. True if the element
        shows now. E39 (review #24, #29, #30): the hidden element is looked up now, in the live page, by label.
        E41 (ti-hovers): several hidden copies, each in its own hover box (3 x "View profile", one per user card):
        near = an anchor text -> the copy whose box holds it ("name: user2", hidden captions too), else the box closest
        on screen to it; no anchor -> StepFailed naming each box whose hover shows a copy, instead of the first.
        E45 (integration finding 1): the copies are the collector's (its selector and label()), and with an anchor
        there is no hover by label alone - that showed the FIRST copy, clicked then as "near" any anchor. One copy is
        hovered only when its box holds the anchor; else nothing is revealed (the line fails to the planner).
        Re-review of E45 (R3): one copy hidden by opacity / visibility has a tight shown box (.actions, its <td>):
        its card / row holding the anchor is enough, unless the copy is in another row of a list there, or the anchor
        is (a "Recently viewed" item beside the only card) - StepFailed then says the hidden copy is not next to the
        anchor (not "unsure which element")."""
        from extractor import _JS_HOVER
        norm = lambda s: " ".join((s or "").lower().split())        # noqa: E731
        try:
            self.page.evaluate(_JS_HIDDEN_MARK, text)
            copies = self.page.evaluate(_JS_HOVER_COPIES, [text, near])
        except Exception:
            copies = None
        if copies and copies.get("n", 0) > 1:
            return self._reveal_one_of(text, near, copies)
        if near:
            if not copies or copies.get("n") != 1:
                return False
            # E45 re-review (R3): the lone copy's card / row holds the anchor, not only its tight shown wrapper - and
            # the anchor there is not only in list rows without the copy
            lone = copies.get("lone")
            if lone != "arow" and (0 in (copies.get("holding") or []) or lone == "ok"):
                return self._hover_box(text, 0)
            over = ((copies.get("texts") or [""])[0] or "").strip()
            where = f' over "{over}"' if over else ""
            if copies.get("lone") == "row":
                raise StepFailed(f'the only hidden "{text}" shows on hover{where}, in another row of the list - it is '
                                 f'not next to "{near}"')
            if copies.get("lone") == "arow":
                raise StepFailed(f'the only hidden "{text}" shows on hover{where}, and "{near}" is in a list row '
                                 f'without it - it is not next to "{near}"')
            raise StepFailed(f'"{near}" is not on the page, and the only hidden "{text}" shows on hover{where} - it is '
                             f'not next to "{near}"')
        try:
            hit = self.page.evaluate(_JS_HOVER, text)
            if not hit:
                return False
            self.page.locator(hit["anchor"]).first.hover(timeout=3000)
            self.page.wait_for_timeout(250)
            self._cache = None
            # a hover that shows nothing (an element hidden for good, a menu that opens on click) is no reveal
            want = {norm(hit["label"]), norm(text)}
            return any(w == norm(e.label) or (len(w) > 2 and w in norm(e.label)) for e in self.observe() for w in want)
        except Exception:
            self._cache = None
            return False

    def _reveal_one_of(self, text: str, near: str, copies: dict) -> bool:
        n, texts = copies["n"], copies["texts"]
        if near:
            if copies.get("pick") is None:
                boxes = " / ".join(f'"{t}"' for t in texts[:10] if t) or f"{n} boxes"
                if copies.get("capped"):                    # too many copies to say which box is closest
                    raise StepFailed(f'more than {n} hidden elements named "{text}" show on hover and none of the first '
                                     f'{n} boxes holds "{near}"; they are over: {boxes}')
                raise StepFailed(f'{n} hidden elements named "{text}" show on hover, but "{near}" is not on the page '
                                 f"near any of them; they are over: {boxes}")
            return self._hover_box(text, copies["pick"])
        # no anchor: which boxes really show their copy when hovered (a copy hidden for good is no choice)?
        showing = [k for k in range(min(n, 6)) if self._hover_box(text, k, own=True)]
        try:
            self.page.mouse.move(0, 0)                      # hover nothing: no copy stays shown for the next read
        except Exception:
            pass
        if len(showing) <= 1:
            return bool(showing) and self._hover_box(text, showing[0])
        boxes = " / ".join(f'"{texts[k]}"' for k in showing if texts[k]) or f"{len(showing)} boxes"
        raise StepFailed(f'{len(showing)} hidden elements named "{text}" show on hover, each over another box: {boxes}; '
                         f'write click "{text}" near "<text of the box you mean>"')

    def _hover_box(self, text: str, k: int, own: bool = False) -> bool:
        """Hover box k of _JS_HOVER_COPIES. own: does its own hidden copy show now; else: does an element named `text`
        show in a fresh read (as reveal)."""
        norm = lambda s: " ".join((s or "").lower().split())        # noqa: E731
        self._cache = None
        try:
            self.page.locator(f'[data-dompilot-hc="{k}"]').first.hover(timeout=3000)
            self.page.wait_for_timeout(250)
            if own:
                return bool(self.page.locator(f'[data-dompilot-hh="{k}"]').first.evaluate(_JS_SHOWN, timeout=1000))
            try:
                # re-review of E45 (R1): a copy its hover does not show is hidden for good (a mobile-only twin next to
                # the title) - stamped, so nearest() no longer turns the shown copy down for it
                self.page.locator(f'[data-dompilot-hh="{k}"]').first.evaluate(
                    f"(e) => {{ if (!({_JS_SHOWN})(e)) e.setAttribute('data-dompilot-hfix', '1'); }}", timeout=1000)
            except Exception:
                pass
            return any(norm(text) == norm(e.label) or (len(norm(text)) > 2 and norm(text) in norm(e.label))
                       for e in self.observe())
        except Exception:
            self._cache = None
            return False

    def nearest(self, anchor: str, candidates):
        """`click X near "<text>"` when the text is not an element (E32): the candidate that shares
        the deepest DOM ancestor with the visible text (same card / row), then the closest on screen.
        E45 re-review (R1): None when a hidden copy of the label sits closer to the text (the anchor's own row hides
        one): the shown copy is another row's - one left under the mouse by the last click - and the caller hovers
        the anchor's row (reveal near) instead of taking it; near_note then says so, for the line's failure."""
        self.near_note = ""
        frame = self._frame_of(candidates[0] if candidates else None)
        frame_url = candidates[0].frame if candidates else ""
        ids = [m.group(1) for e in candidates if e.frame == frame_url
               for m in [re.search(r'"(\d+)"', e.selector)] if m]
        hidden = bool(candidates) and self._mark_hidden(frame, candidates[0].label)
        try:
            hit = frame.evaluate(_JS_NEAREST, [anchor, ids, hidden])
        except Exception:
            return None
        if hit and hit.get("closer"):
            self.near_note = self._hidden_note(candidates[0].label, anchor)
        if not hit or hit.get("closer") or hit.get("id") is None:
            return None
        return next((e for e in candidates if e.selector == f'[data-dompilot="{hit["id"]}"]'), None)

    @staticmethod
    def _hidden_note(label: str, anchor: str) -> str:
        return (f'the "{label[:50]}" shown is in another row, and the one next to "{anchor[:50]}" is hidden (hovering '
                "its row did not show it)")

    def hidden_copy_closer(self, anchor_el, el) -> bool:
        """E45 re-review (R1), `click X near <an element>` (the names are links): page order chose el; True when a
        hidden copy of its label shares a deeper ancestor with the anchor element than el does (the anchor's own
        row hides its copy - el is in another row, shown because the mouse is still there); near_note says so."""
        self.near_note = ""
        if getattr(anchor_el, "frame", "") != getattr(el, "frame", ""):
            return False
        ids = [m.group(1) for s in (anchor_el.selector, el.selector) for m in [re.search(r'"(\d+)"', s)] if m]
        if len(ids) != 2:
            return False
        frame = self._frame_of(el)
        if not self._mark_hidden(frame, el.label):
            return False
        try:
            hit = frame.evaluate(_JS_NEAREST, [{"id": ids[0]}, [ids[1]], True])
        except Exception:
            return False
        if hit and hit.get("closer"):
            self.near_note = self._hidden_note(el.label, getattr(anchor_el, "label", ""))
            return True
        return False

    def _frame_of(self, el):
        frame_url = getattr(el, "frame", "") if el is not None else ""
        return next((f for f in self.page.frames if frame_url and f.url == frame_url), self.page.main_frame)

    @staticmethod
    def _mark_hidden(frame, label: str) -> bool:
        """Stamp the hidden copies of `label` (_JS_HIDDEN_MARK); True when there is one with exactly that name."""
        try:
            marked = frame.evaluate(_JS_HIDDEN_MARK, label)
        except Exception:
            return False
        return bool(marked and marked.get("exact"))

    def nearest_element(self, anchor, candidates):
        """`near` an anchor that is an element (E45 re-review): the candidate in the anchor element's own card / row -
        the deepest DOM ancestor shared with that element - or None when the page does not say (a tie, another frame,
        an element gone)."""
        frame_url = getattr(anchor, "frame", "")
        if not candidates or any(getattr(e, "frame", "") != frame_url for e in candidates):
            return None
        stamp = lambda e: (re.search(r'"(\d+)"', e.selector or "") or [None, None])[1]   # noqa: E731
        aid, ids = stamp(anchor), [stamp(e) for e in candidates]
        if aid is None or None in ids:
            return None
        frame = next((f for f in self.page.frames if frame_url and f.url == frame_url), self.page.main_frame)
        try:
            hit = frame.evaluate(_JS_NEAREST_ELEMENT, [aid, ids])
        except Exception:
            return None
        return next((e for e, i in zip(candidates, ids) if hit is not None and i == str(hit)), None)

    def nearest_sure(self, anchor: str, candidates):
        """`check X near "<text>"` (E45 re-review): the candidate in the row of that text only when the page is certain
        - the text exactly where it is shown exactly (not "Sam" inside "Samantha"), every place agreeing, no tie -
        else None."""
        frame_url = candidates[0].frame if candidates else ""
        frame = next((f for f in self.page.frames if frame_url and f.url == frame_url), self.page.main_frame)
        ids = [m.group(1) for e in candidates if e.frame == frame_url
               for m in [re.search(r'"(\d+)"', e.selector)] if m]
        try:
            hit = frame.evaluate(_JS_NEAREST_SURE, [anchor, ids])
        except Exception:
            return None
        return next((e for e in candidates if hit is not None and e.selector == f'[data-dompilot="{hit}"]'), None)

    def wait(self, ms: int) -> None:
        """Let a late-rendering page finish, then read it again (plan_lang `open next result`)."""
        self._cache = None
        self.page.wait_for_timeout(ms)

    def back(self):
        self._cache = None
        self.page.go_back(wait_until="domcontentloaded", timeout=15000)
        try:
            self.page.wait_for_load_state("networkidle", timeout=3000)
        except Exception:
            pass
        self.page.wait_for_timeout(300)

    def reload(self):
        """Load the page again (E36: after `go back` YouTube shows the results address but no result list)."""
        self._cache = None
        self.page.reload(wait_until="domcontentloaded", timeout=15000)
        try:
            self.page.wait_for_load_state("networkidle", timeout=3000)
        except Exception:
            pass
        self.page.wait_for_timeout(300)


def run_task(url, goal, show=False, program=None, allow_irreversible=False, max_actions=30, max_llm=12,
             model="haiku", rt=None, verify=None, screenshot=None, say=print, on_page=None, near=True,
             next_result=True, if_text=False, planner=None, tracer=None, memory=True):
    """planner: replaces the Claude planner (mcp_server: none when the caller writes the program);
    tracer: records every page read and action (mcp_server.RunTrace);
    memory: learn on this site and reuse what was learned (memory.SiteMemory, RESEARCH E33)."""
    from memory import SiteMemory, norm_goal
    from playwright.sync_api import sync_playwright

    rt = rt or Runtime(DEFAULT_CKPT)
    rt.history = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not show, args=["--disable-http2"], slow_mo=200 if show else 0)
        page = browser.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        if on_page:
            on_page(page)
        page.goto(normalize_url(url), wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1000)
        planner = planner or ClaudePlanner(model, near, next_result, if_text)
        site = SiteMemory(page.url) if memory else None
        recalled = None
        if site is not None and program is None:
            hit = site.recall(goal)
            if hit is not None:
                program, recalled = hit
                how = "same goal" if recalled["goal_norm"] == norm_goal(goal) else "template of: " + recalled["goal"]
                say(f"  [memory] replaying a program learned on {site.host} ({how})")
        it = Interpreter(rt, PlaywrightEnv(page, rt, tracer, say=say), planner, goal, max_actions=max_actions,
                         max_llm=max_llm, allow_irreversible=allow_irreversible, say=say, memory=site)
        result = it.run(program)
        result["verified"] = None
        if verify is not None:
            try:
                result["verified"] = bool(verify(page))
            except Exception:
                result["verified"] = False
        if site is not None:
            # learn only from a run that did the task: verified when a check exists, else "done"
            ok = (result["verified"] and result["status"] in ("done", "finished")) if verify is not None \
                else result["status"] == "done"
            it.learn(bool(ok), recalled, verified=bool(verify is not None and result["verified"]))
            result["memory"] = {"recalled": recalled["goal"] if recalled else None, **site.stats()}
        if screenshot:
            page.screenshot(path=screenshot)
        browser.close()
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot plan language: the LLM writes a program, DOMPilot runs it")
    ap.add_argument("url")
    ap.add_argument("goal")
    ap.add_argument("--program", help="file with a program to run instead of asking the LLM to write one")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--allow-irreversible", action="store_true")
    ap.add_argument("--max-actions", type=int, default=30)
    ap.add_argument("--max-llm", type=int, default=12)
    ap.add_argument("--planner-model", default="haiku")
    ap.add_argument("--screenshot")
    ap.add_argument("--ckpt", default=str(DEFAULT_CKPT), help="DOMPilot checkpoint (v1.5 = run5)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    program = Path(args.program).read_text(encoding="utf-8") if args.program else None
    r = run_task(args.url, args.goal, args.show, program, args.allow_irreversible, args.max_actions,
                 args.max_llm, args.planner_model, rt=Runtime(Path(args.ckpt)), screenshot=args.screenshot)
    s = r["stats"]
    print(f"\n{r['status'].upper()}: {r['message']}")
    print(f"actions {s['actions']} ({s['fast']} by DOMPilot alone, {s['slow']} picked by the LLM) | "
          f"LLM calls {s['llm_calls']} ({s['llm_s']:.0f} s; patches {s['patches']}, reports {s['reports']}, "
          f"expansions {s['expansions']}, skill reuse {s['skill_hits']}) | DOMPilot {s['dompilot_ms'] / 1000:.1f} s | "
          f"total {s['seconds']} s | now at {r['url']}")


if __name__ == "__main__":
    main()
