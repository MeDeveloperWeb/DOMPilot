r"""
DOMPilot as an MCP server (stdio), so another agent can run browser tests with DOMPilot.

    register once (Claude Code, in the project to test):
    claude mcp add dompilot -- D:\re-light\minor-project\.venv\Scripts\python.exe D:\re-light\minor-project\dompilot\mcp_server.py

Tools
    dompilot_run_test     url + goal (+ expect_text): the LLM planner writes the program, DOMPilot runs it
    dompilot_run_program  url + a plan-language program the CALLER wrote (no planner call when it works)
    dompilot_get_run      a run's result (waits for a running one), optionally with its full trace
    dompilot_list_runs    the latest runs

Every run is traced for review (RESEARCH E32): runs/<id>/trace.json (program, log, every page read with its
element list, every action), step_NN.png after each action, final.png; one line per run in runs/index.jsonl.

Runs go one at a time (one browser, one Laya model in memory). The browser is a fresh headless Chromium
profile: no cookies, no signed-in accounts. The model loads in the background when the server starts
(1-10 min; DOMPILOT_PRELOAD=0 waits for the first run) - about 1.7 GB of RAM while the server runs.
"""

import os
import sys

# The protocol owns stdout. Everything else that prints - our code, libraries, child processes -
# must not corrupt it, so the real stdout is kept for the protocol and fd 1 now points at stderr.
_PROTO = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
os.dup2(2, 1)
sys.stdout = sys.stderr
# Same for stdin, for a Windows reason (RESEARCH E32): while the main thread waits in a read on the
# stdin pipe, any other call on that pipe - something in the torch / transformers import queries
# stdin - waits too, until the next request arrives (the model took 672 s to load). The protocol reads
# a private copy of the pipe; fd 0 (and what child processes inherit) becomes NUL.
_PROTO_IN = os.fdopen(os.dup(0), "rb")
_nul = os.open(os.devnull, os.O_RDONLY)
os.dup2(_nul, 0)
os.close(_nul)
sys.stdin = open(os.devnull, encoding="utf-8")

import json                                                                   # noqa: E402
import queue                                                                  # noqa: E402
import re                                                                     # noqa: E402
import threading                                                              # noqa: E402
import time                                                                   # noqa: E402
import traceback                                                              # noqa: E402
import uuid                                                                   # noqa: E402
from datetime import datetime                                                 # noqa: E402
from pathlib import Path                                                      # noqa: E402
from urllib.parse import urlparse                                             # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_lang import LANGUAGE                                                # noqa: E402  (light import)

ROOT = Path(__file__).resolve().parent.parent
RUNS = Path(os.environ.get("DOMPILOT_RUNS", ROOT / "runs"))
FAKE = os.environ.get("DOMPILOT_MCP_FAKE") == "1"      # tests: no browser, no model (tests/test_mcp_server.py)
PROTOCOLS = ["2025-06-18", "2025-03-26", "2024-11-05"]
WAIT_DEFAULT, WAIT_MAX = 90, 600
SECRET = re.compile(r"pass(word|code)?|pin\b|secret|token|otp", re.I)

# ----------------------------------------------------------------------------- tools

_COMMON = {
    "expect_text": {"type": "string", "description":
                    "Words that appear on the page ONLY if the test succeeded (e.g. 'Thank you for your order'). "
                    "The run passes only if they are visible at the end. Without it, 'passed' only means DOMPilot "
                    "finished its program."},
    "allow_irreversible": {"type": "boolean", "default": False, "description":
                           "Allow buy/pay/delete/send/place-order-like clicks. Only on your own test app."},
    "max_actions": {"type": "integer", "default": 30, "minimum": 1, "maximum": 60},
    "show_browser": {"type": "boolean", "default": False, "description": "Show the browser window (slower)."},
    "wait_s": {"type": "integer", "default": WAIT_DEFAULT, "minimum": 0, "maximum": WAIT_MAX, "description":
               "Seconds to wait for the result. If the run is still going, the reply says state 'running': "
               "call dompilot_get_run with its run_id."},
}

