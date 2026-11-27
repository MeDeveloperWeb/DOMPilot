r"""
Live test suite: fixed commands on real pages, each with a known right answer.

    .venv\Scripts\python dompilot\live_eval.py --ckpt checkpoints/run2/checkpoints/best.pt

Cases live in tests/live_cases.json. A case passes when the chosen element has the
expected role and label, the op matches, and (for TYPE/SELECT) the value matches.
Pages are only read, never clicked.
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import make_instruction                                   # noqa: E402
from extractor import extract                                            # noqa: E402
from predict import element_lines, is_virtual, load, predict             # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def check(case: dict, el, action: dict) -> tuple[bool, str]:
    label = el.label.lower()
    wanted = [w.lower() for w in case["label"]]
    label_ok = (label in wanted) if case.get("label_exact") else any(w in label for w in wanted)
    if el.role != case["role"] or not label_ok:
        return False, "element"
    if action["op"] != case["op"]:
        return False, "op"
    if "value" in case and action["value"].strip().lower() != case["value"].lower():
        return False, "value"
    return True, ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--cases", default=str(ROOT / "tests" / "live_cases.json"))
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    from playwright.sync_api import sync_playwright

    cases = json.load(open(args.cases, encoding="utf-8"))
    by_url = defaultdict(list)
    for c in cases:
        by_url[c["url"]].append(c)

    model, collate, _ = load(Path(args.ckpt))
    virtual = is_virtual(Path(args.ckpt))      # v1.5: + done/none candidates, as in training
    results, times = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-http2"])
        for url, group in by_url.items():
            page = browser.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1500)
                elements = extract(page)
            except Exception as e:                                   # site down / blocked
                for c in group:
                    results.append((c, False, f"page error: {type(e).__name__}", None, None))
                page.close()
                continue
            page.close()
            lines = element_lines(elements)
            if virtual:
                n = len(lines)
                lines = lines + [f'[{n}] done "the goal is already complete"', f'[{n + 1}] none "nothing on this page matches"']
            for c in group:
                t0 = time.perf_counter()
                action, _ = predict(model, collate, make_instruction(c["cmd"], []), lines)
                times.append(time.perf_counter() - t0)
                if action["target"] >= len(elements):          # v1.5 answered done / none
                    ok, why = False, "said " + lines[action["target"]].split()[1]
                else:
                    ok, why = check(c, elements[action["target"]], action)
                results.append((c, ok, why, lines[action["target"]], action))
        browser.close()

    passed = sum(ok for _, ok, *_ in results)
    for c, ok, why, line, action in results:
        mark = "PASS" if ok else f"FAIL ({why})"
        got = f'{action["op"]} {line}' + (f' value={action["value"]!r}' if action and action["value"] else "") if action else ""
        print(f"{mark:16} {c['cmd'][:48]:48} -> {got}")
    print(f"\nlive suite: {passed}/{len(results)} passed  |  model time avg {sum(times) / len(times) * 1000:.0f} ms")


if __name__ == "__main__":
    main()
