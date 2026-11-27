r"""
Dev check: play the browser extension's part in PLAN mode against a running server.py,
using the panel's OWN actInPage code (copied from extension/panel.js at run time).

    .venv\Scripts\python dompilot\server.py                       (in another terminal)
    .venv\Scripts\python tests\sim_extension_plan.py <url> "<goal>" [seconds to let the page load] ["JS check"]
"""

import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import normalize_url, safe_extract                       # noqa: E402

SERVER = "http://127.0.0.1:8765"
HEADERS = {"Content-Type": "application/json", "Origin": "chrome-extension://dompilot-sim"}


def post(path, body):
    req = urllib.request.Request(SERVER + path, data=json.dumps(body).encode(), headers=HEADERS, method="POST")
    with urllib.request.urlopen(req, timeout=400) as r:
        return json.loads(r.read())


def panel_act_source():
    js = (ROOT / "extension" / "panel.js").read_text(encoding="utf-8")
    m = re.search(r"function actInPage\(.*?\n}\n", js, re.S)
    return m.group(0)


LAST = []                                             # elements of the last read (their frames)


def read(page):
    els = safe_extract(page)
    LAST[:] = els
    return {"url": page.url, "title": page.title(), "text": page.inner_text("body"),
            "elements": [{"index": e.index, "role": e.role, "label": e.label, "href": e.href, "path": e.path} for e in els]}


def main():
    url, goal = sys.argv[1], sys.argv[2]
    settle = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0      # s; a person starts on a loaded page
    check = sys.argv[4] if len(sys.argv) > 4 else ""                # JS run in every frame at the end
    from playwright.sync_api import sync_playwright
    act_js = panel_act_source()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-http2"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(normalize_url(url), wait_until="domcontentloaded")
        page.wait_for_timeout(int(settle * 1000))
        reply = post("/plan/start", dict(read(page), goal=goal))
        session = None
        while True:
            session = reply.get("session", session)
            for line in reply.get("log", []):
                print("  " + line)
            if "status" in reply:
                print(f"{reply['status']}: {reply.get('note')} | stats {reply.get('stats')}")
                break
            ok, error = True, None
            if reply["need"] == "act":
                print(f"  -> {reply['what']}" + ("  [+Enter]" if reply.get("press_enter") else ""))
                el = LAST[reply["index"]]                     # like panel.js runOnElement: its own frame
                frame = next((f for f in page.frames if el.frame and f.url == el.frame), page.main_frame)
                res = frame.evaluate(f"([i, op, v, e]) => ({act_js})(i, op, v, e)",
                                     [reply["index"], reply["op"], reply["value"], reply.get("press_enter", False)])
                ok, error = res.get("ok", False), res.get("error")
            elif reply["need"] == "back":
                print("  <- back")
                page.go_back(wait_until="domcontentloaded")
            if reply["need"] != "read":                   # 'read': the server's snapshot got old (E31)
                page.wait_for_timeout(1500)
            reply = post("/plan/next", dict(read(page), session=session, ok=ok, error=error))
        print("final url:", page.url)
        if check:                                        # e.g. which captions a player shows
            for f in page.frames:
                try:
                    v = f.evaluate(check)
                except Exception:
                    continue
                if v:
                    print("check:", v, "| frame", f.url[:60])
        browser.close()


if __name__ == "__main__":
    main()
