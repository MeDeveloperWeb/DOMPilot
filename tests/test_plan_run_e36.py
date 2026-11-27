r"""
RESEARCH E36: the browser and planner side of the robustness fixes. No browser, no model, no LLM:
a fake Playwright page and a ClaudePlanner whose CLI call is replaced.
    .venv\Scripts\python -m pytest tests\test_plan_run_e36.py -q
"""

import ast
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
