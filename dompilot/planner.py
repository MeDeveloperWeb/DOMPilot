r"""
Phase 6: the planner. One user sentence -> step commands for DOMPilot, one at a time.

    .venv\Scripts\python dompilot\planner.py https://the-internet.herokuapp.com/login ^
        "log in as tomsmith with password SuperSecretPassword! and then log out"

The planner is an LLM reached through the Claude Code CLI (`claude -p`, Prakash's login,
no API key). It never touches the page; DOMPilot does. Closed loop, every step:

    page -> elements -> PLANNER: next step command (plain English, like a person would say)
         -> DOMPILOT decides: confident -> act (fast path)
                              unsure    -> defer: planner hears why + top candidates and
                                           either rephrases or names the element by number
                                           (slow path, counted separately)
    until the planner says done, or --max-steps.

At the end it prints how many steps DOMPilot handled alone vs. needed the planner's help.
Run it only on sites made for automation practice unless you mean every click.
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extractor import extract, normalize_url, safe_extract                                         # noqa: E402
from runtime import DEFAULT_CKPT, UA, Runtime                            # noqa: E402

MAX_SHOWN = 200          # elements shown to the planner per page (prompt size)
SYSTEM = """You plan a web task for a small executor model, one step at a time.
Each turn you get: the user's goal, the current page (address and title), the page's
interactive elements as [number] role "label", the steps already done, and sometimes
feedback from the executor.

Reply with the ONE next step as a short plain-English command that names the element by
its label, exactly as written in the list. Examples of the style:
  click Sign in
  type tomsmith into the Username field
  select Economy from Cabin class
  check Remember me
  open the Pricing page
Rules:
- One action per command. The executor can click, type into a field, or select an option.
- Put the exact text to type or select in the command. No quotes, no element numbers.
- Never write conditions, waiting or checking ("if ...", "wait for ...", "check whether ...").
  The executor cannot look or wait; you see the page in the element list each turn.
- For "the first result" and similar, name that result by its exact label from the list.
- If the executor was unsure, read its feedback: rephrase more specifically, or set
  "element" to the number of the element you mean (from the list).
