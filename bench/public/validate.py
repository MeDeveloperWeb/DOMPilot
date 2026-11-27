r"""
Validate the public-site benchmark (bench/public/tasks.json): run every task's hand-written "reference"
(and every variant's "variant_references") with Playwright, then evaluate its check. A task is kept only
if its reference PASSES and its check FAILS on the untouched start page (negative control: a check that is
already true before doing anything measures nothing).

    .venv\Scripts\python bench\public\validate.py                       (all tasks + variants, 2 browsers)
    .venv\Scripts\python bench\public\validate.py --ids yt-shorts-next,books-pagination --repeat 3
    .venv\Scripts\python bench\public\validate.py --category video --no-negative --debug-dir runs\dbg
    .venv\Scripts\python bench\public\validate.py --no-variants --jobs 1 --out runs\bench_public_validate.json

Browser = the one DOMPilot uses (plan_run.run_task): headless Chromium, --disable-http2, 1280x800, desktop
Chrome UA, a fresh context per run, goto(domcontentloaded) + 1 s. Like run_task, it stays on the first tab
(pop-up tabs are closed) and JS dialogs are dismissed. The check semantics are the same as bench/run.py
check(); when bench/run.py is readable its check() is evaluated too and any disagreement is printed (drift).
No Laya, no LLM; at most 2 Chromium; waits for free RAM/CPU (dompilot/resources.py) before each run.

Reference steps: {"goto": url} {"click": sel} {"fill": [sel, text]} {"press": [sel, key]}
{"select": [sel, label]} {"wait": ms} {"hover": sel} {"back": true}; extensions used by a few tasks:
{"type": [sel, text]} (key by key, for autocomplete widgets), {"wait_for": sel} (until visible),
{"scroll": sel} (scrollIntoView, inner scroll boxes too), {"eval": js} (main frame; only used to fast-forward
YouTube pre-roll ads). Any step may carry "frame": "<iframe selector>" (resolved inside that frame,
cross-origin included), "timeout": ms, "force": true (click/hover), "nth": n (locator nth), "optional": true
(a failure is ignored - only for things that may or may not appear, like YouTube's Skip ad button).
Selectors are Playwright selectors and must match exactly one element (strict), unless "nth" is given.
"""

import argparse
import ast
import json
import queue
import re
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TASKS = HERE / "tasks.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")              # = dompilot/runtime.py UA
STEP_TIMEOUT = 20000
CHECK_TYPES = {"url_contains", "url_regex", "text_present", "text_absent", "js", "visited_distinct"}
STEP_KEYS = {"goto", "click", "fill", "press", "select", "wait", "hover", "back", "type", "wait_for", "scroll", "eval"}
MAX_JOBS = 2                                                         # never more than 2 Chromium at once
PRINT_LOCK = threading.Lock()


# ----------------------------------------------------------------------------- checks (= bench/run.py check)

def page_text(page, frames: bool) -> str:
    texts = []
    for f in (page.frames if frames else [page.main_frame]):
        try:
            texts.append(f.inner_text("body", timeout=3000))
        except Exception:
            pass
    return " ".join(" ".join(texts).split())


def check(page, visited: list[str], c: dict) -> bool:
    kind, value = c.get("type"), c.get("value", "")
    if kind == "url_contains":
        return value in page.url
    if kind == "url_regex":
        return re.search(value, page.url) is not None
    if kind in ("text_present", "text_absent"):
        found = value.lower() in page_text(page, c.get("frames", False)).lower()
        return found if kind == "text_present" else not found
    if kind == "js":
        return bool(page.evaluate(f"() => Boolean({value})"))
    if kind == "visited_distinct":
        return len({u for u in visited if re.search(value, u)}) >= int(c.get("min", 1))
    raise ValueError(f"unknown check type {kind!r}")


def _load_runner_check():
    """bench/run.py's check() (and the helpers it calls), to catch drift between the two implementations.
    Only those function definitions are executed - never run.py's top-level code (it could import the model)."""
    f = ROOT / "bench" / "run.py"
    if not f.exists():
        return None
    try:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("check", "page_text")]
        if not any(n.name == "check" for n in keep):
            return None
        ns = {"re": re}
        exec(compile(ast.Module(body=keep, type_ignores=[]), str(f), "exec"), ns)
        return ns["check"]
    except Exception:
        return None


