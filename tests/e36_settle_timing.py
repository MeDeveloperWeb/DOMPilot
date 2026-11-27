r"""
RESEARCH E36: Runtime.act's settle wait, old (networkidle <= 3 s + 300 ms) vs new (navigation load + quiet DOM),
on the localhost bench apps (bench/local). Each task's reference steps run through Runtime.act (no model): click ->
CLICK, fill -> TYPE (fill + Enter -> `search`), select -> SELECT. The reference's own `wait` steps are skipped:
DOMPilot has none, so the settle must cover them. Per action: act() time, and whether the NEXT step's target was
already there when act() returned (what DOMPilot's next read would see). Per run: the task's own check.
One headless Chromium, a fresh context per run, modes interleaved per task.
    .venv\Scripts\python tests\e36_settle_timing.py                       # all 35 tasks, 1 run per mode
    .venv\Scripts\python tests\e36_settle_timing.py --only shop signup --repeat 2 --out e36.json
"""

import argparse
import functools
import json
import os
import statistics
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
sys.path.insert(0, str(ROOT / "bench" / "local"))
import serve                                                              # noqa: E402
from extractor import Element                                             # noqa: E402
from runtime import Runtime                                               # noqa: E402
from validate import UA, evaluate, sub                                    # noqa: E402

MODES = {"old": "networkidle", "new": ""}
# The bench apps are single-page apps (pushState): networkidle is a per-document event, so on them the old
# wait was mostly its fixed 300 ms. Full page loads are where it cost time: the MCP E2E flow on
# tests/fixtures/mini_app (login -> shop.html is a real navigation), served by its own http.server.
MINI_APP = {"id": "mini-app-login-buy", "url": "http://127.0.0.1:{mini}/index.html",
            "check": {"type": "text_present", "value": "Thank you for your order of 2 item(s)"},
            "reference": [{"fill": ["#u", "demo"]}, {"fill": ["#p", "demo123"]}, {"click": "button[type=submit]"},
                          {"click": "li:has-text('Blue Mug') button"}, {"click": "li:has-text('Red Lamp') button"},
                          {"click": "#checkout"}]}


def actions(steps):
    """Reference steps -> [(kind, selector, value, press_enter)]; fill + press Enter on one field = one `search`."""
    out, i = [], 0
    while i < len(steps):
        (op, arg), = steps[i].items()
        nxt = steps[i + 1] if i + 1 < len(steps) else {}
        if op == "fill" and nxt.get("press") == [arg[0], "Enter"]:
            out.append(("TYPE", arg[0], arg[1], True))
            i += 2
            continue
        kind = {"click": "CLICK", "fill": "TYPE", "select": "SELECT"}.get(op, op)
        out.append((kind, arg[0] if isinstance(arg, list) else arg,
                    arg[1] if isinstance(arg, list) and len(arg) > 1 else arg, False))
        i += 1
    return out


def ready(page, sel) -> bool:
    try:
        return page.locator(sel).first.is_visible()
    except Exception:
        return False


def one_run(browser, task, port, mode) -> dict:
    os.environ["DOMPILOT_SETTLE"] = MODES[mode]
    rt = Runtime.__new__(Runtime)
    rt.history = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page = ctx.new_page()
    visited = []
    page.on("framenavigated", lambda f: visited.append(f.url) if f == page.main_frame else None)
    out = {"task": task["id"], "mode": mode, "times": [], "late": 0, "error": None}
    try:
        page.goto(sub(task["url"], port), wait_until="load")
        page.wait_for_load_state("networkidle")
        steps = actions(task["reference"])
        for n, (kind, sel, value, enter) in enumerate(steps):
            if kind == "wait":
                continue
            sel = sub(sel, port)
            if n and not ready(page, sel):                # the last act() returned before this target showed
                out["late"] += 1
            if kind == "back":
                page.go_back(wait_until="load")
            elif kind == "hover":
                page.locator(sel).hover(timeout=6000)
            elif kind == "press":
                page.locator(sel).press(value, timeout=6000)
            elif kind == "goto":
                page.goto(sel, wait_until="load")
            else:
                role = {"CLICK": "button", "TYPE": "input", "SELECT": "select"}[kind]
                el = Element(index=0, role=role, label=sel[:40], selector=sel)
                t0 = time.perf_counter()
                rt.act(page, {"element": el, "op": kind, "value": value if kind != "CLICK" else "",
                              "press_enter": enter})
                out["times"].append(round(time.perf_counter() - t0, 3))
        page.wait_for_timeout(250)
        visited.append(page.url)
        out["passed"] = all(evaluate(c, page, visited, port)[0]
                            for c in (task["check"] if isinstance(task["check"], list) else [task["check"]]))
    except Exception as e:
        out["error"], out["passed"] = str(e).splitlines()[0][:160], False
    finally:
        ctx.close()
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--only", nargs="*", default=[], help="task id prefixes")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--out", help="save every run as JSON")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    tasks = json.loads((ROOT / "bench" / "local" / "tasks.json").read_text(encoding="utf-8")) + [MINI_APP]
    tasks = [t for t in tasks if not a.only or any(t["id"].startswith(p) for p in a.only)]
    from playwright.sync_api import sync_playwright
    servers, port = serve.start(0)
    mini = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(
        type("Quiet", (SimpleHTTPRequestHandler,), {"log_message": lambda *_: None}),
        directory=str(ROOT / "tests" / "fixtures" / "mini_app")))
    threading.Thread(target=mini.serve_forever, daemon=True).start()
    MINI_APP["url"] = MINI_APP["url"].replace("{mini}", str(mini.server_address[1]))
    runs = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--disable-http2"])
            for rep in range(a.repeat):
                for i, t in enumerate(tasks):
                    order = ["old", "new"] if (i + rep) % 2 == 0 else ["new", "old"]   # interleaved
                    for mode in order:
                        r = one_run(browser, t, port, mode)
                        runs.append(r)
                        print(f'{t["id"]:26} {mode}: {len(r["times"])} acts, mean {statistics.mean(r["times"] or [0]):.2f} s, '
                              f'late {r["late"]}, passed {r["passed"]}' + (f'  ERROR {r["error"]}' if r["error"] else ""),
                              flush=True)
            browser.close()
    finally:
        serve.stop(servers)
        mini.shutdown()
    print()
    for mode in MODES:
        rs = [r for r in runs if r["mode"] == mode]
        ts = [x for r in rs for x in r["times"]]
        print(f"{mode}: {len(ts)} actions, mean {statistics.mean(ts):.3f} s, median {statistics.median(ts):.3f} s, "
              f"total {sum(ts):.1f} s | next target not there yet: {sum(r['late'] for r in rs)} | "
              f"runs passed {sum(r['passed'] for r in rs)}/{len(rs)}")
    if a.out:
        Path(a.out).write_text(json.dumps(runs, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
