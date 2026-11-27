r"""
E19: does `near` cut LLM calls on tasks with identical elements? (RESEARCH H19)

    .venv\Scripts\python dompilot\e19_near.py          (3 tasks x {with, without near} x 3 runs; resumable)
Results: checkpoints/run4/e19_near.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_modes import TASKS                                          # noqa: E402
from plan_run import run_task                                            # noqa: E402
from runtime import DEFAULT_CKPT, Runtime                                # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "checkpoints" / "run4" / (sys.argv[1] if len(sys.argv) > 1 else "e19_near.json")
TASK_IDS, REPS = (2, 6, 8), 3


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    res = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    rt = Runtime(DEFAULT_CKPT)
    for rep in range(REPS):
        for t in TASK_IDS:
            for near in (True, False):
                key = f"{t}:{'near' if near else 'plain'}:{rep}"
                if key in res:
                    continue
                url, goal, check = TASKS[t - 1]
                log = []
                holder = {}

                def verify(page):
                    holder["ok"] = bool(check(page, []))
                    return holder["ok"]
                try:
                    r = run_task(url, goal, rt=rt, verify=verify, say=log.append, near=near, max_actions=15)
                    s = r["stats"]
                    row = {"verified": holder.get("ok", False), "llm_calls": s["llm_calls"], "actions": s["actions"],
                           "fast": s["fast"], "slow": s["slow"], "patches": s["patches"], "seconds": s["seconds"],
                           "used_near": any(" near " in x for x in log), "log": log[-40:]}
                except Exception as e:
                    row = {"verified": False, "llm_calls": None, "error": f"{type(e).__name__}: {e}"[:200]}
                res[key] = row
                OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
                print(f"{key:14} {'PASS' if row['verified'] else 'FAIL'} calls {row.get('llm_calls')} "
                      f"actions {row.get('actions')} patches {row.get('patches')} near-used {row.get('used_near')}", flush=True)
    for cond in ("near", "plain"):
        rows = [v for k, v in res.items() if f":{cond}:" in k and v.get("llm_calls") is not None]
        if rows:
            print(f"{cond:6}: {sum(r['verified'] for r in rows)}/{len(rows)} verified | LLM calls/run "
                  f"{sum(r['llm_calls'] for r in rows) / len(rows):.2f} | patches/run {sum(r['patches'] for r in rows) / len(rows):.2f} "
                  f"| s/run {sum(r['seconds'] for r in rows) / len(rows):.0f}")


if __name__ == "__main__":
    main()
