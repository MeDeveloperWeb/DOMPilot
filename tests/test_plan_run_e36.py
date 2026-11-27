r"""
RESEARCH E36: the browser and planner side of the robustness fixes. No browser, no model, no LLM:
a fake Playwright page and a ClaudePlanner whose CLI call is replaced.
    .venv\Scripts\python -m pytest tests\test_plan_run_e36.py -q
"""

import ast
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
import plan_run                                                            # noqa: E402
from plan_run import ClaudePlanner, PlaywrightEnv                          # noqa: E402


class FakePage:
    url = "https://www.youtube.com/results?search_query=cat+videos"

    def __init__(self):
        self.calls = []

    def reload(self, **kw):
        self.calls.append(("reload", kw.get("wait_until")))

    def wait_for_load_state(self, state, timeout=0):
        self.calls.append(("load", state))
        raise TimeoutError("YouTube never goes quiet")                     # must not escape

    def wait_for_timeout(self, ms):
        self.calls.append(("wait", ms))


def test_reload_loads_the_page_again_and_forgets_the_old_read():
    page = FakePage()
    env = PlaywrightEnv(page, rt=None)
    env._cache, env._read_at = ["stale element list"], 1e12
    env.reload()
    assert env._cache is None                                              # the next observe() reads again
    assert page.calls[0] == ("reload", "domcontentloaded") and ("load", "networkidle") in page.calls


def planner(monkeypatch, **kw):
    monkeypatch.setattr(plan_run.shutil, "which", lambda name: "claude")
    p = ClaudePlanner(**kw)
    asked = []
    monkeypatch.setattr(p, "_ask", lambda prompt: asked.append(prompt) or 'done "x"')
    return p, asked


def test_patch_prompt_offers_done_but_not_report(monkeypatch):
    # audit x8: patch replies answered with report, although the patch prompt already has the page
    p, asked = planner(monkeypatch)
    p.patch(goal="add the lamp", log=[], program='-> click "Lamp"', failing='click "Lamp"',
            error="DOMPilot is unsure", page="Page: http://shop | title: Shop\nElements (1):\n[0] link \"Home\"")
    prompt = asked[0]
    assert "use report" not in prompt.replace("do not use report", "")
    assert "done" in prompt.split("Write ONLY")[1]


def test_mcp_run_test_uses_the_default_planner_without_if_text(monkeypatch):
    # E23 refuted `if text` (guessed confirmation texts, re-submitted forms); mcp_server re-enabled it
    tree = ast.parse((ROOT / "dompilot" / "mcp_server.py").read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "ClaudePlanner"]
    assert calls, "mcp_server no longer builds a ClaudePlanner"
    assert not any(k.arg == "if_text" for c in calls for k in c.keywords)
    p, _ = planner(monkeypatch)
    assert "if text" not in p.system


def test_the_default_prompt_still_says_end_with_done(monkeypatch):
    # review of E36: the done rule shared a line with the `if text` advice, so dropping one dropped both,
    # and mcp run_test without expect_text passes only on done
    p, _ = planner(monkeypatch)
    assert 'End with done "<summary>" when the goal will be complete.' in p.system
    assert "To verify the outcome" not in p.system and "report: use if text" not in p.system
    full, _ = planner(monkeypatch, if_text=True)
    assert "End with done" in full.system and 'use if text "<words you expect to see>"' in full.system


def test_mcp_result_reports_the_lines_read_differently(tmp_path):
    # review of E36: a caller's `if found "X" near "Y":` is checked without the anchor - say so in the result.
    # In a child process: importing mcp_server takes over fd 0 / 1 (the protocol's pipes)
    code = r"""
import json, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import mcp_server
trace = SimpleNamespace(log=[], dir=Path(sys.argv[2]), final=None, reads=[])
job = {"run_id": "r1", "expect_text": ""}
fix = {"line": 2, "written": 'if found "Remove" near "Jacket":', "read_as": 'if found "Remove":'}
r = {"status": "done", "message": "ok", "stats": {"actions": 1, "fast": 1, "slow": 0, "llm_calls": 0},
     "parse_fixes": [fix]}
Path(sys.argv[3]).write_text(json.dumps([mcp_server.Runs._result(job, trace, x) for x in (r, dict(r, parse_fixes=[]))]))
"""
    out = tmp_path / "out.json"
    subprocess.run([sys.executable, "-c", code, str(ROOT / "dompilot"), str(tmp_path), str(out)],
                   check=True, timeout=120, capture_output=True, stdin=subprocess.DEVNULL)
    with_fix, without = json.loads(out.read_text())
    assert with_fix["parse_fixes"] == ['line 2: read \'if found "Remove" near "Jacket":\' as \'if found "Remove":\'']
    assert "parse_fixes" not in without
