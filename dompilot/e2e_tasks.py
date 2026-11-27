r"""
E15: one sentence -> done, on a fixed set of tasks (practice sites only), each with an
independent check of the end state (not just the planner saying "done").

    .venv\Scripts\python dompilot\e2e_tasks.py

Per task: finished (planner said done), verified (check passed), actions by DOMPilot alone
vs picked by the planner after a defer, planner calls/time, DOMPilot time.
Results: checkpoints/run4/e2e_tasks.json
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from planner import run                                                  # noqa: E402
from runtime import DEFAULT_CKPT, Runtime                                # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

TASKS = [
    ("https://the-internet.herokuapp.com/login",
     "log in as tomsmith with password SuperSecretPassword! and then log out",
     lambda pg: "logged out" in pg.inner_text("body").lower()),
    ("https://www.saucedemo.com",
     "log in as standard_user with password secret_sauce and add the Sauce Labs Bike Light to the cart",
     lambda pg: "remove" in pg.inner_text("body").lower()),
    ("https://practicetestautomation.com/practice-test-login/",
     "log in with username student and password Password123",
     lambda pg: "logged in successfully" in pg.inner_text("body").lower()),
    ("https://demoqa.com/text-box",
     "fill in the form with full name Prakash, email prakash@example.com, current address Lucknow, and submit it",
     lambda pg: "name:prakash" in pg.inner_text("body").lower().replace(" ", "")),
    ("https://the-internet.herokuapp.com/dropdown",
     "choose Option 2 in the dropdown",
     lambda pg: pg.evaluate("document.querySelector('#dropdown').value") == "2"),
    ("https://quotes.toscrape.com/login",
     "log in with username admin and password admin, then open the page for the tag love",
     lambda pg: "/tag/love" in pg.url),
    ("https://books.toscrape.com/",
     "open the Travel category and then open the book It's Only the Himalayas",
     lambda pg: "its-only-the-himalayas" in pg.url),
    ("https://www.saucedemo.com",
     "log in as standard_user with password secret_sauce, add the Sauce Labs Backpack to the cart, then open the cart",
     lambda pg: "cart.html" in pg.url),
    ("https://testpages.eviltester.com/styled/basic-html-form-test.html",
     "type hello world into the comments box, choose Drop Down Item 3 in the dropdown, and submit the form",
     lambda pg: "hello world" in pg.inner_text("body").lower() and "dd3" in pg.inner_text("body").lower()),
    ("https://www.python.org/",
     "search the site for decorators",
     lambda pg: "search" in pg.url and "decorators" in pg.url),
]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rt = Runtime(DEFAULT_CKPT)
    results = []
    for i, (url, goal, check) in enumerate(TASKS, 1):
        print(f"\n=== task {i}: {goal}")
        _, stats = run(url, goal, 10, "haiku", False, DEFAULT_CKPT, None, verify=check, rt=rt)
        stats.update(task=i, url=url, goal=goal)
        results.append(stats)
    out = ROOT / "checkpoints" / "run4" / "e2e_tasks.json"
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")

    n = len(results)
    ok = sum(bool(r["verified"]) for r in results)
    fast = sum(r["fast"] for r in results)
    slow = sum(r["slow"] for r in results)
    print(f"\n{ok}/{n} tasks verified | {sum(r['finished'] for r in results)}/{n} planner said done | "
          f"actions: {fast} by DOMPilot alone, {slow} planner-picked ({fast / max(1, fast + slow):.0%} alone) | "
          f"planner {sum(r['planner_s'] for r in results):.0f} s over {sum(r['planner_calls'] for r in results)} calls, "
          f"DOMPilot {sum(r['model_ms'] for r in results) / 1000:.1f} s")
    for r in results:
        print(f"  task {r['task']:2}: {'PASS' if r['verified'] else 'FAIL'} | finished {r['finished']} | "
              f"{r['fast']} alone + {r['slow']} picked | {r['final_url'][:70]}")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
