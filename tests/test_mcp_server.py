r"""
The DOMPilot MCP server's protocol, over real stdio, in fake mode (no browser, no model).
    .venv\Scripts\python -m pytest tests\test_mcp_server.py -q
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "dompilot" / "mcp_server.py"


class Client:
    def __init__(self, runs_dir, fake_s="0.2"):
        env = dict(os.environ, DOMPILOT_MCP_FAKE="1", DOMPILOT_MCP_FAKE_S=fake_s, DOMPILOT_RUNS=str(runs_dir))
        self.p = subprocess.Popen([sys.executable, str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env)
        self.n = 0
        self.raw: list[str] = []

    def request(self, method, params=None):
        self.n += 1
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                        "params": params or {}}) + "\n").encode())
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline().decode()
            assert line, "server closed stdout"
            self.raw.append(line)
            msg = json.loads(line)                     # every stdout line must be protocol JSON
            if msg.get("id") == self.n:
                return msg

    def tool(self, name, **args):
        r = self.request("tools/call", {"name": name, "arguments": args})["result"]
        return r, (json.loads(r["content"][0]["text"]) if not r["isError"] else r["content"][0]["text"])

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=10)
        return self.p.stderr.read().decode()


@pytest.fixture()
def client(tmp_path):
    c = Client(tmp_path)
    init = c.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "test", "version": "0"}})
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert "tools" in init["result"]["capabilities"]
    c.p.stdin.write(b'{"jsonrpc": "2.0", "method": "notifications/initialized"}\n')
    yield c
    c.close()


def test_lists_the_tools_with_schemas(client):
    tools = client.request("tools/list")["result"]["tools"]
    assert {t["name"] for t in tools} == {"dompilot_run_test", "dompilot_run_program", "dompilot_get_run",
                                         "dompilot_list_runs", "dompilot_open", "dompilot_act",
                                         "dompilot_read_page", "dompilot_close"}
    act = next(t for t in tools if t["name"] == "dompilot_act")
    assert "THE PLAN LANGUAGE" in act["description"] and act["inputSchema"]["required"] == ["command"]
    prog = next(t for t in tools if t["name"] == "dompilot_run_program")
    assert "THE PLAN LANGUAGE" in prog["description"]           # the caller learns the language here
    assert prog["inputSchema"]["required"] == ["url", "program"]


def test_run_test_passes_only_when_expect_text_is_on_the_page(client, tmp_path):
    _, ok = client.tool("dompilot_run_test", url="localhost:3000", goal="log in", expect_text="Welcome back")
    assert ok["verdict"] == "passed" and ok["expect_found"] is True and "warning" not in ok
    _, bad = client.tool("dompilot_run_test", url="localhost:3000", goal="log in", expect_text="Order placed")
    assert bad["verdict"] == "failed" and bad["expect_found"] is False
    assert (tmp_path / ok["run_id"] / "trace.json").exists()
    assert len((tmp_path / "index.jsonl").read_text().splitlines()) == 2


def test_no_expect_text_warns(client):
    _, r = client.tool("dompilot_run_program", url="http://localhost:3000", program='click "Login"')
    assert r["verdict"] == "passed" and "warning" in r


def test_bad_input_is_a_tool_error_not_a_crash(client):
    r, text = client.tool("dompilot_run_program", url="http://localhost:3000", program="  ")
    assert r["isError"] and "program is empty" in text
    r, text = client.tool("dompilot_run_test", url="file:///C:/x.html", goal="x")
    assert r["isError"] and "http(s)" in text
    assert client.request("no/such/method")["error"]["code"] == -32601


def test_slow_run_returns_running_then_get_run_waits(tmp_path):
    c = Client(tmp_path, fake_s="2.5")
    c.request("initialize", {"protocolVersion": "2024-11-05"})
    _, r = c.tool("dompilot_run_test", url="localhost", goal="x", expect_text="Welcome", wait_s=0)
    assert r["state"] in ("queued", "running")
    assert c.request("ping")["result"] == {}                  # the server still answers meanwhile
    _, done = c.tool("dompilot_get_run", run_id=r["run_id"], wait_s=30)
    assert done["state"] == "done" and done["verdict"] == "passed"
    _, full = c.tool("dompilot_get_run", run_id=r["run_id"], details=True)
    assert "log" in full and "steps" in full
    _, runs = c.tool("dompilot_list_runs", limit=5)
    assert runs["runs"][0]["run_id"] == r["run_id"]
    stderr = c.close()
    assert "noise from a library" in stderr and "raw noise on fd 1" in stderr   # printed, but not on stdout
    assert not any("noise" in line for line in c.raw)


def test_step_by_step_session_the_caller_plans(client):
    # E52: the calling agent is the planner - open, act, read, close; no session -> a clear error
    res, err = client.tool("dompilot_act", command='click "Add to basket"')
    assert res["isError"] and "dompilot_open first" in err
    _, opened = client.tool("dompilot_open", url="localhost:3000", goal="add the lamp to the basket")
    assert opened["session"] == "open" and opened["elements"]
    _, acted = client.tool("dompilot_act", command="click Add to basket")
    assert acted["status"] == "ok" and acted["quoted"] == ["'click Add to basket' read as 'click \"Add to basket\"'"]
    _, page = client.tool("dompilot_read_page")
    assert page["url"].startswith("http://localhost:3000")
    _, closed = client.tool("dompilot_close", goal_achieved=True)
    assert closed["session"] == "closed"
    _, again = client.tool("dompilot_close")
    assert again["session"] == "none"


def test_quote_steps_only_touches_unquoted_simple_forms():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mcp_quote", SERVER)
    # importing the server swaps stdout/stdin; test the pure function through a copy of its source instead
    src = SERVER.read_text(encoding="utf-8")
    start, end = src.index("_QUOTE_FORMS = ["), src.index("class Session:")
    ns = {"re": __import__("re")}
    exec(src[start:end], ns)
    q = ns["quote_steps"]
    assert q("click Add to basket")[0] == 'click "Add to basket"'
    assert q("type blue lamp into Search")[0] == 'type "blue lamp" into "Search"'
    assert q("select 2 from Quantity")[0] == 'select "2" from "Quantity"'
    assert q('click "Delete" near "Ravi"') == ('click "Delete" near "Ravi"', [])
    assert q("open first result") == ("open first result", [])          # plan-language keywords stay as they are
    assert q("repeat 3:\n  click next") == ("repeat 3:\n  click next", [])