TOOLS = [
    {"name": "dompilot_run_test",
     "description": ("Run a browser test with DOMPilot: give the start URL and the goal in plain words; an LLM "
                     "planner writes a short program once and DOMPilot (a small, fast model) does the clicks and "
                     "typing. Returns passed/failed, what failed, the final page and screenshots. One run at a "
                     "time; a fresh browser profile each run (not signed in anywhere)."),
     "inputSchema": {"type": "object", "required": ["url", "goal"], "properties": dict(
         url={"type": "string", "description": "Start page, e.g. http://localhost:3000/login"},
         goal={"type": "string", "description": "What to do, e.g. 'log in as demo@example.com with password "
                                                "demo123 and add the first product to the cart'"},
         max_llm_calls={"type": "integer", "default": 12, "minimum": 1, "maximum": 30},
         **_COMMON)}},
    {"name": "dompilot_run_program",
     "description": ("Run a plan-language program YOU write; DOMPilot executes each line (~1-2 s per line). "
                     "Cheaper and more predictable than dompilot_run_test. With llm_help (default) a line "
                     "DOMPilot cannot do is fixed by its LLM planner; with llm_help=false the run stops there "
                     "and tells you which line failed and why, with the page's elements, so you can fix the "
                     "program and run it again (then do not use do / report / pick). Put the success check in "
                     "expect_text rather than in the program. Obvious slips (other quotes, a trailing 'button', "
                     "`for \"X\"` meaning near) are corrected; the result's parse_fixes shows how such lines "
                     "were read.\n\n" + LANGUAGE),
     "inputSchema": {"type": "object", "required": ["url", "program"], "properties": dict(
         url={"type": "string", "description": "Start page"},
         program={"type": "string", "description": "Plan-language program, one statement per line"},
         goal={"type": "string", "description": "What the program is for (helps the LLM fix a failed line)"},
         llm_help={"type": "boolean", "default": True},
         **_COMMON)}},
    {"name": "dompilot_get_run",
     "description": "A run's result by run_id. Waits up to wait_s for a running one. details=true adds the "
                    "full step log, every action and the element lists DOMPilot saw.",
     "inputSchema": {"type": "object", "required": ["run_id"], "properties": {
         "run_id": {"type": "string"},
         "wait_s": {"type": "integer", "default": 0, "minimum": 0, "maximum": WAIT_MAX},
         "details": {"type": "boolean", "default": False}}}},
    {"name": "dompilot_list_runs",
     "description": "The latest DOMPilot runs (newest first): id, verdict, goal, time.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "default": 20, "minimum": 1, "maximum": 200}}}},
]


class BadInput(Exception):
    pass


# ----------------------------------------------------------------------------- traces

def _mask(label: str, value: str) -> str:
    return "***" if value and SECRET.search(label or "") else value


def _line(e) -> str:
    return f'[{e.index}] {e.role} "{e.label}"' + (f"  (frame {e.frame[:70]})" if getattr(e, "frame", "") else "")


class RunTrace:
    """Everything a reviewer needs to tell an app bug from a DOMPilot bug."""

    def __init__(self, folder: Path):
        self.dir = folder
        self.t0 = time.monotonic()
        self.log: list[str] = []
        self.reads: list[dict] = []
        self.steps: list[dict] = []
        self.final: dict = {}

    def _t(self) -> float:
        return round(time.monotonic() - self.t0, 1)

    def say(self, line: str) -> None:
        self.log.append(line)
        print(line, file=sys.stderr, flush=True)

    def read(self, page, els) -> None:
        self.reads.append({"t": self._t(), "url": page.url, "n": len(els), "elements": [_line(e) for e in els[:300]]})

    def act(self, page, result: dict, press_enter: bool, error: str | None = None) -> None:
        n = len(self.steps) + 1
        shot = f"step_{n:02}.png"
        try:
            page.wait_for_timeout(300)
            page.screenshot(path=str(self.dir / shot))
        except Exception:
            shot = None
        e = result["element"]
        self.steps.append({"t": self._t(), "n": n, "op": result["op"], "value": _mask(e.label, result.get("value", "")),
                           "press_enter": press_enter, "element": _line(e), "command": result.get("command"),
                           "confidence": result.get("confidence"), "url_after": page.url, "error": error,
                           "screenshot": shot})

    def finish(self, page) -> str:
        """Final state; returns all visible text (page + frames) for the expect_text check."""
        texts = []
        for f in page.frames:
            try:
                texts.append(f.inner_text("body", timeout=3000))
            except Exception:
                pass
        text = "\n".join(texts)
        try:
            page.screenshot(path=str(self.dir / "final.png"))
            shot = "final.png"
        except Exception:
            shot = None
        try:
            title = page.title()
        except Exception:
            title = ""
        self.final = {"url": page.url, "title": title, "text": " ".join(text.split())[:4000], "screenshot": shot}
        return text

    def save(self, job: dict, result: dict) -> None:
        (self.dir / "trace.json").write_text(json.dumps({
            "job": {k: v for k, v in job.items() if k != "done"}, "result": result, "log": self.log,
            "steps": self.steps, "reads": self.reads, "final": self.final}, indent=1, ensure_ascii=False),
            encoding="utf-8")


# ----------------------------------------------------------------------------- runs

class OffPlanner:
    off = True                                       # plan_lang: stop at the failed line, no LLM call


class Runs:
    """One worker thread runs the jobs in order; tool calls wait on them."""

    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.q: queue.Queue = queue.Queue()
        self.rt = None
        self.lock = threading.Lock()
        RUNS.mkdir(parents=True, exist_ok=True)
        threading.Thread(target=self._worker, daemon=True).start()

    def submit(self, kind: str, args: dict) -> str:
        url = (args.get("url") or "").strip()
        if "://" not in url:
            url = "http://" + url if url.startswith(("localhost", "127.0.0.1")) else "https://" + url
        if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
            raise BadInput(f"url must be an http(s) address, got {args.get('url')!r}")
        if kind == "test" and not (args.get("goal") or "").strip():
            raise BadInput("goal is empty")
        if kind == "program" and not (args.get("program") or "").strip():
            raise BadInput("program is empty")
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        (RUNS / run_id).mkdir(parents=True)
        job = {"run_id": run_id, "kind": kind, "url": url, "goal": (args.get("goal") or "").strip(),
               "program": args.get("program"), "expect_text": (args.get("expect_text") or "").strip(),
               "llm_help": bool(args.get("llm_help", True)), "allow_irreversible": bool(args.get("allow_irreversible", False)),
               "max_actions": int(args.get("max_actions", 30)), "max_llm": int(args.get("max_llm_calls", 12)),
               "show": bool(args.get("show_browser", False)), "state": "queued", "queued_at": time.time(),
               "done": threading.Event(), "result": None}
        with self.lock:
            self.jobs[run_id] = job
        self.q.put(run_id)
        return run_id

    def wait(self, run_id: str, wait_s: float) -> dict:
        job = self.jobs.get(run_id)
        if job is None:
            return self._from_disk(run_id)
        job["done"].wait(max(0, min(wait_s, WAIT_MAX)))
        if job["result"] is not None:
            return job["result"]
        ahead = sum(1 for j in self.jobs.values() if j["state"] == "queued" and j["queued_at"] < job["queued_at"])
        return {"run_id": run_id, "state": job["state"], "queued_ahead": ahead,
                "note": "still running - call dompilot_get_run with this run_id (wait_s up to 600)"}

    @staticmethod
    def _from_disk(run_id: str) -> dict:
        f = RUNS / re.sub(r"[^\w-]", "", run_id) / "trace.json"
        if not f.exists():
            raise BadInput(f"no run {run_id!r}")
        return json.loads(f.read_text(encoding="utf-8"))["result"]

    def _load(self) -> None:
        """Import torch + load Laya. Slow (1-10 min, depends on free RAM), so it starts with the server,
        in this worker thread: the protocol answers meanwhile and the first job just waits for it."""
        if FAKE or self.rt is not None:
            return
        t0 = time.monotonic()
        print("loading DOMPilot's model in the background ...", file=sys.stderr, flush=True)
        from runtime import DEFAULT_CKPT, Runtime
        t1 = time.monotonic()
        import plan_run                                                       # noqa: F401  (warm import)
        t2 = time.monotonic()
        self.rt = Runtime(DEFAULT_CKPT)
        print(f"model ready after {time.monotonic() - t0:.0f} s (import runtime {t1 - t0:.0f} s, plan_run "
              f"{t2 - t1:.0f} s, load {time.monotonic() - t2:.0f} s)", file=sys.stderr, flush=True)

    def _worker(self) -> None:
        if os.environ.get("DOMPILOT_PRELOAD", "1") == "1":
            try:
                self._load()
            except Exception:
                traceback.print_exc()                 # the first job tries again and reports the error
        while True:
            run_id = self.q.get()
            job = self.jobs[run_id]
            job["state"] = "running"
            trace = RunTrace(RUNS / run_id)
            try:
                result = self._execute(job, trace)
            except Exception as e:                    # DOMPilot itself broke: say so, keep serving
                trace.say(traceback.format_exc())
                result = self._result(job, trace, None, error=f"{type(e).__name__}: {e}")
            try:
                trace.save(job, result)
            except Exception as e:
                result["trace_error"] = str(e)
            with open(RUNS / "index.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps({"run_id": run_id, "time": datetime.now().isoformat(timespec="seconds"),
                                    "kind": job["kind"], "url": job["url"], "goal": job["goal"],
                                    "verdict": result["verdict"], "dompilot_status": result.get("dompilot_status"),
                                    "llm_calls": result.get("stats", {}).get("llm_calls"),
                                    "seconds": result.get("stats", {}).get("seconds"),
                                    "message": (result.get("message") or "")[:200]}, ensure_ascii=False) + "\n")
            job["result"], job["state"] = result, "done"
            job["done"].set()

    def _execute(self, job: dict, trace: RunTrace) -> dict:
        if FAKE:                                     # protocol tests: a canned run
            time.sleep(float(os.environ.get("DOMPILOT_MCP_FAKE_S", "0.2")))
            print("noise from a library")              # must land on stderr, not in the protocol
            os.write(1, b"raw noise on fd 1\n")
            trace.say("  [fake] run")
            trace.final = {"url": job["url"], "title": "fake", "text": "Welcome back", "screenshot": None}
            found = job["expect_text"].lower() in "welcome back" if job["expect_text"] else None
            r = {"status": "done", "message": "fake run", "url": job["url"],
                 "stats": {"actions": 1, "fast": 1, "slow": 0, "llm_calls": 0, "seconds": 0.2}}
            return self._result(job, trace, r, expect_found=found)
        if self.rt is None:
            trace.say("  loading DOMPilot's model (first run only)")
            self._load()
        from plan_run import ClaudePlanner, run_task    # already imported by _load
        planner = None
        if job["kind"] == "program" and not job["llm_help"]:
            planner = OffPlanner()
        elif job["kind"] == "test":
            # default prompt, no `if text`: E23 refuted it (guessed confirmations, re-submitted forms) and the
            # caller's expect_text is the check (E36; audit: 2 extra calls in the MCP runs)
            planner = ClaudePlanner("haiku")
        holder = {}

        def verify(page):
            text = trace.finish(page)
            holder["found"] = (job["expect_text"].lower() in " ".join(text.split()).lower()) if job["expect_text"] else None
            return bool(holder["found"])

        goal = job["goal"] or "run the given program"
        r = run_task(job["url"], goal, show=job["show"], program=job["program"] if job["kind"] == "program" else None,
                     allow_irreversible=job["allow_irreversible"], max_actions=job["max_actions"],
                     max_llm=job["max_llm"], rt=self.rt, verify=verify, say=trace.say, planner=planner,
                     tracer=trace)
        return self._result(job, trace, r, expect_found=holder.get("found"))

    @staticmethod
    def _result(job: dict, trace: RunTrace, r: dict | None, expect_found=None, error: str | None = None) -> dict:
        if r is None:
            verdict, status, message, stats = "error", "error", error, {}
        else:
            status, message, s = r["status"], r["message"], r["stats"]
            stats = {"actions": s["actions"], "by_dompilot": s["fast"], "by_llm": s["slow"],
                     "llm_calls": s["llm_calls"], "seconds": s.get("seconds")}
            if job["expect_text"]:
                verdict = "passed" if expect_found else "failed"
            else:
                verdict = "passed" if status == "done" else "failed"
        out = {"run_id": job["run_id"], "state": "done", "verdict": verdict, "dompilot_status": status,
               "message": message, "expect_text": job["expect_text"] or None, "expect_found": expect_found,
               "stats": stats, "trace_dir": str(trace.dir)}
        problems = [line.strip() for line in trace.log if line.strip().startswith("!")]
        if problems:
            out["problems"] = problems[-5:]               # lines DOMPilot could not do (and why)
        # lines read differently from how they were written (E36 lenient parser): a caller's
        # `if found "X" near "Y":` is checked as `if found "X":` - the caller must be able to see that
        fixes = (r or {}).get("parse_fixes") or []
        if fixes:
            out["parse_fixes"] = [f"line {f['line']}: read {f['written']!r} as {f['read_as']!r}" for f in fixes[:10]]
        if not job["expect_text"]:
            out["warning"] = "no expect_text: 'passed' only means DOMPilot finished, not that the app works"
        fin = trace.final
        if fin:
            out["final_page"] = {"url": fin.get("url"), "title": fin.get("title"), "text_start": fin.get("text", "")[:800],
                                 "screenshot": str(trace.dir / fin["screenshot"]) if fin.get("screenshot") else None}
        if verdict != "passed" and trace.reads:           # what DOMPilot saw last: for fixing the program
            out["last_elements"] = trace.reads[-1]["elements"][:120]
        return out