# ----------------------------------------------------------------------------- task file checks

def lint(tasks: list[dict]) -> list[str]:
    """Structural problems in tasks.json (empty list = fine)."""
    errs, ids = [], set()
    for t in tasks:
        tid = t.get("id", "?")
        if tid in ids:
            errs.append(f"{tid}: duplicate id")
        ids.add(tid)
        for k in ("id", "category", "difficulty", "url", "goal", "variants", "check", "variant_checks", "reference"):
            if k not in t:
                errs.append(f"{tid}: missing {k}")
        if t.get("category") not in {"youtube", "shopping", "forms", "video", "localhost"}:
            errs.append(f"{tid}: bad category {t.get('category')}")
        if not 1 <= int(t.get("difficulty", 0)) <= 5:
            errs.append(f"{tid}: difficulty must be 1-5")
        nv = len(t.get("variants", []))
        if not 2 <= nv <= 3:
            errs.append(f"{tid}: needs 2-3 variants (has {nv})")
        if len(t.get("variant_checks", [])) != nv:
            errs.append(f"{tid}: variant_checks must match variants ({len(t.get('variant_checks', []))} vs {nv})")
        if "variant_references" in t and len(t["variant_references"]) != nv:
            errs.append(f"{tid}: variant_references must match variants")
        for c in [t.get("check", {})] + t.get("variant_checks", []):
            if c.get("type") not in CHECK_TYPES:
                errs.append(f"{tid}: bad check type {c.get('type')}")
            if not isinstance(c.get("value"), str):
                errs.append(f"{tid}: check value must be a string")
            if c.get("type") in ("url_regex", "visited_distinct"):
                try:
                    re.compile(c["value"])
                except re.error as e:
                    errs.append(f"{tid}: bad regex {c['value']!r}: {e}")
        for ref in [t.get("reference", [])] + t.get("variant_references", []):
            for s in ref:
                if not STEP_KEYS & set(s):
                    errs.append(f"{tid}: unknown step {s}")
    return errs


# ----------------------------------------------------------------------------- reference runner

def _loc(page, step: dict, sel: str):
    root = page.frame_locator(step["frame"]) if step.get("frame") else page
    loc = root.locator(sel)
    if "nth" in step:
        loc = loc.nth(int(step["nth"]))
    return loc


def run_step(page, s: dict) -> None:
    to = int(s.get("timeout", STEP_TIMEOUT))
    if "goto" in s:
        page.goto(s["goto"], wait_until="domcontentloaded", timeout=max(to, 45000))
        try:
            page.wait_for_load_state("load", timeout=10000)
        except Exception:
            pass
    elif "click" in s:
        _loc(page, s, s["click"]).click(timeout=to, force=bool(s.get("force")))
    elif "fill" in s:
        _loc(page, s, s["fill"][0]).fill(s["fill"][1], timeout=to)
    elif "type" in s:
        loc = _loc(page, s, s["type"][0])
        loc.click(timeout=to)
        loc.press_sequentially(s["type"][1], delay=60, timeout=to)
    elif "press" in s:
        _loc(page, s, s["press"][0]).press(s["press"][1], timeout=to)
    elif "select" in s:
        _loc(page, s, s["select"][0]).select_option(label=s["select"][1], timeout=to)
    elif "hover" in s:
        _loc(page, s, s["hover"]).hover(timeout=to, force=bool(s.get("force")))
    elif "wait_for" in s:
        _loc(page, s, s["wait_for"]).wait_for(state="visible", timeout=to)
    elif "scroll" in s:                      # scrolls every scrollable ancestor (inner boxes too), element at the top
        _loc(page, s, s["scroll"]).evaluate("e => e.scrollIntoView({block: 'start'})", timeout=to)
    elif "wait" in s:
        page.wait_for_timeout(int(s["wait"]))
    elif "back" in s:
        page.go_back(wait_until="domcontentloaded", timeout=max(to, 30000))
        try:
            page.wait_for_load_state("load", timeout=8000)
        except Exception:
            pass
    elif "eval" in s:
        page.evaluate(s["eval"])
    else:
        raise ValueError(f"unknown step {s}")


