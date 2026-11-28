r"""
Local helper for the DOMPilot browser extension (testing UI).

    .venv\Scripts\python dompilot\server.py

Keeps DOMPilot loaded and answers the extension's side panel at http://127.0.0.1:8765.
The extension reads the page and does the clicking/typing; this server only DECIDES.

  GET  /health -> {"ok": true}
  POST /step   -> one decision for the page the extension just read
       in : {"goal", "use_planner", "url", "title", "elements": [{index, role, label, href}],
             "history": [...], "done_steps": [...], "feedback": str | null}
       out: {"status": "act" | "done" | "stuck", "index", "op", "value", "command",
             "confidence", "path": "dompilot" | "planner", "repr", "what", "note", "log": [...]}

use_planner = true : the text is a goal; the planner (claude -p) picks the next step and
                     DOMPilot carries it out (or defers; then the planner names the element).
use_planner = false: the text is one step command; DOMPilot alone, no LLM.

Safety: listens on 127.0.0.1 only, and answers only browser extensions (Origin
chrome-extension://...), so ordinary websites cannot make it plan or act.
"""

import json
import queue
import shutil
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extractor import Element                                            # noqa: E402
from planner import ask_planner, elements_text                           # noqa: E402
from plan_lang import FRESH_S, Interpreter, Stop as PlanStop              # noqa: E402
from plan_run import ClaudePlanner                                        # noqa: E402
from runtime import REPR_ROLE, Runtime                                   # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOST, PORT = "127.0.0.1", 8765
PLANNER_MODEL = "haiku"
MAX_TRIES = 3            # planner <-> DOMPilot rounds for one step before giving up
SESSION_TIMEOUT = 300    # s a plan run waits for the extension (or vice versa)
SESSIONS: dict = {}      # plan-language runs in progress, by id
RT: Runtime | None = None


def sync_collector() -> None:
    """The extension must read pages exactly like extractor.py: copy the shared collector."""
    src, dst = ROOT / "dompilot" / "collect.js", ROOT / "extension" / "collect.js"
    if not dst.exists() or dst.read_bytes() != src.read_bytes():
        shutil.copyfile(src, dst)
        print("updated extension/collect.js -> reload the extension once (Extensions page, refresh icon)")


def act_reply(r: dict, path: str, log: list[str]) -> dict:
    e, op, value = r["element"], r["op"], r["value"]
    what = f'{op} {e.role} "{e.label[:50]}"' + (f" = {value}" if op != "CLICK" else "")
    return {"status": "act", "index": e.index, "op": op, "value": value, "command": r["command"],
            "confidence": r.get("confidence"), "path": path, "what": what,
            "repr": f"[{REPR_ROLE.get(e.role, e.role)}] {e.label} -> {op}" + (f": {value}" if op != "CLICK" else ""),
            "log": log}


def candidates(r: dict) -> str:
    return "; ".join(f'[{e.index}] {e.role} "{e.label[:40]}" ({p:.0%})' for e, p in r.get("top", []))


def element_of(e: dict) -> Element:
    """An element the extension read (panel.js readPage) - every field collect.js gives, like extractor.extract."""
    return Element(index=e["index"], role=e["role"], label=e["label"], selector=f'[data-dompilot="{e["index"]}"]',
                   href=e.get("href", ""), path=e.get("path", ""), dialog=bool(e.get("dialog", False)),
                   modal=bool(e.get("modal", False)), chrome=bool(e.get("chrome", False)),
                   state=str(e.get("state") or ""), options=list(e.get("options") or []))


