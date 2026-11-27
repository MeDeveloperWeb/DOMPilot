r"""
Validate the localhost bench: run each task's reference steps in headless Chromium, then its check.

    .venv\Scripts\python bench\local\validate.py                       # every task, goal + variants
    .venv\Scripts\python bench\local\validate.py --only shop-checkout admin-delete-user
    .venv\Scripts\python bench\local\validate.py --probe               # + can DOMPilot's collector see each target?
    .venv\Scripts\python bench\local\validate.py --port 8765           # use a running serve.py (else one in-process)
    .venv\Scripts\python bench\local\validate.py --repeat 3            # run every reference 3 times (flakiness)

For every task and every variant (variant steps come from the optional "variant_references" field):
  null  - load the start URL and do nothing: the check must FAIL (else the task is "done" before it starts)
  ref   - run the reference steps: the check must PASS
  cross - after one reference, the task's OTHER checks should FAIL (warning only: checks tell variants apart)
An uncaught JS error on the page fails the run. A task passes when null and ref pass for goal and variants.

Check semantics (same as the runner): url_contains / url_regex on the final URL; text_present / text_absent on the
visible text (body innerText) of the page, plus every frame when "frames" is true; js = expression evaluated in the
main frame, truthy passes (an exception counts as false); visited_distinct = at least "min" distinct main-frame URLs
(query string kept) matching the regex "value". "{port}" in URLs and check values is replaced by the port.

--probe reads dompilot/collect.js (does not change it) and, before every click/fill/press/select/hover step, runs
it in all frames like dompilot/extractor.py does; a target counts as seen when it (or an ancestor/descendant) got
a data-dompilot stamp. Unseen steps are what the executor cannot act on today (shadow DOM, hover-only, ARIA
options/menu items, visually hidden radios, unlabeled controls).
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True                                       # no __pycache__ next to the bench
sys.path.insert(0, str(HERE))
import serve                                                         # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
COLLECT_JS = HERE.parent.parent / "dompilot" / "collect.js"
ACTION_TIMEOUT = 6000


def sub(value, port):
    if isinstance(value, str):
        return value.replace("{port}", str(port))
    if isinstance(value, list):
        return [sub(v, port) for v in value]
    return value


# ---------------------------------------------------------------- checks
def visible_text(page, frames: bool) -> str:
    parts = []
    try:
        parts.append(page.inner_text("body", timeout=3000))
    except Exception:
        pass
    if frames:
        for f in page.frames[1:]:
            try:
                parts.append(f.inner_text("body", timeout=2000))
            except Exception:
                continue
    return "\n".join(parts)


def evaluate(check: dict, page, visited: list, port: int) -> tuple[bool, str]:
    """-> (passed, note). note flags case-sensitivity disagreements for text checks."""
    kind = check["type"]
    value = sub(check.get("value", ""), port)
    url = page.url
    if kind == "url_contains":
        return value in url, ""
    if kind == "url_regex":
        return re.search(value, url) is not None, ""
    if kind in ("text_present", "text_absent"):
        text = visible_text(page, bool(check.get("frames")))
        hit = value in text
        hit_ci = value.lower() in text.lower()
        note = "" if hit == hit_ci else "case-sensitive and case-insensitive text match disagree"
        return (hit if kind == "text_present" else not hit), note
    if kind == "js":
        try:
            ok = page.evaluate("() => { try { return !!(" + value + "); } catch (e) { return false; } }")
        except Exception as e:                                       # syntax error in the expression
            return False, "js error: " + str(e).splitlines()[0]
        return bool(ok), ""
    if kind == "visited_distinct":
        hits = {u for u in visited if re.search(value, u)}
        return len(hits) >= int(check.get("min", 1)), f"{len(hits)} distinct"
    return False, "unknown check type " + kind


# ---------------------------------------------------------------- probe
def collector_source():
    return "(start) => {\n" + COLLECT_JS.read_text(encoding="utf-8") + \
        "\nreturn globalThis.__dompilotCollect(start || 0);\n}"


def probe(page, locator, js_collect) -> bool:
    try:                                   # read the page once the target exists (lazy lists render late)
        locator.wait_for(state="attached", timeout=ACTION_TIMEOUT)
    except Exception:
        return False
    page.wait_for_timeout(50)
    n = 0
    for frame in page.frames:
        try:
            n += len(frame.evaluate(js_collect, n))
        except Exception:
            continue
    try:
        return bool(locator.evaluate(
            "el => !!(el.closest('[data-dompilot]') || el.querySelector('[data-dompilot]'))", timeout=ACTION_TIMEOUT))
    except Exception:
        return False


# ---------------------------------------------------------------- one run
def run_steps(page, steps, port, js_collect=None):
    """Run reference steps. -> (error or None, probe misses)."""
    misses = []
    for i, step in enumerate(steps, 1):
        (op, arg), = step.items()
        arg = sub(arg, port)
        try:
            if op == "goto":
                page.goto(arg, wait_until="load")
            elif op == "wait":
                page.wait_for_timeout(int(arg))
            elif op == "back":
                page.go_back(wait_until="load")
            else:
                sel = arg[0] if isinstance(arg, list) else arg
                loc = page.locator(sel)
                if js_collect is not None:
                    if op == "hover":                 # the executor has no hover action at all
                        misses.append(f"{i}:hover-needed {sel}")
                    elif not probe(page, loc, js_collect):
                        misses.append(f"{i}:{op} {sel}")
                if op == "click":
                    loc.click(timeout=ACTION_TIMEOUT)
                elif op == "fill":
                    loc.fill(arg[1], timeout=ACTION_TIMEOUT)
                elif op == "press":
                    loc.press(arg[1], timeout=ACTION_TIMEOUT)
                elif op == "select":
                    loc.select_option(label=arg[1], timeout=ACTION_TIMEOUT)
                elif op == "hover":
                    loc.hover(timeout=ACTION_TIMEOUT)
                else:
                    return f"step {i}: unknown op {op}", misses
            page.wait_for_timeout(80)
        except Exception as e:
            return f"step {i} {op} {arg!r}: {str(e).splitlines()[0]}", misses
    return None, misses


def one_run(browser, start_url, steps, checks, port, js_collect=None):
    """Fresh context -> start URL -> steps -> every check. -> dict."""
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page = ctx.new_page()
    visited, errors = [], []
    page.on("framenavigated", lambda f: visited.append(f.url) if f == page.main_frame else None)
    page.on("pageerror", lambda e: errors.append(str(e).splitlines()[0]))
    out = {"error": None, "misses": [], "checks": [], "notes": [], "js_errors": errors, "url": ""}
    try:
        page.goto(sub(start_url, port), wait_until="load")
        if steps:
            out["error"], out["misses"] = run_steps(page, steps, port, js_collect)
        page.wait_for_timeout(250)
        visited.append(page.url)
        out["url"] = page.url
        for c in checks:
            ok, note = evaluate(c, page, visited, port)
            out["checks"].append(ok)
            out["notes"].append(note)
    except Exception as e:
        out["error"] = str(e).splitlines()[0]
    finally:
        ctx.close()
    return out


# ---------------------------------------------------------------- task
def validate_task(browser, task, port, repeat=1, js_collect=None, verbose=False):
    goals = [("goal", task["reference"], task["check"])]
    vrefs = task.get("variant_references") or []
    for i, vc in enumerate(task.get("variant_checks") or []):
        goals.append((f"v{i + 1}", vrefs[i] if i < len(vrefs) else None, vc))
    checks = [g[2] for g in goals]
    fails, warns, misses = [], [], {}

    n = len(task.get("variants") or [])
    if n < 2 or n != len(task.get("variant_checks") or []):
        fails.append(f"needs 2-3 variants with one check each (variants={n}, checks={len(task.get('variant_checks') or [])})")

    null = one_run(browser, task["url"], [], checks, port)
    if null["error"]:
        fails.append("null run: " + null["error"])
    for (name, _, _), ok in zip(goals, null["checks"]):
        if ok:
            fails.append(f"{name}: check already passes before any step")
    if null["js_errors"]:
        fails.append("js error on start page: " + null["js_errors"][0])

    timings = []
    for gi, (name, steps, _) in enumerate(goals):
        if steps is None:
            warns.append(f"{name}: no reference steps (check not validated)")
            continue
        for rep in range(repeat):
            t0 = time.time()
            res = one_run(browser, task["url"], steps, checks, port, js_collect if rep == 0 else None)
            timings.append(time.time() - t0)
            tag = name + (f"#{rep + 1}" if repeat > 1 else "")
            if res["error"]:
                fails.append(f"{tag}: {res['error']}")
                continue
            if res["js_errors"]:
                fails.append(f"{tag}: page js error: {res['js_errors'][0]}")
            if not res["checks"][gi]:
                fails.append(f"{tag}: check FAILED after reference (final url {res['url']})")
            for gj, ok in enumerate(res["checks"]):
                if gj != gi and ok and rep == 0:
                    warns.append(f"{tag}: reference also satisfies {goals[gj][0]}'s check")
            for note in res["notes"]:
                if note and "distinct" not in note:
                    warns.append(f"{tag}: {note}")
            if rep == 0 and js_collect is not None:
                misses[name] = res["misses"]
            if verbose:
                print(f"    {tag}: url={res['url']} checks={res['checks']} {res['notes']}")
    return fails, warns, misses, sum(timings)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks", default=str(HERE / "tasks.json"))
    ap.add_argument("--only", nargs="*", help="task ids (prefix match)")
    ap.add_argument("--port", type=int, default=0, help="use an already running serve.py on this port")
    ap.add_argument("--probe", action="store_true", help="check DOMPilot's collector can see every target")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--json", help="also write results to this file")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    tasks = json.loads(Path(a.tasks).read_text(encoding="utf-8"))
    ids = [t["id"] for t in tasks]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        print("duplicate task ids:", ", ".join(sorted(dup)))
        sys.exit(2)
    if a.only:
        tasks = [t for t in tasks if any(t["id"].startswith(o) for o in a.only)]

    servers = None
    port = a.port
    if not port:
        servers, port = serve.start(0)
    js_collect = collector_source() if a.probe else None

    results, n_pass = [], 0
    t_all = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not a.headed, args=["--disable-http2"])
        try:
            for t in tasks:
                fails, warns, misses, secs = validate_task(browser, t, port, a.repeat, js_collect, a.verbose)
                ok = not fails
                n_pass += ok
                line = f"{'PASS' if ok else 'FAIL'}  {t['id']:<34} d{t.get('difficulty', '?')}  {secs:5.1f}s"
                if js_collect is not None:
                    unseen = sum(len(m) for m in misses.values())
                    line += f"  collector-unseen steps: {unseen}"
                print(line, flush=True)
                for f in fails:
                    print("      FAIL", f)
                for w in warns:
                    print("      warn", w)
                if js_collect is not None:
                    for name, m in misses.items():
                        if m:
                            print(f"      unseen[{name}]", "; ".join(m))
                results.append({"id": t["id"], "pass": ok, "fails": fails, "warnings": warns,
                                "collector_unseen": misses, "seconds": round(secs, 1)})
        finally:
            browser.close()
            if servers:
                serve.stop(servers)
    print(f"\n{n_pass}/{len(tasks)} tasks pass  ({time.time() - t_all:.0f} s)")
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=2), encoding="utf-8")
    sys.exit(0 if n_pass == len(tasks) else 1)


if __name__ == "__main__":
    main()
