r"""
RESEARCH E45, integration review of E41-E42 (group I2: collector, PlaywrightEnv, memory). Offline pages in real
headless Chromium (one browser for the module), word-overlap fakes for the interpreter, no model.
- finding 1: hover copies for `click X near Y` are found by the collector's own label() (an icon-only
  <a data-testid="edit-user">), so the anchor's row is hovered - not the first row's copy by label alone; with an
  anchor and one hidden copy whose box does not hold it, nothing is hovered (the planner decides)
- findings 3, 7: a <nav> inside the page's content (a pager, breadcrumbs) or one named as a pager / breadcrumb trail is
  no page chrome: `click "Next"` is no longer sent to a carousel's "Next" button by the chrome rule
- finding 9: a pop-under recovery clicks again only when the first press changed nothing (a control acting on
  pointerdown / mousedown / pointerup ran already) and never for commit / create / irreversible labels
- findings 6, 13: "PIN code" is postal only without card / ATM / SIM / bank / N-digit words; card PINs stay secret
    .venv\Scripts\python -m pytest tests\test_e45_integration_i2.py -q
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
sys.path.insert(0, str(ROOT / "tests"))
import memory as mem                                                      # noqa: E402
import plan_lang as pl                                                    # noqa: E402
import runtime                                                            # noqa: E402
from extractor import extract                                             # noqa: E402
from plan_run import ClickTakenByPopUnder, PlaywrightEnv                  # noqa: E402
from runtime import Runtime                                               # noqa: E402
from test_e41_near_hover import ClickRT                                   # noqa: E402
from test_plan_lang import FakePlanner                                    # noqa: E402
from test_plan_lang_e41 import WordRT                                     # noqa: E402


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


# --- finding 1: hover copies named by the collector's label() -----------------------------------------------------

ICON = '<svg width="16" height="16" viewBox="0 0 16 16"><path d="M2 12l8-8 2 2-8 8H2z"/></svg>'
ROWS_CSS = ("<style>.row{display:flex;gap:12px;align-items:center;height:40px;width:400px;border-bottom:1px solid #ccc}"
            ".row .edit{display:none} .row:hover .edit{display:inline-block}</style>")


def rows_page(edits=(1, 2, 3)):
    rows = "".join(f'<li class="row"><span>user{n}</span>' + (f'<a class="edit" data-testid="edit-user" '
                   f'href="/users/{n}/edit">{ICON}</a>' if n in edits else "") + "</li>" for n in (1, 2, 3))
    return (f"<html><head><title>Users</title>{ROWS_CSS}</head><body><a href='/'>Home</a>"
            f"<ul style='list-style:none;padding:0'>{rows}</ul></body></html>")


def serve(edits):
    def handler(route):
        url = route.request.url
        if url.endswith("/users"):
            body = rows_page(edits)
        else:
            body = f"<html><head><title>edit</title></head><body><h1>Edit {url}</h1></body></html>"
        route.fulfill(status=200, content_type="text/html", body=body)
    return handler


def open_users(page, edits=(1, 2, 3)):
    page.route("http://u.test/**", serve(edits))
    page.goto("http://u.test/users")


def test_icon_only_hover_copies_click_the_anchors_row(page):
    # finding 1: _JS_HOVER_COPIES named copies by aria-label / text only and found none of the icon links (the
    # collector calls them "edit user"); the label-only hover showed row 1's copy, clicked "near user2" (/users/1/edit)
    open_users(page)
    rt = ClickRT()
    env = PlaywrightEnv(page, rt)
    planner = FakePlanner(patch=['done "gave up"'] * 3)
    it = pl.Interpreter(rt, env, planner, "edit user2", say=lambda *_: None, skills={})
    res = it.run('click "edit" near "user2"\ndone "edited user2"')
    assert page.url.endswith("/users/2/edit"), (page.url, res["log"])
    assert res["status"] == "done" and not planner.calls


def test_reveal_near_counts_icon_only_copies_by_the_collectors_label(page):
    open_users(page)
    env = PlaywrightEnv(page, rt=None)
    assert env.reveal("edit", near="user3") is True
    shown = [e.href for e in env.observe() if e.label == "edit user"]
    assert shown == ["http://u.test/users/3/edit"]


def test_near_with_one_hidden_copy_in_another_row_hovers_nothing(page):
    # only row 1 has a hover-only edit link: hovering it (by label alone) and clicking it "near user2" edited user 1
    open_users(page, edits=(1,))
    rt = ClickRT()
    env = PlaywrightEnv(page, rt)
    planner = FakePlanner(patch=['done "gave up"'] * 3)
    it = pl.Interpreter(rt, env, planner, "edit user2", say=lambda *_: None, skills={})
    res = it.run('click "edit" near "user2"\ndone "edited user2"')
    assert page.url.endswith("/users"), (page.url, res["log"])
    assert res["message"] == "gave up" and planner.calls


def test_near_with_one_hidden_copy_in_the_anchors_row_is_revealed(page):
    open_users(page, edits=(2,))
    env = PlaywrightEnv(page, rt=None)
    assert env.reveal("edit", near="user2") is True
    assert [e.href for e in env.observe() if e.label == "edit user"] == ["http://u.test/users/2/edit"]


SWITCHES = ("<html><head><style>.row{display:flex;gap:12px;height:40px;width:400px} .row .sw{display:none;width:30px;"
            "height:16px;background:#888} .row:hover .sw{display:inline-block}</style></head><body><a href='/'>Home</a>"
            + "".join(f'<div class="row"><span>user{n}</span><div class="sw" role="switch" aria-checked="false" '
                      f'aria-label="Notify"></div></div>' for n in (1, 2, 3)) + "</body></html>")


def test_hover_copies_include_switches_the_collector_lists(page):
    # finding 1: the copies' selector left out role=switch / checkbox / radio (no tabindex here)
    page.set_content(SWITCHES)
    env = PlaywrightEnv(page, rt=None)
    assert env.reveal("Notify", near="user2") is True
    shown = page.evaluate("[...document.querySelectorAll('.sw')].map((e) => getComputedStyle(e).display !== 'none')")
    assert shown == [False, True, False]


# --- findings 3, 7: in-content navigation is no page chrome -------------------------------------------------------

VH = "position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap"
CAROUSEL = (f'<div class="carousel" style="position:relative;width:400px;height:200px;background:#eee">'
            f'<button class="carousel-control-prev" style="width:40px;height:40px"><span style="{VH}">Previous</span>'
            f'</button><button class="carousel-control-next" style="width:40px;height:40px"><span style="{VH}">Next'
            f'</span></button></div>')
PAGER = ('<nav aria-label="Page navigation"><ul class="pagination"><li><a href="?page=1">Previous</a></li>'
         '<li><a href="?page=1">1</a></li><li><a href="?page=2">2</a></li><li><a href="?page=2">Next</a></li></ul></nav>')
SITE = """<html><body><header><nav class="navbar"><a href="/">Home</a><a href="/women">Women</a></nav></header>
<main>{carousel}<div class="card"><h5>Shirt</h5><span class="chip" style="cursor:pointer">0</span>
<span class="chip" style="cursor:pointer">2</span></div>{pager}
<nav aria-label="breadcrumb"><ol class="breadcrumb"><li><a href="/shop">Shop</a></li></ol></nav></main>
<footer><nav><a href="/about">About</a></nav></footer>
<nav class="sitenav"><a href="/help">Help</a></nav></body></html>"""


def read(page, html):
    page.set_content(html)
    page.wait_for_timeout(50)
    return extract(page)


def test_pager_and_breadcrumbs_inside_main_are_not_chrome(page):
    els = read(page, SITE.format(carousel=CAROUSEL, pager=PAGER))
    ch = {(e.role, e.label): e.chrome for e in els}
    for lab in ("Previous", "1", "2", "Next"):
        assert ch[("link", lab)] is False, lab
    assert ch[("link", "Shop")] is False                                 # breadcrumbs
    assert ch[("button", "Next")] is False and ch[("button", "Previous")] is False
    # the site's own navigation stays chrome: in the banner, the footer, and a nav at the page's top level
    assert ch[("link", "Home")] is True and ch[("link", "Women")] is True
    assert ch[("link", "About")] is True and ch[("link", "Help")] is True


def test_pager_named_as_one_is_not_chrome_on_a_page_without_main(page):
    html = (f"<html><body><nav class='navbar'><a href='/'>Home</a></nav><div class='container'>{CAROUSEL}{PAGER}"
            "<nav class='crumbs'><ol class='breadcrumb'><li><a href='/shop'>Shop</a></li></ol></nav></div></body></html>")
    els = read(page, html)
    ch = {(e.role, e.label): e.chrome for e in els}
    assert ch[("link", "Next")] is False and ch[("link", "2")] is False and ch[("link", "Shop")] is False
    assert ch[("link", "Home")] is True


@pytest.mark.parametrize("command", ['click "Next"', "click Next", 'open "Next"', 'click "Previous"', 'click "2"'])
def test_chrome_rule_no_longer_sends_next_to_the_carousel(page, command):
    # findings 3, 7: the pager was chrome, so exact_match took the carousel button (or the size chip "2", the single
    # non-chrome copy) at confidence 1.0 with no model call; the copies lead to different places: no exact match, the
    # model decides
    els = read(page, SITE.format(carousel=CAROUSEL, pager=PAGER))
    assert Runtime.exact_match(command, els) is None
    pager_link = next(e for e in els if e.role == "link" and e.label == command.split()[-1].strip('"'))
    assert runtime.page_copy(els, pager_link) is None                    # Laya's pick of the pager link stays


def test_chrome_rule_still_prefers_the_page_copy_over_the_site_header(page):
    # F11 kept: a label in the site's header nav and once in the page -> the page's copy, no model
    els = read(page, SITE.format(carousel=CAROUSEL, pager=PAGER).replace("<main>", "<main><button>Women</button>"))
    op, el = Runtime.exact_match('click "Women"', els)
    assert (op, el.role, el.chrome) == ("CLICK", "button", False)


# --- finding 9: pop-under recovery repeats only a press that changed nothing ---------------------------------------

AD = """<script>
  let first = true;                                  // the ad script (the POP fixture of test_e41_act): the first
  document.addEventListener('click', (e) => { if (!first) return; first = false;     // click opens a pop-under
    window.open('about:blank'); e.stopPropagation(); e.preventDefault(); }, true);