def decide_step(req: dict) -> dict:
    elements = [element_of(e) for e in req.get("elements", [])]
    if not elements:
        return {"status": "stuck", "note": "no interactive elements on this page", "log": []}
    RT.history = list(req.get("history", []))
    RT.page_url, RT.page_title, RT.page_text = req.get("url", ""), req.get("title", ""), req.get("text", "")
    goal = req["goal"].strip()
    log: list[str] = []

    if not req.get("use_planner", True):                     # one command, DOMPilot alone
        r = RT.decide(None, goal, elements)
        if r["status"] == "act":
            log.append(f'DOMPilot: ACT (confidence {r["confidence"]:.2f}, {r["model_ms"]} ms)')
            return act_reply(r, "dompilot", log)
        log.append(f'DOMPilot: DEFER, {r["reason"]} (confidence {r.get("confidence", 0):.2f}). '
                   f"Top: {candidates(r)}")
        return {"status": "stuck", "note": r["reason"], "log": log}

    feedback = req.get("feedback")
    done = req.get("done_steps", [])
    for _ in range(MAX_TRIES):
        prompt = (f"Goal: {goal}\n\n{elements_text(req.get('url', ''), req.get('title', ''), elements)}"
                  f"\n\nSteps done so far:\n" + ("\n".join(f"{i}. {s}" for i, s in enumerate(done, 1)) or "none")
                  + (f"\n\nExecutor feedback: {feedback}" if feedback else ""))
        plan, secs = ask_planner(prompt, PLANNER_MODEL)
        if plan.get("done"):
            log.append(f"planner: DONE ({secs:.1f} s)")
            return {"status": "done", "note": plan.get("note", ""), "log": log}
        command, chosen = plan.get("command", "").strip(), plan.get("element")
        log.append(f"planner: {command} ({secs:.1f} s)")
        if chosen is not None and feedback and 0 <= chosen < len(elements):
            r = RT.decide_on(command, elements[chosen])      # slow path: planner named the element
            log.append("DOMPilot: ACT on the element the planner named")
            return act_reply(r, "planner", log)
        r = RT.decide(None, command, elements)
        if r["status"] == "act":
            log.append(f'DOMPilot: ACT (confidence {r["confidence"]:.2f}, {r["model_ms"]} ms)')
            return act_reply(r, "dompilot", log)
        feedback = (f'unsure about "{command}": {r["reason"]} (confidence {r.get("confidence", 0):.2f}). '
                    f"Top candidates: {candidates(r)}")
        log.append(f'DOMPilot: DEFER, {r["reason"]} (confidence {r.get("confidence", 0):.2f})')
    return {"status": "stuck", "note": "the planner and DOMPilot could not settle on a step", "log": log}


# ----------------------------------------------------------------------------- plan language
# The LLM writes a program once; the interpreter (plan_lang.py) runs it in a thread here. The
# extension stays the hands: each reply asks it to do ONE thing (act / back), and the next
# request brings the new page back. Interpreter <-> extension = two queues.

class ExtensionEnv:
    """plan_lang's browser interface, served by the extension through HTTP round trips."""

    def __init__(self, page: dict):
        self._set(page)
        self.to_ext: queue.Queue = queue.Queue()
        self.from_ext: queue.Queue = queue.Queue()

    def _set(self, page: dict) -> None:
        self.url, self.title = page.get("url", ""), page.get("title", "")
        self.read_at = time.monotonic()
        self.page_text = page.get("text", "")
        self.elements = [element_of(e) for e in page.get("elements", [])]

    def observe(self):
        # the page keeps changing while the planner thinks: an old snapshot is read again (E31)
        if time.monotonic() - self.read_at > FRESH_S:
            self._round_trip({"need": "read"})
        return self.elements

    def text(self) -> str:
        self.observe()
        return self.page_text

    def _round_trip(self, request: dict) -> None:
        self.to_ext.put(request)
        reply = self.from_ext.get(timeout=SESSION_TIMEOUT)
        if reply.get("stop"):
            raise PlanStop("stopped by the user")
        self._set(reply)
        if not reply.get("ok", True):
            raise RuntimeError(reply.get("error") or "the action failed in the page")

    def act(self, result: dict, press_enter: bool = False) -> None:
        e = result["element"]
        what = f'{result["op"]} {e.role} "{e.label[:50]}"' + (f' = {result["value"]}' if result["op"] != "CLICK" else "")
        self._round_trip({"need": "act", "index": e.index, "op": result["op"], "value": result["value"],
                          "press_enter": press_enter, "what": what})
        # like runtime.act does for Playwright: the model reads "Previous: ..." from this
        RT.history.append(f"[{REPR_ROLE.get(e.role, e.role)}] {e.label} -> {result['op']}"
                          + (f": {result['value']}" if result["op"] != "CLICK" else ""))

    def back(self) -> None:
        self._round_trip({"need": "back"})


