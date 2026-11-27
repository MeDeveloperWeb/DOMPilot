r"""
RESEARCH E31 / H31: Prakash's task, end to end with the plan language (Playwright, Laya, haiku planner).
Verified = the page's JW Player shows Thai captions at the end.
    .venv\Scripts\python tests\e31_captions_task.py [runs]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dompilot"))
from plan_run import run_task                                              # noqa: E402
from runtime import DEFAULT_CKPT, Runtime                                  # noqa: E402

URL = "https://animekai.be/watch/solo-leveling-season-2-arise-from-the-shadow/ep-3"
GOAL = "open solo leveling s1 e3 with thai captions"
CUR = """() => { try { const j = jwplayer(); return j.getCaptionsList()[j.getCurrentCaptions()].label; }
               catch (e) { return ''; } }"""


def captions(page):
    for f in page.frames:
        try:
            label = f.evaluate(CUR)
        except Exception:
            continue
        if label:
            return label
    return ""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    goal = sys.argv[2] if len(sys.argv) > 2 else GOAL
    tag = sys.argv[3] if len(sys.argv) > 3 else "s1"
    rt = Runtime(DEFAULT_CKPT)
    out = []
    for k in range(runs):
        seen = {}
        r = run_task(URL, goal, rt=rt, verify=lambda pg: seen.setdefault("cap", captions(pg)) == "Thai",
                     say=lambda m: print("   ", m, flush=True))
        s = r["stats"]
        row = {"goal": goal, "run": k + 1, "status": r["status"], "verified": r["verified"], "captions": seen.get("cap"),
               "url": r["url"], "llm_calls": s["llm_calls"], "actions": s["actions"], "fast": s["fast"],
               "seconds": s["seconds"]}
        print(json.dumps(row), flush=True)
        out.append(row)
    (ROOT / "checkpoints" / "laya-browser" / f"e31_captions_{tag}.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
