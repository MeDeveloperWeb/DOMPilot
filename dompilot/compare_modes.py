r"""
E17: three ways to run the same tasks, each checked on the final page (RESEARCH H17).

    .venv\Scripts\python dompilot\compare_modes.py                 (resumes: finished runs are kept)
    .venv\Scripts\python dompilot\compare_modes.py --modes plan --tasks 11 12

  step : current loop (planner.py) - the LLM writes the next command before EVERY action;
         DOMPilot picks the element (LLM picks only after a defer)
  plan : plan language (plan_run.py) - the LLM writes a program; asked again only on report,
         first-time `do`, or when DOMPilot is unsure
  llm  : pure LLM agent (planner.py pure=True) - the LLM picks EVERY element itself

Tasks 1-10 = E15 (single pass); 11-16 = tasks with loops. Practice sites + YouTube logged out.
Results: checkpoints/run4/compare_modes.json
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e2e_tasks import TASKS as E15                                       # noqa: E402
from plan_run import run_task                                            # noqa: E402
from planner import run as step_run                                      # noqa: E402
from runtime import DEFAULT_CKPT, Runtime                                # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "checkpoints" / "run4" / "compare_modes.json"   # --out changes it
BOOK = re.compile(r"/catalogue/(?!category/)[^/]+_\d+/index\.html")


def books_seen(visited):
    return {u for u in visited if BOOK.search(u)}


LOOP_TASKS = [
    ("https://books.toscrape.com/",
     "open the first three books in the Poetry category, one after another",
     lambda pg, v: any("poetry_23" in u for u in v) and len(books_seen(v)) >= 3),
    ("https://www.saucedemo.com",
     "log in as standard_user with password secret_sauce and add the first three products on the list to the cart",
     lambda pg, v: pg.evaluate("(document.querySelector('.shopping_cart_badge')||{}).textContent") == "3"),
    ("https://the-internet.herokuapp.com/add_remove_elements/",
     "add exactly 5 elements",
     lambda pg, v: pg.evaluate("document.querySelectorAll('#elements button').length") == 5),
    ("https://quotes.toscrape.com/",
     "go to page 3 of the quotes using the Next button",
     lambda pg, v: "/page/3" in pg.url),
    ("https://books.toscrape.com/",
     "open the Travel category and then open its first two books, one after another",
     lambda pg, v: any("travel_2" in u for u in v) and len(books_seen(v)) >= 2),
    ("https://www.youtube.com/",
     "search for cat videos and open three different videos from the results, one after another",
     lambda pg, v: len({u.split("&")[0] for u in v if "/watch" in u or "/shorts/" in u}) >= 3),
]
TASKS = [(u, g, (lambda c: (lambda pg, v: c(pg)))(c)) for u, g, c in E15] + LOOP_TASKS


def run_one(mode, url, goal, check, rt, max_actions):
    visited = []

    def hook(page):
        page.on("framenavigated", lambda f: visited.append(f.url) if f == page.main_frame else None)

    holder = {}

    def verify(page):
        holder["ok"] = bool(check(page, visited))
        return holder["ok"]

    t0 = time.perf_counter()
    log = []                                           # the run's steps, kept for failures (E31)
    if mode == "plan":
        r = run_task(url, goal, rt=rt, verify=verify, on_page=hook, max_actions=max_actions, max_llm=12,
                     say=log.append)
        s = r["stats"]
        row = {"finished": r["status"] == "done", "llm_calls": s["llm_calls"], "llm_s": s["llm_s"],
               "actions": s["actions"], "fast": s["fast"], "slow": s["slow"], "note": r["message"][:200]}
    else:
        _, s = step_run(url, goal, max_actions, "haiku", False, DEFAULT_CKPT, None, verify=verify, rt=rt,
                        pure=(mode == "llm"), on_page=hook)
        row = {"finished": bool(s.get("finished")), "llm_calls": s["planner_calls"], "llm_s": s["planner_s"],
               "actions": s["fast"] + s["slow"], "fast": s["fast"], "slow": s["slow"], "note": str(s.get("note", ""))[:200]}
    row.update(verified=holder.get("ok", False), seconds=round(time.perf_counter() - t0, 1),
               pages=len(set(visited)), log=log, visited=visited)
    return row


def main() -> None:
    # regression runs must not learn from each other: a fresh site memory per invocation (RESEARCH E33)
    import tempfile
    os.environ.setdefault("DOMPILOT_MEMORY_DIR", tempfile.mkdtemp(prefix="dompilot_mem_"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", nargs="+", default=["step", "plan", "llm"])
    ap.add_argument("--tasks", nargs="+", type=int, default=list(range(1, len(TASKS) + 1)))
    ap.add_argument("--max-actions", type=int, default=15)
    ap.add_argument("--out", help="results file name in checkpoints/run4 (default compare_modes.json)")
    args = ap.parse_args()
    global OUT
    if args.out:
        OUT = ROOT / "checkpoints" / "run4" / args.out
    sys.stdout.reconfigure(encoding="utf-8")

    results = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    rt = Runtime(DEFAULT_CKPT)
    for t in args.tasks:
        url, goal, check = TASKS[t - 1]
        for mode in args.modes:
            key = f"{t}:{mode}"
            if key in results:
                continue
            print(f"\n=== task {t} [{mode}] {goal}", flush=True)
            try:
                row = run_one(mode, url, goal, check, rt, args.max_actions)
            except Exception as e:                        # a crash counts as a failed run
                row = {"verified": False, "finished": False, "llm_calls": None, "error": f"{type(e).__name__}: {e}"[:300]}
            row.update(task=t, mode=mode, goal=goal)
            results[key] = row
            OUT.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print(f"--> {'PASS' if row['verified'] else 'FAIL'} | LLM calls {row.get('llm_calls')} | "
                  f"actions {row.get('actions')} ({row.get('fast')} DOMPilot) | {row.get('seconds')} s", flush=True)
    summarise(results)


def summarise(results):
    rows = list(results.values())
    print("\nmode  tasks  verified  LLM calls/task  wall s/task  actions by DOMPilot")
    for mode in ("step", "plan", "llm"):
        rs = [r for r in rows if r["mode"] == mode and r.get("llm_calls") is not None]
        if not rs:
            continue
        n = len(rs)
        acts = sum(r["actions"] for r in rs)
        print(f"{mode:5} {n:5}  {sum(r['verified'] for r in rs):8}  {sum(r['llm_calls'] for r in rs) / n:14.1f}  "
              f"{sum(r['seconds'] for r in rs) / n:11.0f}  {sum(r['fast'] for r in rs)}/{acts}")


if __name__ == "__main__":
    main()