def details(result: dict) -> dict:
    f = Path(result["trace_dir"]) / "trace.json"
    if not f.exists():
        return result
    t = json.loads(f.read_text(encoding="utf-8"))
    return dict(result, log=t["log"], steps=t["steps"], reads=[dict(r, elements=r["elements"][:80]) for r in t["reads"]])


# ----------------------------------------------------------------------------- protocol (JSON-RPC over stdio)

RUNS_ = None
_write_lock = threading.Lock()


def send(msg: dict) -> None:
    with _write_lock:
        _PROTO.write(json.dumps(msg, ensure_ascii=False) + "\n")
        _PROTO.flush()


def call_tool(name: str, args: dict) -> dict:
    if name in ("dompilot_run_test", "dompilot_run_program"):
        run_id = RUNS_.submit("test" if name == "dompilot_run_test" else "program", args)
        return RUNS_.wait(run_id, float(args.get("wait_s", WAIT_DEFAULT)))
    if name == "dompilot_get_run":
        r = RUNS_.wait(str(args.get("run_id", "")), float(args.get("wait_s", 0)))
        return details(r) if args.get("details") and r.get("state") == "done" else r
    if name == "dompilot_list_runs":
        f = RUNS / "index.jsonl"
        rows = [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()] if f.exists() else []
        return {"runs": rows[::-1][:int(args.get("limit", 20))]}
    raise BadInput(f"unknown tool {name!r}")


