r"""
RESEARCH E41 (public-suite root causes, group P3): actions and hover reveal in real headless Chromium, offline pages,
no model.
- uitp-overlapped: a field only partly scrolled into view inside a scroll box, its centre under another element; the
  page clears what is typed when the field is not on top -> the field is centred first, and the value is read back
  after typing: a field that did not keep the text raises TextNotKept (no silent "done"); masks, number formats,
  case, spaces and password fields (length only) never raise on correct typing
- yt-subtitles-language: a click whose element was re-rendered (its stamp lost) reads the page again and clicks the
  same copy (role + label + nth); a click that still cannot happen says Playwright's reason in its type and text
- ak-episode-range/pop-under: a click that only opened pop-under pages (page unchanged) closes them and clicks again
- ti-hovers: reveal(text, near) hovers the copy whose hover box is at the anchor text; several copies and no anchor
  -> StepFailed listing each box
    .venv\Scripts\python -m pytest tests\test_e41_act.py -q
"""
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
import runtime  # noqa: E402
from extractor import extract  # noqa: E402
from plan_lang import StepFailed  # noqa: E402
from plan_run import PlaywrightEnv  # noqa: E402
from runtime import Runtime  # noqa: E402


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture
def page(browser):
    ctx = browser.new_context(viewport={"width": 1280, "height": 800})
    pg = ctx.new_page()
    yield pg
    ctx.close()


def bare_rt():
    rt = Runtime.__new__(Runtime)
    rt.history = []
    return rt


def by_label(els, text, n=0):
    return [e for e in els if e.label.strip() == text][n]


def act(page, label, op="CLICK", value="", n=0, **extra):
    rt = bare_rt()
    els = extract(page)
    rt.act(page, {"element": by_label(els, label, n), "op": op, "value": value, "seen": els, **extra})
    return rt


# --- uitp-overlapped: centre a covered field, read the value back ---------------------------------------------

OVERLAPPED = """<html><body>
<div style="position:relative;width:260px;margin:20px">
  <div id="box" style="overflow-y:scroll;height:100px">
    <input id="id" placeholder="Id" style="display:block;height:30px;margin:0;box-sizing:border-box">
    <div style="height:50px"></div>
    <input id="nm" placeholder="Name" style="display:block;height:30px;margin:0;box-sizing:border-box">
    <div style="height:150px"></div>
  </div>
  <div style="position:absolute;left:0;top:67px;width:200px;height:33px;background:gray"></div>
</div>
<script>
  const nm = document.getElementById('nm');
  nm.addEventListener('input', () => { const r = nm.getBoundingClientRect();
    const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
    if (!nm.isSameNode(t)) nm.value = ''; });
</script></body></html>"""


def test_a_partly_covered_field_is_centred_before_typing(page):
    page.set_content(OVERLAPPED)
    act(page, "Name", "TYPE", "Prakash")
    assert page.input_value("#nm") == "Prakash"


def test_a_field_that_does_not_keep_the_text_raises(page):
    page.set_content("<html><body><input placeholder='Code' oninput=\"this.value = ''\"><button>Apply</button></body></html>")
    rt = bare_rt()
    el = by_label(extract(page), "Code")
    with pytest.raises(runtime.TextNotKept, match='did not keep the typed text; the field holds ""'):
        rt.act(page, {"element": el, "op": "TYPE", "value": "FLAT200"})
    assert rt.history == []                                       # not recorded as done


def test_a_password_the_page_cut_raises_without_showing_it(page):
    page.set_content("<html><body><input type='password' placeholder='Password' maxlength='4'></body></html>")
    with pytest.raises(runtime.TextNotKept) as e:
        act(page, "Password", "TYPE", "hunter22")
    assert "hunter22" not in str(e.value) and "hunt" not in str(e.value) and "4 characters" in str(e.value)


MASKED = """<html><body>
<input placeholder="Phone" oninput="const d = this.value.replace(/\\D/g, '');
  this.value = '(' + d.slice(0, 3) + ') ' + d.slice(3, 6) + '-' + d.slice(6)">
<input placeholder="Amount" oninput="const n = Number(this.value.replace(/,/g, ''));
  if (!isNaN(n)) this.value = n.toLocaleString('en-US', { minimumFractionDigits: 2 })">
<input placeholder="Coupon" oninput="this.value = this.value.toUpperCase()">
<input placeholder="Full name" oninput="this.value = this.value.trim().replace(/\\s+/g, ' ')">
<input type="password" placeholder="Password" oninput="this.value = this.value.split('').reverse().join('')">
<input type="date" aria-label="Date of birth">
<div contenteditable="true" aria-label="Notes" style="width:200px;height:40px;border:1px solid #999"></div>
</body></html>"""


@pytest.mark.parametrize("label, value", [("Phone", "9876543210"), ("Amount", "1000"), ("Coupon", "flat200"),
                                          ("Full name", "  Prakash   Sharma "), ("Password", "secret1"),
                                          ("Date of birth", "2025-05-20"), ("Notes", "hello world")])
def test_correct_typing_never_raises(page, label, value):
    page.set_content(MASKED)
    act(page, label, "TYPE", value)


