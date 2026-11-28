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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extractor import normalize_url, safe_extract                             # noqa: E402
from plan_lang import FRESH_S, LANGUAGE, Interpreter                     # noqa: E402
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


_JS_NEAREST = r"""([anchor, ids]) => {
  const norm = (s) => (s || '').toLowerCase().replace(/\s+/g, ' ').trim();
  const want = norm(anchor);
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
  let anchors = [];
  for (const n of nodes) {
    if (anchors.length >= 20) break;
    const p = n.nodeType === 3 && (n.parentElement || host(n));
    if (p && norm(n.textContent).includes(want) && shown(p)) anchors.push(p);
  }
  // E41 re-review (ti-hovers): the text must be SHOWN there - textContent also holds hidden text (card 2's caption,
  // display:none until hovered, made card 2 the anchor of card 1's shown copy); innerText leaves it out
  if (!anchors.length) {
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
  return best ? best.id : null;
}"""


class PlaywrightEnv:
    """The browser side for the interpreter: read the page, act, go back."""

    def __init__(self, page, rt, tracer=None):
        self.page, self.rt = page, rt
        self._cache, self._read_at = None, 0.0
        self.tracer = tracer                                # mcp_server.RunTrace: reads, actions, screenshots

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
        self._cache = None
        try:
            self.rt.act(self.page, dict(result, press_enter=press_enter))
        except Exception as e:
            if self.tracer:
                self.tracer.act(self.page, result, press_enter, error=f"{type(e).__name__}: {e}")
            raise
        if self.tracer:
            self.tracer.act(self.page, result, press_enter)

    def text(self) -> str:
        """Visible page text (plan language `if text`)."""
        try:
            return self.page.inner_text("body", timeout=5000)
        except Exception:
            return ""

    def reveal(self, text: str) -> bool:
        """E38: a hover menu - an element named `text` exists but is hidden until the mouse is over its container
        ("Remove photo" on a profile picture). Hover the container and read the page again. True if the element
        shows now. E39 (review #24, #29, #30): the hidden element is looked up now, in the live page, by label."""
        from extractor import _JS_HOVER
        norm = lambda s: " ".join((s or "").lower().split())        # noqa: E731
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

    def nearest(self, anchor: str, candidates):
        """`click X near "<text>"` when the text is not an element (E32): the candidate that shares
        the deepest DOM ancestor with the visible text (same card / row), then the closest on screen."""
        frame_url = candidates[0].frame if candidates else ""
        frame = next((f for f in self.page.frames if frame_url and f.url == frame_url), self.page.main_frame)
        ids = [m.group(1) for e in candidates if e.frame == frame_url
               for m in [re.search(r'"(\d+)"', e.selector)] if m]
        try:
            hit = frame.evaluate(_JS_NEAREST, [anchor, ids])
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
        it = Interpreter(rt, PlaywrightEnv(page, rt, tracer), planner, goal, max_actions=max_actions,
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