class PlanSession:
    def __init__(self, goal: str, page: dict, allow_irreversible: bool):
        self.id = uuid.uuid4().hex
        self.env = ExtensionEnv(page)
        self.logbuf: list[str] = []
        # site memory (RESEARCH E33): replay a program learned on this site, learn from this run
        from memory import SiteMemory
        self.memory = SiteMemory(page.get("url", "") or "unknown")
        hit = self.memory.recall(goal)
        self.program, self.recalled = (hit if hit else (None, None))
        if hit:
            self.logbuf.append(f"[memory] replaying a program learned on {self.memory.host}")
        self.interp = Interpreter(RT, self.env, ClaudePlanner(PLANNER_MODEL), goal,
                                  allow_irreversible=allow_irreversible, say=self.logbuf.append, memory=self.memory)
        RT.history = []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            r = self.interp.run(self.program)
            self.interp.learn(r["status"] == "done", self.recalled)    # the extension cannot verify: done
            self.env.to_ext.put({"status": r["status"], "note": r["message"], "stats": r["stats"]})   # done/ask/stopped
        except PlanStop:
            self.env.to_ext.put({"status": "stopped", "note": "stopped by you"})
        except Exception as e:                               # timeout, planner error, ...
            self.env.to_ext.put({"status": "error", "note": f"{type(e).__name__}: {e}"})

    def next_request(self) -> dict:
        reply = self.env.to_ext.get(timeout=SESSION_TIMEOUT)
        reply["session"] = self.id
        reply["log"], self.logbuf[:] = list(self.logbuf), []
        if "status" in reply:
            SESSIONS.pop(self.id, None)
        return reply


def plan_start(req: dict) -> dict:
    page = {k: req.get(k) for k in ("url", "title", "elements", "text")}   # text: `if text` on page 1
    s = PlanSession(req["goal"].strip(), page, bool(req.get("allow_irreversible")))
    SESSIONS[s.id] = s
    return s.next_request()


def plan_next(req: dict) -> dict:
    s = SESSIONS.get(req.get("session", ""))
    if s is None:
        return {"status": "error", "note": "no such plan run (finished or timed out)", "log": []}
    s.env.from_ext.put(req)
    return s.next_request()


class Handler(BaseHTTPRequestHandler):
    def _origin_ok(self) -> bool:
        return self.headers.get("Origin", "").startswith("chrome-extension://")

    def _send(self, code: int, obj: dict | None = None) -> None:
        body = json.dumps(obj).encode("utf-8") if obj is not None else b""
        self.send_response(code)
        if self._origin_ok():
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
        if obj is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _refuse(self):
        print(f"refused {self.command} {self.path} (Origin: {self.headers.get('Origin')!r})", flush=True)
        self._send(403, {"error": "only the DOMPilot extension may use this server"})

    def do_OPTIONS(self):
        self._send(204) if self._origin_ok() else self._refuse()

    def do_GET(self):
        # /health only says "I'm running": harmless, so no Origin is needed
        if self.path == "/health":
            return self._send(200, {"ok": True, "model": "DOMPilot v1 (run 4)"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._origin_ok():                    # websites always send their Origin on POST
            return self._refuse()
        routes = {"/step": decide_step, "/plan/start": plan_start, "/plan/next": plan_next}
        if self.path not in routes:
            return self._send(404, {"error": "not found"})
        try:
            req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            t0 = time.perf_counter()
            reply = routes[self.path](req)
            print(f'[{time.strftime("%H:%M:%S")}] {req.get("goal", "")[:60]!r} -> {reply.get("status") or reply.get("need")} '
                  f'{reply.get("what", reply.get("note", ""))[:70]} ({time.perf_counter() - t0:.1f} s)', flush=True)
            self._send(200, reply)
        except Exception as e:                               # report, keep serving
            print(f"error: {type(e).__name__}: {e}", flush=True)
            self._send(500, {"status": "error", "note": f"{type(e).__name__}: {e}", "log": []})

    def log_message(self, *args):                            # keep the console readable
        pass


def main() -> None:
    global RT
    sys.stdout.reconfigure(encoding="utf-8")
    sync_collector()
    RT = Runtime()
    print(f"DOMPilot server ready on http://{HOST}:{PORT}  (Ctrl+C to stop)", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()   # a plan run may wait on the LLM


if __name__ == "__main__":
    main()