# --- yt-subtitles-language: re-rendered elements, Playwright's wait reason ------------------------------------

TWO_SKIPS = """<html><body><div id="w"><button onclick="document.body.dataset.did = '1'">Skip</button>
<button onclick="document.body.dataset.did = '2'">Skip</button></div></body></html>"""
NEW_SKIPS = ("document.getElementById('w').innerHTML = '<button onclick=\"document.body.dataset.did = 3\">Skip</button>"
             "<button onclick=\"document.body.dataset.did = 4\">Skip</button>'")


def test_a_re_rendered_element_is_found_again_by_role_label_and_copy(page):
    page.set_content(TWO_SKIPS)
    rt = bare_rt()
    els = extract(page)
    page.evaluate(NEW_SKIPS)                                       # the stamps are gone (React-like re-render)
    t0 = time.perf_counter()
    rt.act(page, {"element": by_label(els, "Skip", 1), "op": "CLICK", "value": "", "seen": els})
    assert page.evaluate("document.body.dataset.did") == "4"       # the SECOND copy of the new buttons
    assert time.perf_counter() - t0 < 3                            # gone at the start: no 5 s wait first
    assert rt.history == ["[button] Skip -> CLICK"]


def test_a_re_rendered_copy_is_not_guessed_when_the_copies_changed(page):
    page.set_content(TWO_SKIPS)
    els = extract(page)
    page.evaluate("document.getElementById('w').innerHTML = '<button>Skip</button><button>Skip</button><button>Skip</button>'")
    with pytest.raises(runtime.NotAttached, match="no longer on the page"):
        bare_rt().act(page, {"element": by_label(els, "Skip", 1), "op": "CLICK", "value": "", "seen": els})


def test_a_disabled_button_says_why_after_one_retry(page):
    page.set_content("<html><body><button disabled>Skip ad</button></body></html>")
    t0 = time.perf_counter()
    with pytest.raises(runtime.NotEnabled, match="not enabled") as e:
        act(page, "Skip ad")
    assert "Timeout" in str(e.value)
    assert 7.5 < time.perf_counter() - t0 < 11                     # 5 s, a fresh read, then 3 s


class SlowPost(BaseHTTPRequestHandler):
    """/export?reply=204|file: a form page; its POST answers after 6 s (longer than the click's 5 s) with 204 No
    Content or a CSV download - a navigation that never commits, so the old page stays."""
    posts = []

    def do_GET(self):
        body = (b"<html><body><form method='post' action='/export?reply=" + self.path.split("=")[-1].encode()
                + b"'><button>Export report</button></form></body></html>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.posts.append(self.path)
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        time.sleep(6)
        try:
            if self.path.endswith("204"):
                self.send_response(204)
                self.end_headers()
                return
            body = b"id,total\n1,499\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Disposition", "attachment; filename=report.csv")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def slow_site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), SlowPost)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.mark.parametrize("reply", ["204", "file"])
def test_a_click_done_whose_navigation_never_commits_is_not_pressed_again(page, slow_site, reply):
    # re-review of E41: Playwright clicked, then timed out waiting for the navigation it started ("click action
    # done", "waiting for scheduled navigations to finish"); the old page is still there and a retry pressed
    # Export a second time. A click Playwright did is done: no retry, recorded once
    SlowPost.posts.clear()
    page.goto(f"{slow_site}/form?reply={reply}")
    rt = act(page, "Export report")
    time.sleep(0.3)
    assert SlowPost.posts == [f"/export?reply={reply}"]
    assert rt.history == ["[button] Export report -> CLICK"]


def test_a_button_hidden_since_the_read_says_not_visible(page):
    page.set_content("<html><body><button id='b'>Skip ad</button><button>Other</button></body></html>")
    rt = bare_rt()
    els = extract(page)
    page.evaluate("document.getElementById('b').style.display = 'none'")
    with pytest.raises(runtime.NotVisible, match="not visible"):
        rt.act(page, {"element": by_label(els, "Skip ad"), "op": "CLICK", "value": "", "seen": els})


# --- ak-episode-range/pop-under ----------------------------------------------------------------------------------

POP = """<html><body><button id="b">range next</button><p id="r">001-100</p>
<script>
  let first = true;                                  // the ad script: the first click anywhere opens 2 pop-unders
  document.addEventListener('click', (e) => { if (!first) return; first = false;
    window.open('about:blank'); window.open('about:blank'); e.stopPropagation(); e.preventDefault(); }, true);
  document.getElementById('b').addEventListener('click', () => {
    const r = document.getElementById('r'); r.textContent = r.textContent === '001-100' ? '101-200' : '201-300';
  });
</script></body></html>"""


def test_a_click_eaten_by_a_pop_under_is_clicked_again(page):
    page.set_content(POP)
    lines, rt = [], bare_rt()
    env = PlaywrightEnv(page, rt, say=lines.append)
    el = by_label(env.observe(), "range next")
    env.act({"element": el, "op": "CLICK", "value": "", "command": "click range next"})
    assert page.inner_text("#r") == "101-200"                     # one effective click, not two
    assert page.context.pages == [page]                           # the pop-unders are closed
    assert any("[recover] pop-under" in x for x in lines)
    assert rt.history == ["[button] range next -> CLICK"]         # one action in the history