DEBUG_JS = r"""() => { const c = {}; for (const e of document.querySelectorAll('body *'))
  if (e.tagName.includes('-')) c[e.tagName] = (c[e.tagName] || 0) + 1;
  const top = Object.entries(c).sort((a, b) => b[1] - a[1]).slice(0, 25);
  const dlg = [...document.querySelectorAll('[role=dialog], tp-yt-paper-dialog, dialog')].filter(d => d.offsetParent)
    .map(d => d.innerText.trim().replace(/\s+/g, ' ').slice(0, 120));
  return {title: document.title, custom_tags: top, open_dialogs: dlg}; }"""


def run_case(browser, url: str, steps: list[dict] | None, chk: dict, runner_check=None, settle_ms: int = 1000,
             debug: str | None = None) -> dict:
    """steps=None -> negative control (start page only). Returns {ok, error, url, visited, popups, seconds}.
    debug: file stem - on a failed reference, save <stem>.png and <stem>.json (custom tags, open dialogs)."""
    t0 = time.perf_counter()
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, user_agent=UA, locale="en-US")
    page = ctx.new_page()
    visited, popups, dialogs = [], [], []
    page.on("framenavigated", lambda f: visited.append(f.url) if f == page.main_frame else None)
    page.on("dialog", lambda d: (dialogs.append(d.message[:80]), d.dismiss()))

    def on_page(p):
        if p is not page:
            popups.append(p.url)
            try:
                p.close()
            except Exception:
                pass
    ctx.on("page", on_page)
    out = {"ok": False, "error": None, "step": None}
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(1000)                                      # = plan_run.run_task
        for i, s in enumerate(steps or []):
            out["step"] = i
            try:
                run_step(page, s)
            except Exception:
                if not s.get("optional"):
                    raise
        out["step"] = None
        page.wait_for_timeout(settle_ms)
        out["ok"] = check(page, visited, chk)
        if runner_check is not None:
            try:
                theirs = bool(runner_check(page, visited, chk))
            except Exception as e:
                theirs = f"error {type(e).__name__}"
            if theirs != out["ok"]:
                out["drift"] = f"bench/run.py check says {theirs}"
    except Exception as e:
        lines = [x.strip() for x in str(e).splitlines() if x.strip()]
        why = [x for x in lines[1:] if any(k in x for k in ("intercepts", "not visible", "resolved to", "not stable",
                                                               "disabled", "detached", "strict"))][-1:]
        out["error"] = f"{type(e).__name__}: {' / '.join(lines[:1] + why)[:300]}"
    out.update(url=page.url, visited=visited[:40], popups=len(popups), dialogs=dialogs,
               seconds=round(time.perf_counter() - t0, 1))
    if debug and steps is not None and not out["ok"]:
        try:
            page.screenshot(path=f"{debug}.png")
            Path(f"{debug}.json").write_text(json.dumps(dict(out, page=page.evaluate(DEBUG_JS)), indent=1), encoding="utf-8")
        except Exception:
            pass
    try:
        ctx.close()
    except Exception:
        pass
    return out


def cases_for(t: dict, variants: bool, negative: bool) -> list[tuple]:
    """(task id, label, steps|None, check) for the main goal and each variant."""
    out = [(t["id"], "goal", t["reference"], t["check"])]
    if negative:
        out.append((t["id"], "goal-neg", None, t["check"]))
    if variants:
        refs = t.get("variant_references") or [None] * len(t["variants"])
        for k, (ref, c) in enumerate(zip(refs, t["variant_checks"]), 1):
            if ref is not None:
                out.append((t["id"], f"var{k}", ref, c))
            if negative:
                out.append((t["id"], f"var{k}-neg", None, c))
    return out


