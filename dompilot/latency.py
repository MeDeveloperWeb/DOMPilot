r"""
Phase 7: latency + accuracy, DOMPilot vs an LLM choosing the element itself, same live pages.

    .venv\Scripts\python dompilot\latency.py            (run with nothing else busy on the CPU)

For every case in tests/live_cases.json (25 step commands on 9 sites, pages only read):
  DOMPilot : runtime path (shortlist if > 50 elements, model, calibrated confidence)
  LLM      : claude -p (Haiku 5.5, no tools) gets the command + the numbered element list and
             returns the element number, op and value. Wall time includes CLI start-up;
             "api" = the model call alone (duration_api_ms reported by the CLI).
Both checked with live_eval.check (role + label + op + value).
Note: the live suite is a dev set for DOMPilot (it guided fixes), not for the LLM.
"""

import json
import shutil
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extractor import extract                                            # noqa: E402
from live_eval import check                                              # noqa: E402
from runtime import UA, Runtime                                          # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = ("You operate a web page. Given a command and the page's interactive elements as "
          "[number] role \"label\", return the element the command means, the operation "
          "(CLICK, TYPE or SELECT) and the value to type or select (empty for CLICK).")
SCHEMA = {"type": "object", "properties": {"element": {"type": "integer"},
                                           "op": {"type": "string", "enum": ["CLICK", "TYPE", "SELECT"]},
                                           "value": {"type": "string"}},
          "required": ["element", "op", "value"]}


def llm_choose(command: str, elements) -> tuple[dict, float, float]:
    shown = "\n".join(f'[{e.index}] {e.role} "{e.label}"' for e in elements)
    cmd = [shutil.which("claude"), "-p", "--model", "haiku", "--tools", "", "--setting-sources", "local",
           "--strict-mcp-config", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", SYSTEM, "--json-schema", json.dumps(SCHEMA)]
    t0 = time.perf_counter()
    out = subprocess.run(cmd, input=f"Command: {command}\n\nElements:\n{shown}", capture_output=True,
                         text=True, encoding="utf-8", timeout=180)
    wall = time.perf_counter() - t0
    data = json.loads(out.stdout)
    return data.get("structured_output") or {}, wall, data.get("duration_api_ms", 0) / 1000


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    from playwright.sync_api import sync_playwright

    cases = json.load(open(ROOT / "tests" / "live_cases.json", encoding="utf-8"))
    by_url = defaultdict(list)
    for c in cases:
        by_url[c["url"]].append(c)
    rt = Runtime()
    rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-http2"])
        for url, group in by_url.items():
            page = browser.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1500)
            t0 = time.perf_counter()
            elements = extract(page)
            extract_ms = (time.perf_counter() - t0) * 1000
            rt.decide(page, group[0]["cmd"], elements)                     # warm-up, not timed
            for c in group:
                rt.history = []
                t0 = time.perf_counter()
                r = rt.decide(page, c["cmd"], elements)
                dp_ms = (time.perf_counter() - t0) * 1000
                dp_ok, _ = check(c, r["element"], {"op": r["op"], "value": r["value"]})
                ans, wall, api = llm_choose(c["cmd"], elements)
                i = ans.get("element", -1)
                llm_ok = 0 <= i < len(elements) and check(c, elements[i], {"op": ans.get("op", ""), "value": ans.get("value", "")})[0]
                rows.append({"cmd": c["cmd"], "n": len(elements), "extract_ms": extract_ms, "dp_ms": dp_ms,
                             "dp_ok": dp_ok, "dp_act": r["status"] == "act", "llm_s": wall, "llm_api_s": api,
                             "llm_ok": llm_ok})
                print(f"{'ok' if dp_ok else 'XX'} {dp_ms:6.0f} ms | LLM {'ok' if llm_ok else 'XX'} {wall:5.1f} s "
                      f"(api {api:4.1f} s) | {len(elements):4d} el | {c['cmd'][:50]}", flush=True)
            page.close()
        browser.close()

    med = lambda k: statistics.median(r[k] for r in rows)
    p90 = lambda k: sorted(r[k] for r in rows)[int(0.9 * (len(rows) - 1))]
    n = len(rows)
    print(f"\n{n} commands on {len(by_url)} sites")
    print(f"DOMPilot : accuracy {sum(r['dp_ok'] for r in rows)}/{n} | decide median {med('dp_ms'):.0f} ms, "
          f"p90 {p90('dp_ms'):.0f} ms (+ extract median {med('extract_ms'):.0f} ms) | would act alone on "
          f"{sum(r['dp_act'] for r in rows)}/{n}")
    print(f"LLM      : accuracy {sum(r['llm_ok'] for r in rows)}/{n} | wall median {med('llm_s'):.1f} s, "
          f"p90 {p90('llm_s'):.1f} s | model call alone median {med('llm_api_s'):.1f} s")
    out = ROOT / "checkpoints" / "run4" / "latency.json"
    out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
