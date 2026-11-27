"""E31: rerun the S2 captions task, logging each fresh page read (player-frame elements)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dompilot")); sys.path.insert(0, str(ROOT / "tests"))
import plan_run                                                                # noqa: E402
import e31_captions_task as t                                                  # noqa: E402

orig = plan_run.PlaywrightEnv.observe
def observe(self):
    fresh = self._cache is None
    els = orig(self)
    if fresh:
        fr = [e.label[:18] for e in els if e.frame]
        print(f"      [read] {len(els)} elements; player frame {len(fr)}: {fr[:12]}", flush=True)
    return els
plan_run.PlaywrightEnv.observe = observe
sys.argv = [sys.argv[0], sys.argv[1], "play solo leveling season 2 episode 3 with thai captions", "s2_diag"]
t.main()