def worker(jobs: queue.Queue, results: list, urls: dict, runner_check, headed: bool, debug_dir: str | None) -> None:
    from playwright.sync_api import sync_playwright
    try:
        sys.path.insert(0, str(ROOT / "dompilot"))
        from resources import wait_for                                   # laptop safety (RAM shared with Prakash)
    except Exception:
        wait_for = None
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, args=["--disable-http2"])
        while True:
            try:
                tid, label, steps, chk, rep = jobs.get_nowait()
            except queue.Empty:
                break
            if wait_for:
                wait_for(min_free_gb=1.5, max_cpu=85, say=lambda m: None, max_wait_s=300)
            if not browser.is_connected():
                browser = p.chromium.launch(headless=not headed, args=["--disable-http2"])
            stem = str(Path(debug_dir) / f"{tid}_{label}_{rep}") if debug_dir else None
            r = run_case(browser, urls[tid], steps, chk, runner_check, debug=stem)
            neg = label.endswith("-neg")
            good = (not r["ok"]) if neg else r["ok"]
            if neg and r["error"]:
                good = False                                          # start page did not load: unknown
            verdict = ("PASS" if good else "FAIL") if not neg else ("ok  " if good else "WEAK")
            r.update(id=tid, label=label, rep=rep, verdict=verdict, good=good)
            results.append(r)
            with PRINT_LOCK:
                extra = f" | {r['error']}" if r["error"] else ""
                extra += f" (step {r['step']})" if r.get("step") is not None else ""
                extra += f" | {r['drift']}" if r.get("drift") else ""
                print(f"{verdict} {tid:34} {label:9} #{rep} {r['seconds']:5.1f}s | {r['url'][:80]}{extra}", flush=True)
        browser.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="validate bench/public/tasks.json with each task's reference")
    ap.add_argument("--ids", help="comma-separated task ids (default: all)")
    ap.add_argument("--category")
    ap.add_argument("--no-variants", action="store_true", help="only the main goal of each task")
    ap.add_argument("--no-negative", action="store_true", help="skip the start-page negative controls")
    ap.add_argument("--repeat", type=int, default=1, help="run every reference N times (flakiness)")
    ap.add_argument("--jobs", type=int, default=2, help=f"parallel browsers (max {MAX_JOBS})")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--out", help="write every result as JSON here")
    ap.add_argument("--debug-dir", help="on a failed reference, save a screenshot + page summary here")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    tasks = json.loads(TASKS.read_text(encoding="utf-8"))
    errs = lint(tasks)
    for e in errs:
        print("LINT", e)
    if args.ids:
        want = set(args.ids.split(","))
        tasks = [t for t in tasks if t["id"] in want]
    if args.category:
        tasks = [t for t in tasks if t["category"] == args.category]
    urls = {t["id"]: t["url"] for t in tasks}
    jobs = queue.Queue()
    for rep in range(1, args.repeat + 1):
        for t in tasks:
            for tid, label, steps, chk in cases_for(t, not args.no_variants, not args.no_negative and rep == 1):
                jobs.put((tid, label, steps, chk, rep))
    n_jobs = max(1, min(args.jobs, MAX_JOBS))
    print(f"{len(tasks)} tasks, {jobs.qsize()} runs, {n_jobs} browser(s)", flush=True)
    runner_check = _load_runner_check()
    results: list[dict] = []
    t0 = time.perf_counter()
    if args.debug_dir:
        Path(args.debug_dir).mkdir(parents=True, exist_ok=True)
    threads = [threading.Thread(target=worker, args=(jobs, results, urls, runner_check, args.headed, args.debug_dir))
               for _ in range(n_jobs)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    by_task: dict[str, list[dict]] = {}
    for r in results:
        by_task.setdefault(r["id"], []).append(r)
    bad = []
    for t in tasks:
        rs = by_task.get(t["id"], [])
        if not rs or not all(r["good"] for r in rs):
            bad.append((t["id"], [f"{r['label']}#{r['rep']}:{r['verdict']}" for r in rs if not r["good"]]))
    print(f"\n{len(tasks) - len(bad)}/{len(tasks)} tasks fully valid "
          f"({sum(r['good'] for r in results)}/{len(results)} runs good, {time.perf_counter() - t0:.0f} s)")
    for tid, why in bad:
        print(f"  NOT VALID {tid}: {' '.join(why)}")
    if errs:
        print(f"  {len(errs)} lint problem(s) above")
    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    sys.exit(1 if bad or errs else 0)


if __name__ == "__main__":
    main()
