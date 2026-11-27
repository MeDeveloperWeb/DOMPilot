r"""
RESEARCH E36: Runtime.act on offline pages (real Chromium, a local HTTP server, no model).
- A click that another element intercepts (ad overlay, open dropdown) is retried once as a script click
  with the real-click event sequence (the extension's actInPage); other click errors still raise.
- Settle: no fixed networkidle wait. Wait for a navigation the action started, then until the DOM has
  been quiet (no mutation, no busy spinner, no new fetch/XHR) for a moment, at most 3 s.
    .venv\Scripts\python -m pytest tests\test_act.py -q
"""

import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract                                             # noqa: E402
from runtime import Runtime                                               # noqa: E402

PAGES = {
    "/overlay": """<button id="b">Buy</button>
<div style="position:fixed;inset:0;z-index:9;background:transparent"></div>
<script>
  const seen = [];
  for (const t of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) b.addEventListener(t, (e) => seen.push(e.type));
  b.addEventListener('click', (e) => { if (e.clientX > 0) document.body.dataset.bought = seen.join(','); });
</script>""",
    "/disabled": "<button disabled>Off</button>",
    "/nav": '<a href="/slow-page">Next</a>',
    "/slow-page": "<h1>Second page</h1><button>Ready</button>",           # the server answers after 0.6 s
    "/quiet": """<button onclick="this.textContent = 'Done'">Toggle</button>""",
    "/spinner": """<button id="b">Continue</button><div id="out"></div>
<script>b.onclick = () => { b.innerHTML = '<span class="spinner" style="display:inline-block;width:12px;height:12px"></span> Checking'; setTimeout(() => {
  b.textContent = 'Continue'; out.textContent = 'Step 2 ready'; }, 600); };</script>""",
    "/fetch": """<button id="b">Load</button><div id="out"></div>
<script>b.onclick = async () => { const r = await fetch('/api?ms=700'); const d = await r.json();
  out.textContent = 'Loaded ' + d.rows + ' rows'; };</script>""",
    "/debounce": """<input id="q" placeholder="Search doctors"><ul id="list"></ul>
<script>let t; q.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => {
  list.innerHTML = '<li><button>Dr. Neha Kapoor</button></li>'; }, 200); });</script>""",
    "/busy": """<button>Tick</button><p id="n">0</p>
<script>setInterval(() => { n.textContent = String(+n.textContent + 1); }, 50);</script>""",
    # like YouTube (E21): the address changes first, the results render a while later
    "/search": """<form id="f"><input id="q" name="q" placeholder="Search"></form><div id="res"></div>
<script>f.onsubmit = (e) => { e.preventDefault();
  setTimeout(() => { history.pushState({}, '', '/search?q=' + encodeURIComponent(q.value));
    setTimeout(() => { res.innerHTML = '<a href="/v/1">First cat video result</a>'; }, 900); }, 200); };</script>""",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api":
            time.sleep(int(parse_qs(url.query)["ms"][0]) / 1000)
            body, kind = b'{"rows": 3}', "application/json"
        else:
            if url.path == "/slow-page":
                time.sleep(0.6)
            body, kind = f"<html><body>{PAGES.get(url.path, 'not found')}</body></html>".encode(), "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture()
def page(browser):
    pg = browser.new_page()
    yield pg
    pg.close()


def act(page, label, op="CLICK", value="", press_enter=False) -> float:
    """Runtime.act on the element labelled `label` (no model loaded); returns the seconds it took."""
    rt = Runtime.__new__(Runtime)
    rt.history = []
    page.wait_for_load_state("networkidle")                # in a run the page sat idle while the planner thought
    el = next(e for e in extract(page) if e.label == label)
    t0 = time.perf_counter()
    rt.act(page, {"element": el, "op": op, "value": value, "press_enter": press_enter})
    assert rt.history                                       # the action was recorded
    return time.perf_counter() - t0


def test_click_through_a_transparent_overlay(page, site):
    page.goto(site + "/overlay")
    act(page, "Buy")
    assert page.evaluate("document.body.dataset.bought") == "pointerdown,mousedown,pointerup,mouseup,click"


def test_other_click_errors_still_raise(page, site):
    page.goto(site + "/disabled")
    with pytest.raises(Exception, match="Timeout"):
        act(page, "Off")


def test_waits_for_the_navigation_a_click_started(page, site):
    page.goto(site + "/nav")
    act(page, "Next")
    assert page.url.endswith("/slow-page")
    assert "Ready" in [e.label for e in extract(page)]


def test_waits_while_a_spinner_shows(page, site):
    page.goto(site + "/spinner")
    act(page, "Continue")
    assert "Step 2 ready" in page.inner_text("body")


def test_waits_for_a_fetch_the_click_started(page, site):
    page.goto(site + "/fetch")
    act(page, "Load")
    assert "Loaded 3 rows" in page.inner_text("body")


def test_waits_for_debounced_suggestions_after_typing(page, site):
    page.goto(site + "/debounce")
    act(page, "Search doctors", op="TYPE", value="neha")
    assert "Dr. Neha Kapoor" in [e.label for e in extract(page)]


def test_search_waits_for_the_new_address_and_late_results(page, site):
    page.goto(site + "/search")
    act(page, "Search", op="TYPE", value="cat videos", press_enter=True)
    assert "q=cat" in page.url
    assert "First cat video result" in [e.label for e in extract(page)]


def test_navigation_settles_without_the_networkidle_wait(page, site):
    page.goto(site + "/nav")
    # 0.6 s server + load + 0.3 s quiet; networkidle added >= 0.5 s of silence on the new page + a fixed 0.3 s
    assert act(page, "Next") < 1.3


def test_quiet_page_settles_fast(page, site):
    page.goto(site + "/quiet")
    assert act(page, "Toggle") < 0.7
    assert page.inner_text("body").strip() == "Done"


def test_never_quiet_page_is_capped(page, site):
    page.goto(site + "/busy")
    assert act(page, "Tick") < 3.6                         # the old cap: 3 s


def test_old_wait_still_available_for_ab_runs(page, site, monkeypatch):
    monkeypatch.setenv("DOMPILOT_SETTLE", "networkidle")
    page.goto(site + "/nav")
    assert act(page, "Next") >= 1.35                       # 0.6 s server + 0.5 s networkidle + 0.3 s
