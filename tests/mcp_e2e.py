r"""
End-to-end check of the DOMPilot MCP server: real browser + Laya, a local test app (tests/fixtures/mini_app)
served on localhost, talked to over stdio exactly like Claude Code would.
    .venv\Scripts\python tests\mcp_e2e.py
"""
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_mcp_server import SERVER                                          # noqa: E402,F401
import os, subprocess                                                        # noqa: E401,E402

APP = ROOT / "tests" / "fixtures" / "mini_app"
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(APP))
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
BASE = f"http://localhost:{httpd.server_address[1]}"

p = subprocess.Popen([sys.executable, str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=open(ROOT / "runs_e2e_stderr.log", "w", encoding="utf-8"))
n = 0
def request(method, params=None):
    global n
    n += 1
    p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params or {}}) + "\n").encode())
    p.stdin.flush()
    while True:
        msg = json.loads(p.stdout.readline())
        if msg.get("id") == n:
            return msg
def tool(name, **a):
    r = request("tools/call", {"name": name, "arguments": a})["result"]
    return json.loads(r["content"][0]["text"]) if not r["isError"] else {"tool_error": r["content"][0]["text"]}
def show(tag, r):
    keep = {k: r.get(k) for k in ("verdict", "dompilot_status", "message", "expect_found", "stats", "problems")}
    print(f"\n== {tag}\n" + json.dumps(keep, indent=1, ensure_ascii=False), flush=True)
    if r.get("verdict") != "passed" and r.get("last_elements"):
        print("   last elements:", r["last_elements"][:12])

sys.stdout.reconfigure(encoding="utf-8")
request("initialize", {"protocolVersion": "2025-06-18"})
LOGIN = 'type "demo" into "Username"\ntype "demo123" into "Password"\nclick "Log in"'
show("1 program, llm_help off: log in", tool("dompilot_run_program", url=BASE, program=LOGIN,
     expect_text="Welcome, demo", llm_help=False, wait_s=240))
show("2 program, llm_help off: a line that cannot work", tool("dompilot_run_program", url=BASE,
     program=LOGIN + '\nclick "Wishlist"', expect_text="Thank you", llm_help=False, wait_s=240))
show("3 program: buy two items (irreversible allowed)", tool("dompilot_run_program", url=BASE,
     program=LOGIN + '\nclick "Add to cart" near "Blue Mug"\nclick "Add to cart" near "Green Plant"\nclick "Checkout"',
     expect_text="Thank you for your order of 2 item(s)", llm_help=False, allow_irreversible=True, wait_s=240))
show("4 run_test (planner writes it)", tool("dompilot_run_test", url=BASE,
     goal="log in as demo with password demo123, add the Red Lamp to the cart and check out",
     expect_text="Thank you for your order of 1 item(s)", allow_irreversible=True, wait_s=240))
show("5 app bug must FAIL: wrong password", tool("dompilot_run_program", url=BASE,
     program='type "demo" into "Username"\ntype "nope" into "Password"\nclick "Log in"',
     expect_text="Welcome, demo", llm_help=False, wait_s=240))
print("\nruns:", [ (r["run_id"], r["verdict"]) for r in tool("dompilot_list_runs", limit=5)["runs"]])
p.stdin.close(); p.wait(timeout=60); httpd.shutdown()