def handle(msg: dict) -> None:
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:                                   # notifications (initialized, cancelled): nothing to say
        return
    try:
        if method == "initialize":
            v = params.get("protocolVersion")
            result = {"protocolVersion": v if v in PROTOCOLS else PROTOCOLS[0],
                      "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "dompilot", "version": "0.1.0"},
                      "instructions": "Browser tests with DOMPilot. Prefer dompilot_run_program (you write the plan) "
                                      "with expect_text; read problems / last_elements when a run fails."}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            try:
                out = call_tool(params.get("name", ""), params.get("arguments") or {})
                result = {"content": [{"type": "text", "text": json.dumps(out, indent=1, ensure_ascii=False)}],
                          "isError": False}
            except BadInput as e:
                result = {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}})
            return
        send({"jsonrpc": "2.0", "id": mid, "result": result})
    except Exception as e:
        traceback.print_exc()
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}})


def main() -> None:
    global RUNS_
    RUNS_ = Runs()
    print(f"dompilot MCP server ready (runs in {RUNS}){' [FAKE]' if FAKE else ''}", file=sys.stderr, flush=True)
    for raw in _PROTO_IN:                             # the private copy of stdin (see top)
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        # each request in its own thread: a long run_test must not block get_run / ping
        threading.Thread(target=handle, args=(msg,), daemon=True).start()


if __name__ == "__main__":
    main()