</script>"""


def counter_page(event, label="Add to cart"):
    return (f"<html><body><button id='b'>{label}</button><p id='n'>0</p>{AD}<script>"
            f"document.getElementById('b').addEventListener('{event}', () => {{ const n = document.getElementById('n');"
            f" n.textContent = String(+n.textContent + 1); }});</script></body></html>")


@pytest.mark.parametrize("event", ["pointerup", "mousedown", "pointerdown", "mouseup"])
def test_a_control_that_acted_on_the_press_is_not_clicked_again(page, event):
    page.set_content(counter_page(event))
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": next(e for e in env.observe() if e.label == "Add to cart"), "op": "CLICK", "value": "",
             "command": "click Add to cart"})
    assert page.inner_text("#n") == "1"                                  # one add, not two
    assert page.context.pages == [page]                                  # the pop-under is still closed
    assert not any("closed, clicked again" in x for x in lines)


def test_a_play_toggle_on_pointerdown_is_not_paused_again(page):
    page.set_content("<html><body><button id='b' aria-label='Play'>&#9654;</button>" + AD + "<script>"
                     "const b = document.getElementById('b'); b.addEventListener('pointerdown', () => "
                     "b.setAttribute('aria-label', b.getAttribute('aria-label') === 'Play' ? 'Pause' : 'Play'));"
                     "</script></body></html>")
    env = PlaywrightEnv(page, bare_rt(), say=lambda *_: None)
    env.act({"element": next(e for e in env.observe() if e.label == "Play"), "op": "CLICK", "value": "",
             "command": "click Play"})
    assert page.get_attribute("#b", "aria-label") == "Pause"


def test_a_click_that_started_a_request_is_not_clicked_again(page):
    page.route("http://shop.test/**", lambda r: r.fulfill(status=200, content_type="text/html", body=(
        "<html><body><button id='b'>Add to wishlist</button>" + AD + "<script>document.getElementById('b')"
        ".addEventListener('pointerup', () => { fetch('/api/wish', {method: 'POST'}); });</script></body></html>")
        if r.request.url.endswith("/p") else "{}"))
    page.goto("http://shop.test/p")
    posts = []
    page.on("request", lambda r: r.method == "POST" and posts.append(r.url))
    env = PlaywrightEnv(page, bare_rt(), say=lambda *_: None)
    env.act({"element": next(e for e in env.observe() if e.label == "Add to wishlist"), "op": "CLICK", "value": "",
             "command": "click Add to wishlist"})
    page.wait_for_timeout(200)
    assert posts == ["http://shop.test/api/wish"]                        # one call, not two


@pytest.mark.parametrize("label", ["Save", "Create playlist", "Place order"])
def test_a_commit_press_eaten_by_a_pop_under_is_not_repeated_but_fails(page, label):
    # finding 9: the second click ran inside env.act, past the E23 commit and CREATE guards of _do_action
    page.set_content(counter_page("click", label))
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    with pytest.raises(ClickTakenByPopUnder, match="pop-under"):
        env.act({"element": next(x for x in env.observe() if x.label == label), "op": "CLICK", "value": "",
                 "command": f"click {label}"})
    assert page.inner_text("#n") == "0"                                  # never pressed twice
    assert page.context.pages == [page]                                  # the pop-under is closed
    assert not any("closed, clicked again" in x for x in lines)


def test_an_eaten_click_that_changed_nothing_is_still_clicked_again(page):
    # the E41 recovery itself (ak-episode-range): the click handler never ran, nothing changed -> one more click
    page.set_content(counter_page("click", "range next"))
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": next(e for e in env.observe() if e.label == "range next"), "op": "CLICK", "value": "",
             "command": "click range next"})
    assert page.inner_text("#n") == "1" and page.context.pages == [page]
    assert any("closed, clicked again" in x for x in lines)


class PressRT(WordRT):
    """Word-overlap decisions (no model), real presses (runtime.Runtime.act)."""

    def __init__(self):
        self.runtime = bare_rt()
        self.history = self.runtime.history

    def act(self, page, result):
        self.runtime.act(page, result)


def test_the_interpreter_reports_a_commit_eaten_by_a_pop_under_as_a_failed_step(page):
    # the line fails to the planner (no second press, no silent "done")
    page.set_content(counter_page("click", "Save"))
    rt = PressRT()
    planner = FakePlanner(patch=['done "gave up"'] * 3)
    it = pl.Interpreter(rt, PlaywrightEnv(page, rt, say=lambda *_: None), planner, "save", say=lambda *_: None,
                        skills={})
    res = it.run('click "Save"\ndone "saved"')
    assert page.inner_text("#n") == "0" and page.context.pages == [page]
    assert planner.calls and "ClickTakenByPopUnder" in planner.calls[0][1]["error"]
    assert res["message"] == "gave up"


# --- findings 6, 13: only the postal "PIN code" is no secret --------------------------------------------------------

@pytest.mark.parametrize("name", ["Card PIN code", "ATM PIN code", "Transaction PIN code", "Enter 4-digit PIN code",
                                  "Security PIN code", "Debit card PIN code", "Enter your PIN code to confirm",
                                  "SIM PIN code", "Enter your 4 digit PIN code", "UPI PIN code", "ATM pincode",
                                  "card_pin_code", "PIN", "UPI PIN", "ATM PIN", "4-digit PIN", "Enter your PIN"])
def test_card_atm_sim_and_n_digit_pin_codes_are_secret(name):
    assert mem.is_secret_field(name), name


@pytest.mark.parametrize("name", ["PIN code", "Pin Code", "PIN-code", "Pincode", "Enter delivery PIN code",
                                  "Delivery pincode", "Shipping PIN code", "Postal PIN code", "Enter PIN code",
                                  "Enter your pincode", "pincode", "PIN code *", "Area PIN code"])
def test_postal_pin_codes_are_not_secret(name):
    assert not mem.is_secret_field(name), name


def test_a_card_pin_code_is_not_stored_in_site_memory(tmp_path):
    m = mem.SiteMemory("bank.example", tmp_path)
    prog = 'type "4321" into "Card PIN code"\nclick "Pay"'
    m.learn_program("pay the bill with card PIN code 4321", prog, True, verified=True)
    m.learn_decision("http://bank.example/pay", 'type "4321" into "Card PIN code"', "input", "Card PIN code", 0, True)
    m.save()
    disk = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.json"))
    assert "4321" not in disk
    assert json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))         # a valid file was written
