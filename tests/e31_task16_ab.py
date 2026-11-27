"""E31 regression check: YouTube task 16 (the only one of the 16 with <video>), wake on vs off."""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dompilot"))
import extractor                                                              # noqa: E402
from compare_modes import TASKS, run_one                                      # noqa: E402
from runtime import DEFAULT_CKPT, Runtime                                     # noqa: E402

WAKE = "  if (globalThis.__dompilotWake()) await new Promise((r) => setTimeout(r, 120));"
ON, OFF = extractor._JS_COLLECT, extractor._JS_COLLECT.replace(WAKE, "  // wake off (A/B)")
assert ON != OFF
sys.stdout.reconfigure(encoding="utf-8")
rt = Runtime(DEFAULT_CKPT)
url, goal, check = TASKS[15]
n = int(sys.argv[1]) if len(sys.argv) > 1 else 4
rows = []
for k in range(n):
    for arm in ("on", "off"):                          # interleaved, so YouTube's mood hits both arms
        extractor._JS_COLLECT = ON if arm == "on" else OFF
        extractor._JS_WAKE = "() => globalThis.__dompilotWake ? globalThis.__dompilotWake() : 0" if arm == "on" else "() => 0"
        r = run_one("plan", url, goal, check, rt, 15)
        r["arm"] = arm
        rows.append(r)
        print(f"{arm:3} run {k + 1}: verified={r['verified']} calls={r['llm_calls']} {r['seconds']} s | {r['note'][:90]}", flush=True)
        if not r["verified"]:
            for line in r["log"]:
                print("      " + line.replace("\n", "\n      ")[:300], flush=True)
(ROOT / "checkpoints" / "laya-browser" / "e31_task16_ab.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")