- When the goal is complete (check the page and the steps done), set done to true.
- If the goal cannot be done on this page, set done to true and explain in "note"."""
SCHEMA = {"type": "object",
          "properties": {"done": {"type": "boolean"}, "command": {"type": "string"},
                         "element": {"type": "integer"}, "note": {"type": "string"}},
          "required": ["done", "command"]}


def ask_planner(prompt: str, model: str) -> tuple[dict, float]:
    """One planner call through `claude -p`: no tools, no plugins/hooks, structured JSON."""
    exe = shutil.which("claude")
    if exe is None:
        raise RuntimeError("`claude` CLI not found on PATH")
    cmd = [exe, "-p", "--model", model, "--tools", "", "--setting-sources", "local",
           "--strict-mcp-config", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", SYSTEM, "--json-schema", json.dumps(SCHEMA)]
    t0 = time.perf_counter()
    out = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=180)
    secs = time.perf_counter() - t0
    try:
        data = json.loads(out.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"planner returned no JSON: {out.stdout[:300]} {out.stderr[:300]}")
    if data.get("is_error") or not data.get("structured_output"):
        raise RuntimeError(f"planner error: {data.get('result')}")
    return data["structured_output"], secs


def elements_text(url: str, title: str, elements) -> str:
    """The page as the planner sees it (also used by server.py, which has no Playwright page)."""
    lines = [f'[{e.index}] {e.role} "{e.label}"' for e in elements[:MAX_SHOWN]]
    more = f"\n... {len(elements) - MAX_SHOWN} more elements not shown" if len(elements) > MAX_SHOWN else ""
    return f"Page: {url} | title: {title}\nElements ({len(elements)}):\n" + "\n".join(lines) + more


def page_text(page, elements) -> str:
    return elements_text(page.url, page.title(), elements)


def run(url: str, goal: str, max_steps: int, model: str, show: bool, ckpt: Path, screenshot: str | None,
        verify=None, rt=None, pure=False, on_page=None):
    """verify(page) -> bool: independent check of the end state (used by e2e_tasks.py).
    pure=True: baseline "LLM agent" - the LLM picks every element itself (by number); DOMPilot
    only reads op + value from its command. on_page(page): hook, e.g. to record visited URLs."""
    from playwright.sync_api import sync_playwright

    rt = rt or Runtime(ckpt)
    rt.history = []
    done_steps, log = [], []
    stats = {"fast": 0, "slow": 0, "planner_calls": 0, "planner_s": 0.0, "model_ms": 0, "agree": 0, "compared": 0}
    feedback = ""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not show, args=["--disable-http2"], slow_mo=300 if show else 0)
        page = browser.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        if on_page:
            on_page(page)
        page.goto(normalize_url(url), wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1000)
        finished, note = False, ""
        for turn in range(1, max_steps * 2 + 1):          # defers cost turns too
            if len(done_steps) >= max_steps:
                note = f"stopped after {max_steps} steps"
                break
            elements = safe_extract(page)
            prompt = (f"Goal: {goal}\n\n{page_text(page, elements)}\n\nSteps done so far:\n"
                      + ("\n".join(f"{i}. {s}" for i, s in enumerate(done_steps, 1)) or "none")
                      + (f"\n\nExecutor feedback: {feedback}" if feedback else ""))
            plan, secs = ask_planner(prompt, model)
            stats["planner_calls"] += 1
            stats["planner_s"] += secs
            if plan.get("done"):
                finished, note = True, plan.get("note", "")
                print(f"[planner] DONE  {note}  ({secs:.1f} s)")
                break
            command = plan["command"].strip()
            chosen = plan.get("element")
            print(f"[planner] {command}" + (f"  (chose element [{chosen}])" if chosen is not None else "")
                  + f"  ({secs:.1f} s)")

            if pure and (chosen is None or not 0 <= chosen < len(elements)):
                feedback = "give the number of the element in the 'element' field"
                continue
            if chosen is not None and (feedback or pure) and 0 <= chosen < len(elements):
                r = rt.decide_on(command, elements[chosen])          # slow path (always, if pure)
            else:
                r = rt.decide(page, command, elements)               # fast path
                stats["model_ms"] += r.get("model_ms", 0)
            if r["status"] != "act":
                cands = "; ".join(f'[{e.index}] {e.role} "{e.label[:40]}" ({p:.0%})' for e, p in r.get("top", []))
                feedback = (f'unsure about "{command}": {r["reason"]} (confidence {r.get("confidence", 0):.2f}). '
                            f"Top candidates: {cands}")
                print(f"  [DOMPilot] DEFER  {r['reason']}")
                continue
            e = r["element"]
            if chosen is not None and not r.get("chosen_by"):      # planner named one, DOMPilot chose alone
                stats["compared"] += 1
                stats["agree"] += int(e.index == chosen)
            what = f'{r["op"]} {e.role} "{e.label[:50]}"' + (f' = {r["value"]}' if r["op"] != "CLICK" else "")
            path = "planner-chosen" if r.get("chosen_by") else f"confidence {r['confidence']:.2f}"
            print(f"  [DOMPilot] ACT    {what}  ({path})")
            try:
                rt.act(page, r)
            except Exception as ex:
                feedback = f'the action for "{command}" failed: {type(ex).__name__}'
                print(f"  [DOMPilot] action failed: {type(ex).__name__}")
                continue
            stats["slow" if r.get("chosen_by") else "fast"] += 1
            done_steps.append(f"{command} -> {what}")
            feedback = ""
        if screenshot:
            page.screenshot(path=screenshot)
        final_url = page.url
        verified = None
        if verify is not None:
            try:
                verified = bool(verify(page))
            except Exception:
                verified = False
        browser.close()

    n = stats["fast"] + stats["slow"]
    print(f"\n{'finished' if finished else 'not finished'}: {n} actions "
          f"({stats['fast']} by DOMPilot alone, {stats['slow']} needed the planner to pick) | "
          f"{stats['planner_calls']} planner calls, {stats['planner_s']:.0f} s planner, "
          f"{stats['model_ms'] / 1000:.1f} s DOMPilot | DOMPilot picked the planner's element {stats['agree']}/{stats['compared']} | now at {final_url}" + (f" | {note}" if note else ""))
    stats.update(finished=finished, verified=verified, final_url=final_url, note=note)
    return finished, stats


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot + LLM planner: one sentence -> done")
    ap.add_argument("url")
    ap.add_argument("goal", help='e.g. "log in as tomsmith with password ... and then log out"')
    ap.add_argument("--max-steps", type=int, default=10)
    ap.add_argument("--planner-model", default="haiku", help="model alias for claude -p")
    ap.add_argument("--ckpt", default=str(DEFAULT_CKPT))
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--screenshot")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    run(args.url, args.goal, args.max_steps, args.planner_model, args.show, Path(args.ckpt), args.screenshot)


if __name__ == "__main__":
    main()