@pytest.mark.parametrize("html", [
    # a link that opens a new tab on purpose
    """<a href="about:blank" target="_blank" onclick="document.body.dataset.n = +(document.body.dataset.n || 0) + 1">
       Open docs</a>""",
    # a button whose click worked AND opened a window
    """<button onclick="window.open('about:blank'); document.body.dataset.n = +(document.body.dataset.n || 0) + 1">
       Open docs</button>""",
    # a player's Play that reached the player while an ad opened a pop-under: the text does not change, and a
    # second click would pause it again
    """<script>document.addEventListener('click', () => window.open('about:blank'), true);</script>
       <button aria-label="Open docs" onclick="document.body.dataset.n = +(document.body.dataset.n || 0) + 1">&#9654;</button>""",
])
def test_a_click_that_reached_its_element_is_not_repeated(page, html):
    page.set_content(f"<html><body>{html}</body></html>")
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": by_label(env.observe(), "Open docs"), "op": "CLICK", "value": "", "command": "click Open docs"})
    assert page.evaluate("document.body.dataset.n") == "1"
    assert len(page.context.pages) == 2 and not lines


# --- ti-hovers: reveal the copy near the anchor ------------------------------------------------------------------

HOVERS = ("""<html><head><style>.figure { display: inline-block; width: 160px; height: 160px; margin: 10px;
background: #eee; } .figcaption { display: none; } .figure:hover .figcaption { display: block; }</style></head>
<body><div class="example"><h3>Hovers</h3>"""
          + "".join(f"""<div class="figure"><img alt="User Avatar" width="150" height="100"><div class="figcaption">
<h5>name: user{i}</h5><a href="https://hovers.test/users/{i}">View profile</a></div></div>""" for i in (1, 2, 3))
          + "</div></body></html>")


def profile_links(env):
    return [e.href for e in env.observe() if e.label == "View profile"]


def test_reveal_near_hovers_the_copy_whose_box_holds_the_anchor(page):
    page.set_content(HOVERS)
    env = PlaywrightEnv(page, rt=None)
    assert profile_links(env) == []
    assert env.reveal("View profile", near="name: user2") is True
    assert profile_links(env) == ["https://hovers.test/users/2"]


def test_reveal_of_several_copies_without_anchor_asks_which(page):
    page.set_content(HOVERS)
    with pytest.raises(StepFailed) as e:
        PlaywrightEnv(page, rt=None).reveal("View profile")
    for i in (1, 2, 3):
        assert f"name: user{i}" in str(e.value)
    assert "near" in str(e.value)


CARDS = """<html><head><style>.box { width: 200px; height: 80px; background: #ddd; } .menu { display: none; }
.box:hover .menu { display: block; } .row { display: flex; align-items: center; gap: 12px; margin-bottom: 40px; }
h4 { margin: 0; width: 80px; }</style></head><body>
<div class="row"><h4>Alice</h4><div class="box"><div class="menu"><a href="https://c.test/u/alice">Message</a></div></div></div>
<div class="row"><h4>Bob</h4><div class="box"><div class="menu"><a href="https://c.test/u/bob">Message</a></div></div></div>
<div class="row"><h4>Carol</h4><div class="box"><div class="menu"><a href="https://c.test/u/carol">Message</a></div></div></div>
</body></html>"""


def test_reveal_near_text_outside_the_boxes_takes_the_closest_box(page):
    page.set_content(CARDS)
    env = PlaywrightEnv(page, rt=None)
    assert env.reveal("Message", near="Bob") is True
    assert [e.href for e in env.observe() if e.label == "Message"] == ["https://c.test/u/bob"]


def test_reveal_near_finds_the_anchor_past_the_first_20_boxes(page):
    # re-review of E41: the copies were cut at 20 before the anchor was looked for, so "Person 23" hovered the
    # on-screen closest of the first 20 boxes (Person 20) and the next click would have messaged the wrong person
    rows = "".join(f'<div class="row"><h4>Person {i}</h4><div class="box"><div class="menu">'
                   f'<a href="https://c.test/u/{i}">Message</a></div></div></div>' for i in range(1, 26))
    page.set_content(CARDS.split("<body>")[0] + f"<body>{rows}</body></html>")
    env = PlaywrightEnv(page, rt=None)
    assert env.reveal("Message", near="Person 23") is True
    assert [e.href for e in env.observe() if e.label == "Message"] == ["https://c.test/u/23"]


def test_reveal_of_copies_that_never_show_is_no_error(page):
    page.set_content("<html><body><div style='width:200px;height:50px'>A<button style='display:none'>Archive</button>"
                     "</div><div style='width:200px;height:50px'>B<button style='display:none'>Archive</button></div>"
                     "<button>Save</button></body></html>")
    assert PlaywrightEnv(page, rt=None).reveal("Archive") is False   # hidden for good: hovering shows nothing
