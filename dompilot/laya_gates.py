r"""
E27: Laya on live pages - accuracy on the live suites and its act / found gates (Laya's version of E16).

    .venv\Scripts\python dompilot\laya_gates.py              (dev 25 + fresh 21 cases; pages only read)

present = each case's command on its own page (live_eval.check decides right / wrong)
absent  = each case's command on a page of ANOTHER site (the element is not there)
Signals per decision: confidence (Laya's p(element), duplicates of the same link added up) and top_logit
(Laya's raw score of its best element). Writes checkpoints/laya-browser/laya_gates.jsonl and proposes
tau / act_logit / found_logit (same roles as runtime.ACT_LOGIT / FOUND_LOGIT for MiniLM):
  act_logit   = highest value that keeps >= 95% of right present picks   (block absent where possible)
  found_logit = lowest value above every absent probe (no false "found"), if present picks clear it
  tau         = lowest confidence where right picks are >= 95% of acted present cases
"""
import json
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extractor import extract                                            # noqa: E402
from live_eval import UA, check                                          # noqa: E402
from runtime import DEFAULT_CKPT, Runtime                                # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CASES = [ROOT / "tests" / "live_cases.json", ROOT / "tests" / "live_cases_fresh.json"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    from playwright.sync_api import sync_playwright
    cases = []
    for f in CASES:
        for c in json.load(open(f, encoding="utf-8")):
            cases.append({**c, "suite": f.stem})
    pages = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-http2"])
        for url in dict.fromkeys(c["url"] for c in cases):
            page = browser.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1500)
                pages[url] = (extract(page), page.url, page.title(), " ".join(page.inner_text("body").split()))
            except Exception as e:
                print(f"page error {url}: {type(e).__name__}")
            page.close()
        browser.close()

    rt = Runtime(DEFAULT_CKPT)
    urls = list(pages)
    rows = []

    def run(c, url, kind):
        els, u, title, text = pages[url]
        rt.history, rt.page_url, rt.page_title, rt.page_text = [], u, title, text
        r = rt.decide(None, c["cmd"], els)
        ok, why = check(c, r["element"], r) if kind == "present" else (False, "absent")
        rows.append({"suite": c["suite"], "kind": kind, "cmd": c["cmd"], "url": url, "ok": int(ok), "why": why,
                     "op": r["op"], "pick": r["element"].label[:40], "value": r.get("value", ""),
                     "confidence": r["confidence"], "top_logit": r["top_logit"], "status": r["status"],
                     "ms": r["model_ms"]})
        x = rows[-1]
        print(f'{kind:7} {"PASS" if ok else "fail":4} {c["cmd"][:44]:44} -> {x["op"]:6} {x["pick"][:28]!r:30} '
              f'conf {x["confidence"]:.2f} logit {x["top_logit"]:6.2f} {x["status"]} {x["ms"]} ms', flush=True)

    for c in cases:
        if c["url"] not in pages:
            continue
        run(c, c["url"], "present")
        host = urlparse(c["url"]).netloc
        other = [u for u in urls if urlparse(u).netloc != host]
        if other:
            run(c, other[hash(c["cmd"]) % len(other)], "absent")

    out = DEFAULT_CKPT / "laya_gates.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")

    pres = [r for r in rows if r["kind"] == "present"]
    absn = [r for r in rows if r["kind"] == "absent"]
    by = defaultdict(list)
    for r in pres:
        by[r["suite"]].append(r["ok"])
    for s, v in by.items():
        print(f"{s}: {sum(v)}/{len(v)} right element+op+value (gates ignored)")
    right = sorted(r["top_logit"] for r in pres if r["ok"])
    act_logit = right[int(0.05 * len(right))] if right else 0.0
    found_logit = max(r["top_logit"] for r in absn) + 0.01 if absn else 0.0
    confs = sorted({r["confidence"] for r in pres})
    tau = next((t for t in confs if (lambda a: a and sum(r["ok"] for r in a) / len(a) >= 0.95)(
        [r for r in pres if r["confidence"] >= t])), 1.0)
    print(f"\npresent right: logit min {min(right):.2f} median {right[len(right) // 2]:.2f} | "
          f"absent: logit max {max(r['top_logit'] for r in absn):.2f}, median {sorted(r['top_logit'] for r in absn)[len(absn) // 2]:.2f}")
    print(f"proposed: tau {tau:.3f} | act_logit {act_logit:.2f} (absent blocked {sum(r['top_logit'] < act_logit for r in absn)}/{len(absn)}) "
          f"| found_logit {found_logit:.2f} (right present above it {sum(x >= found_logit for x in right)}/{len(right)})")
    print(f"median model time {sorted(r['ms'] for r in rows)[len(rows) // 2]} ms")
    (DEFAULT_CKPT / "laya_gates_proposed.json").write_text(json.dumps(
        {"tau": tau, "act_logit": act_logit, "found_logit": found_logit}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
