r"""
Plan-language feature ablation: the same tasks with and without one statement in the planner's
prompt, several runs each (LLM plans vary between runs). Every run judged by its end-state check.

    .venv\Scripts\python dompilot\ablation.py --feature result --tasks 11 15 16 --out e21_result.json
    .venv\Scripts\python dompilot\ablation.py --feature near --tasks 2 6 8 --out e19c_near.json

--feature near   : `click "<what>" near "<anchor>"`           (RESEARCH E19)
--feature result : `open next result`                        (RESEARCH E21)
Task numbers = compare_modes.TASKS (1-10 E15, 11-16 loop tasks). Resumable.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_modes import TASKS                                          # noqa: E402
from plan_run import run_task                                            # noqa: E402
from runtime import DEFAULT_CKPT, Runtime                                # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feature", choices=["near", "result", "text"], required=True)
    ap.add_argument("--tasks", nargs="+", type=int, required=True)
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    out = ROOT / "checkpoints" / "run4" / args.out
    res = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    rt = Runtime(DEFAULT_CKPT)
    marker = {"near": " near ", "result": "next result", "text": "if text"}[args.feature]
    for rep in range(args.reps):
        for t in args.tasks:
            for on in (True, False):
                key = f"{t}:{'on' if on else 'off'}:{rep}"
                if key in res:
                    continue
                url, goal, check = TASKS[t - 1]
                visited, log, holder = [], [], {}

                def hook(page):
                    page.on("framenavigated", lambda f: visited.append(f.url) if f == page.main_frame else None)

                def verify(page):
                    holder["ok"] = bool(check(page, visited))
                    return holder["ok"]
                flags = {"near": {"near": on}, "result": {"next_result": on}, "text": {"if_text": on}}[args.feature]
                try:
                    r = run_task(url, goal, rt=rt, verify=verify, say=log.append, on_page=hook, max_actions=15, **flags)
                    s = r["stats"]
                    row = {"verified": holder.get("ok", False), "llm_calls": s["llm_calls"], "actions": s["actions"],
                           "fast": s["fast"], "slow": s["slow"], "patches": s["patches"], "reports": s["reports"],
                           "seconds": s["seconds"], "used": any(marker in x for x in log), "log": log[-40:]}
                except Exception as e:
                    row = {"verified": False, "llm_calls": None, "error": f"{type(e).__name__}: {e}"[:200]}
                res[key] = row
                out.write_text(json.dumps(res, indent=1), encoding="utf-8")
                print(f"{key:10} {'PASS' if row['verified'] else 'FAIL'} calls {row.get('llm_calls')} reports "
                      f"{row.get('reports')} patches {row.get('patches')} used {row.get('used')}", flush=True)
    for cond in ("on", "off"):
        rows = [v for k, v in res.items() if f":{cond}:" in k and v.get("llm_calls") is not None]
        if rows:
            n = len(rows)
            print(f"{args.feature} {cond:3}: {sum(r['verified'] for r in rows)}/{n} verified | LLM calls/run "
                  f"{sum(r['llm_calls'] for r in rows) / n:.2f} | reports/run {sum(r['reports'] for r in rows) / n:.2f} "
                  f"| patches/run {sum(r['patches'] for r in rows) / n:.2f} | s/run {sum(r['seconds'] for r in rows) / n:.0f}")


if __name__ == "__main__":
    main()
