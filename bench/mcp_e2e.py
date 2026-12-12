r"""
E52: DOMPilot through MCP with the CALLER as the planner - the real server (real Laya, real browser), driven over
stdio exactly as an outside agent would: open, act step by step, close with goal_achieved, then open the same goal
again and replay the remembered program. Memory and runs go to a scratch folder (the real site memory is untouched).

    .venv\Scripts\python bench\mcp_e2e.py            -> bench/results/e52_mcp_e2e.json
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "dompilot" / "mcp_server.py"


class Client:
    def __init__(self, env):
        self.p = subprocess.Popen([sys.executable, str(SERVER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=open(env["DOMPILOT_RUNS"] + "/server.log", "w", encoding="utf-8"), env=env)
        self.n = 0

    def request(self, method, params=None):
        self.n += 1
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method,
                                        "params": params or {}}) + "\n").encode())
        self.p.stdin.flush()
        while True:
            msg = json.loads(self.p.stdout.readline())
            if msg.get("id") == self.n:
                return msg

    def tool(self, name, **args):
        t0 = time.monotonic()
        r = self.request("tools/call", {"name": name, "arguments": args})["result"]
        text = r["content"][0]["text"]
        out = json.loads(text) if not r["isError"] else {"error": text}
        out["_seconds"] = round(time.monotonic() - t0, 1)
        return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    spec = importlib.util.spec_from_file_location("serve", ROOT / "bench" / "local" / "serve.py")
    serve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve)
    servers, port = serve.start(0)
    scratch = Path(tempfile.mkdtemp(prefix="dompilot_mcp_e2e_"))
    env = dict(os.environ, DOMPILOT_RUNS=str(scratch), DOMPILOT_MEMORY_DIR=str(scratch / "memory"),
               DOMPILOT_THREADS=os.environ.get("DOMPILOT_THREADS", "6"))
    c = Client(env)
    c.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "e2e"}})
    shop = f"http://localhost:{port}/shop/"
    log = []

    def step(name, **args):
        r = c.tool(name, **args)
        short = {k: v for k, v in r.items() if k not in ("elements", "page")}
        if "page" in r:
            short["page_url"] = r["page"].get("url")
        log.append({"tool": name, "args": args, "reply": short})
        print(f"{name:20} {r['_seconds']:6.1f}s  {json.dumps(short, ensure_ascii=False)[:300]}", flush=True)
        return r

    # 1) the agent plans, step by step (one unquoted step on purpose)
    goal = "search for running shoes and open the Nike Revolution 7"
    o = step("dompilot_open", url=shop, goal=goal)
    a1 = step("dompilot_act", command='type "running shoes" into "Search"\nclick "Search"')
    a2 = step("dompilot_act", command="click Nike Revolution 7")
    pg = step("dompilot_read_page", text_chars=300)
    ok1 = "Revolution 7" in (pg.get("title", "") + pg.get("text_start", ""))
    step("dompilot_close", goal_achieved=ok1)

    # 2) a step DOMPilot cannot do: it must say so, not click something else
    step("dompilot_open", url=shop)
    bad = step("dompilot_act", command='click "Gift wrapping for pets"')
    step("dompilot_close")

    # 3) same goal again: the memory's program comes back; the agent replays it in one call
    o2 = step("dompilot_open", url=shop, goal=goal)
    remembered = o2.get("remembered_program")
    rep = step("dompilot_act", command=remembered) if remembered else {"status": "no memory"}
    pg2 = step("dompilot_read_page", text_chars=300)
    ok2 = "Revolution 7" in (pg2.get("title", "") + pg2.get("text_start", ""))
    step("dompilot_close", goal_achieved=ok2)

    summary = {"first_run_ok": ok1, "first_run_steps": [a1.get("status"), a2.get("status")],
               "first_run_seconds": round(a1["_seconds"] + a2["_seconds"], 1),
               "unknown_element_refused": bad.get("status") == "failed" and not bad.get("did"),
               "remembered_program": remembered, "replay_ok": ok2, "replay_status": rep.get("status"),
               "replay_seconds": rep.get("_seconds"), "open_seconds_first": o["_seconds"]}
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    out = ROOT / "bench" / "results" / "e52_mcp_e2e.json"
    out.write_text(json.dumps({"summary": summary, "log": log}, indent=1, ensure_ascii=False), encoding="utf-8")
    c.p.stdin.close()
    c.p.wait(timeout=60)
    serve.stop(servers)


if __name__ == "__main__":
    main()
