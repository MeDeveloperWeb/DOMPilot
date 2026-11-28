r"""
RESEARCH E45, re-review of the group I2 fixes (findings 1 and 9). Offline pages in real headless Chromium (one
browser for the module), word-overlap fakes for the interpreter, no model.
- R1 (finding 1): a lone SHOWN copy (a row still under the mouse after the last click) is not taken as "near" an
  anchor whose own row hides a copy of the label - the anchor's row is hovered instead (row 2 deleted for item3)
- R2 (finding 9): focus classes, a ripple inside the button, and a request started by hovering are not the control
  acting - an eaten click with only those is clicked again; a press that changed the page without its click is shown
  to the planner before `done`
- R3 (finding 1 fix): a lone copy hidden by opacity / visibility (its tight wrapper is shown) is hovered when its
  card / row holds the anchor; one in another row of a list is not, and the failure says so
- R4 (finding 9): a change in another component's shadow root is the press acting - not repeated
    .venv\Scripts\python -m pytest tests\test_e45_integration_i2_rereview.py -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
sys.path.insert(0, str(ROOT / "tests"))
import plan_lang as pl                                                    # noqa: E402
from plan_run import PlaywrightEnv                                        # noqa: E402
from test_e41_near_hover import ClickRT                                   # noqa: E402
from test_e45_integration_i2 import AD, ICON, SWITCHES, PressRT, bare_rt, counter_page, open_users  # noqa: E402
from test_plan_lang import FakePlanner                                    # noqa: E402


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


def interpreter(page, rt, goal, planner=None, **kw):
    planner = planner or FakePlanner(patch=['done "gave up"'] * 3)
    return pl.Interpreter(rt, PlaywrightEnv(page, rt, say=lambda *_: None), planner, goal, say=lambda *_: None,
                          skills={}, **kw), planner


# --- R1: a lone SHOWN copy is not the anchor's when the anchor's own row hides one ----------------------------------

DEL_CSS = ("<style>.row{display:flex;gap:12px;align-items:center;height:40px;width:400px;border-bottom:1px solid #ccc}"
           ".row button{display:none;width:30px;height:24px} .row:hover button{display:inline-block}</style>")


def delete_rows(names=("item1", "item2", "item3", "item4"), link=False):
    name = (lambda n: f"<a href='/items/{n}'>{n}</a>") if link else (lambda n: f"<span>{n}</span>")
    rows = "".join(f"<li class='row'>{name(n)}<button aria-label='Delete' onclick=\"this.closest('li').remove()\">"
                   f"{ICON}</button></li>" for n in names)
    return (f"<html><head><title>Items</title>{DEL_CSS}</head><body><a href='/'>Home</a>"
            f"<ul id='l' style='list-style:none;padding:0'>{rows}</ul></body></html>")


def left(page):
    return page.evaluate("[...document.querySelectorAll('#l li')].map((li) => li.firstElementChild.textContent)")


@pytest.mark.parametrize("link", [False, True])
def test_a_row_slid_under_the_parked_mouse_is_not_taken_for_the_anchors_row(page, link):
    # line 1 deletes row 1, row 2 slides under the mouse and shows its Delete; line 2 took that lone shown copy as
    # "near item3" (nearest() returns a single candidate whatever the anchor) and deleted item2.
    # link: the names are links - the anchor is an element, the copy is chosen by page order (the same lone copy)
    page.set_content(delete_rows(link=link))
    it, planner = interpreter(page, ClickRT(), "delete item1 and item3", allow_irreversible=True)
    res = it.run('click "Delete" near "item1"\nclick "Delete" near "item3"\ndone "deleted item1 and item3"')
    assert left(page) == ["item2", "item4"], res["log"]
    assert res["status"] == "done" and not planner.calls


SW_TOGGLE = SWITCHES.replace('aria-label="Notify">', 'aria-label="Notify" onclick="this.setAttribute(\'aria-checked\','
                             ' this.getAttribute(\'aria-checked\') === \'true\' ? \'false\' : \'true\')">')


def test_two_near_lines_on_hover_only_switches_toggle_two_rows(page):
    # the second line toggled row 1 again (still under the mouse): every switch ended false
    page.set_content(SW_TOGGLE)
    it, planner = interpreter(page, ClickRT(), "notify user1 and user2")
    res = it.run('click "Notify" near "user1"\nclick "Notify" near "user2"\ndone "notified"')
    states = page.evaluate("[...document.querySelectorAll('.sw')].map((e) => e.getAttribute('aria-checked'))")
    assert states == ["true", "true", "false"], res["log"]
    assert res["status"] == "done" and not planner.calls


def test_nearest_turns_down_a_lone_copy_while_the_anchors_row_hides_one(page):
    page.set_content(delete_rows())
    page.hover("#l li >> nth=1")                         # row 2 hovered (an earlier step): its copy is the only one
    page.wait_for_timeout(100)
    env = PlaywrightEnv(page, rt=None)
    copies = [e for e in env.observe() if e.label == "Delete"]
    assert len(copies) == 1
    assert env.nearest("item3", copies) is None          # item3's row has its own (hidden) Delete
    page.hover("#l li >> nth=1")
    page.wait_for_timeout(100)
    env._cache = None
    copies = [e for e in env.observe() if e.label == "Delete"]
    assert env.nearest("item2", copies) is copies[0]     # the shown copy in the anchor's row is taken


@pytest.mark.parametrize("link", [False, True])
def test_a_copy_hidden_for_good_next_to_the_title_does_not_block_the_shown_one(page, link):
    # each card: a mobile-only "Add to cart" (display:none for good) next to its title, the shown one below. The hidden
    # twin shares a deeper ancestor with the title: hovering the card does not show it, so it is stamped and the
    # shown copy of the anchor's card is taken (not a "cannot find" failure)
    title = (lambda n: f"<a href='/p/{n}'>Lamp {n}</a>") if link else (lambda n: f"<h3>Lamp {n}</h3>")
    cards = "".join(f"<div class='card'><div class='head'>{title(n)}<button class='m'>Add to cart</button></div>"
                    f"<p>Rs {n}99</p><button class='d' onclick=\"document.title = 'added {n}'\">Add to cart</button>"
                    "</div>" for n in (1, 2, 3))
    page.set_content("<html><head><style>.card{width:250px;padding:8px;border:1px solid #ccc} .m{display:none}"
                     f"</style></head><body><a href='/'>Home</a>{cards}</body></html>")
    it, planner = interpreter(page, ClickRT(), "add lamp 2")
    res = it.run('click "Add to cart" near "Lamp 2"\ndone "added"')
    assert page.title() == "added 2", res["log"]
    assert res["status"] == "done" and not planner.calls


def test_nearest_keeps_a_lone_copy_when_no_hidden_copy_is_closer(page):
    # a product page: one shown "Add to cart", no hidden copy - the anchor elsewhere still picks it (E32)
    page.set_content("<html><body><h1>Blue Lamp</h1><p>A lamp.</p><div class='buy'><button>Add to cart</button>"
                     "</div></body></html>")
    env = PlaywrightEnv(page, rt=None)
    copies = [e for e in env.observe() if e.label == "Add to cart"]
    assert env.nearest("Blue Lamp", copies) is copies[0]


# --- R2: what is not the control acting does not make an eaten click "changed" -------------------------------------

def range_page(extra=""):
    return ("<html><body><p id='r'>1-100</p><button id='b'>range next</button>" + AD + "<script>"
            "const b = document.getElementById('b');"
            "b.addEventListener('click', () => { document.getElementById('r').textContent = '101-200'; });"
            + extra + "</script></body></html>")


FOCUS_CLASSES = ("b.addEventListener('focus', () => b.classList.add('cdk-focused', 'cdk-mouse-focused'));"
                 "b.addEventListener('blur', () => b.classList.remove('cdk-focused', 'cdk-mouse-focused'));")


def test_a_focus_class_on_the_pressed_button_is_not_the_press_acting(page):
    # (a) Angular Material's FocusMonitor classes (added at mousedown, after the arm) counted as the control acting:
    # no second click, #r stayed 1-100, and the run ended with a false done
    page.set_content(range_page(FOCUS_CLASSES))
    it, planner = interpreter(page, PressRT(), "next range")
    res = it.run('click "range next"\ndone "showing 101-200"')
    assert page.inner_text("#r") == "101-200", res["log"]
    assert res["status"] == "done" and not planner.calls and page.context.pages == [page]


def ripple_script(cls, style, layer=False):
    # mousedown adds a text-less span inside the button (in an absolute layer: MUI's TouchRipple-root), then animates it
    host = ("(() => { let r = b.querySelector('.layer'); if (!r) { r = document.createElement('span'); r.className = "
            "'layer'; r.style.cssText = 'position:absolute;inset:0;pointer-events:none'; b.appendChild(r); } return r; })()"
            if layer else "b")
    return ("const b = document.getElementById('b'); b.style.position = 'relative';"
            "b.addEventListener('mousedown', () => { const s = document.createElement('span');"
            f" s.className = '{cls}'; s.style.cssText = '{style}'; {host}.appendChild(s);"
            " setTimeout(() => { s.classList.add('leaving'); s.style.opacity = '0'; }, 0); });")


@pytest.mark.parametrize("cls, style, layer", [
    ("ripple", "", False),                                               # named as one
    ("MuiTouchRipple-ripple MuiTouchRipple-rippleVisible", "position:absolute;width:10px;height:10px", True),
    ("", "position:absolute;width:10px;height:10px;border-radius:50%", False),     # laid over the button
    ("r", "display:block;width:10px;height:10px", True),                 # in an absolute layer
])
def test_a_ripple_on_mousedown_is_not_the_press_acting(page, cls, style, layer):
    # (b) a ripple span added inside the button (MUI TouchRipple) made the eaten click "changed"
    page.set_content(counter_page("click", "range next").replace(
        "</body>", f"<script>{ripple_script(cls, style, layer)}</script></body>"))
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": next(e for e in env.observe() if e.label == "range next"), "op": "CLICK", "value": "",
             "command": "click range next"})
    assert page.inner_text("#n") == "1" and page.context.pages == [page]
    assert any("closed, clicked again" in x for x in lines), lines


@pytest.mark.parametrize("inner", ["<i class=\"fa fa-check\"></i>", "<span class=\"spinner-border\"></span>",
                                   "<svg width=\"10\" height=\"10\"></svg>"])
def test_an_icon_or_spinner_put_in_the_button_on_pointerdown_is_the_press_acting(page, inner):
    # the ripple rule stays narrow: a text-less icon / spinner / svg put IN the button's line is the control acting
    page.set_content("<html><body><button id='b'>Notify me</button>" + AD + "<script>const b = document."
                     f"getElementById('b'); b.addEventListener('pointerdown', () => b.insertAdjacentHTML('beforeend', "
                     f"'{inner}'));</script></body></html>")
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": next(e for e in env.observe() if e.label == "Notify me"), "op": "CLICK", "value": "",
             "command": "click Notify me"})
    assert page.evaluate("document.getElementById('b').children.length") == 1      # pressed once
    assert not any("closed, clicked again" in x for x in lines), lines


def test_a_ripple_named_toggle_that_acts_on_pointerdown_is_not_pressed_again(page):
    # a Materialize button is "waves-effect" itself: its own aria-pressed (set on pointerdown, with focus classes on
    # top) is the control acting - a second press would untoggle it
    page.set_content("<html><body><button id='b' class='waves-effect btn' aria-pressed='false'>Follow</button>" + AD
                     + "<script>const b = document.getElementById('b'); b.addEventListener('pointerdown', () => "
                     "b.setAttribute('aria-pressed', b.getAttribute('aria-pressed') === 'true' ? 'false' : 'true'));"
                     + FOCUS_CLASSES + "</script></body></html>")
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": next(e for e in env.observe() if e.label == "Follow"), "op": "CLICK", "value": "",
             "command": "click Follow"})
    assert page.get_attribute("#b", "aria-pressed") == "true"
    assert not any("closed, clicked again" in x for x in lines), lines


def test_a_request_started_by_hovering_is_not_the_press_acting(page):
    # (c) a prefetch on mouseenter (before the first pointerdown) was counted as the press's own call
    def handler(route):
        if route.request.url.endswith("/p"):
            route.fulfill(status=200, content_type="text/html", body=counter_page("click", "range next").replace(
                "</body>", "<script>document.getElementById('b').addEventListener('mouseenter', () => "
                           "fetch('/api/prefetch'));</script></body>"))
        else:
            route.fulfill(status=200, content_type="application/json", body="{}")
    page.route("http://shop.test/**", handler)
    page.goto("http://shop.test/p")
    asked = []
    page.on("request", lambda r: "/api/" in r.url and asked.append(r.url))
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": next(e for e in env.observe() if e.label == "range next"), "op": "CLICK", "value": "",
             "command": "click range next"})
    assert asked == ["http://shop.test/api/prefetch"]                   # the hover's call (one)
    assert page.inner_text("#n") == "1" and page.context.pages == [page]
    assert any("closed, clicked again" in x for x in lines), lines


def test_a_press_that_changed_the_page_without_its_click_is_checked_before_done(page):
    # a "changed" press (no click arrived) is no plain success: the planner sees it before `done` (once) and
    # decides; the control is pressed once
    page.set_content(counter_page("pointerup"))
    it, planner = interpreter(page, PressRT(), "add to cart", FakePlanner(patch=['done "added"'] * 3))
    res = it.run('click "Add to cart"\ndone "added"')
    assert page.inner_text("#n") == "1"
    assert len(planner.calls) == 1 and "pop-under" in planner.calls[0][1]["error"], planner.calls
    assert res["status"] == "done" and res["message"] == "added"


# --- R3: a lone copy hidden by opacity / visibility keeps its tight (shown) wrapper --------------------------------

CARD1 = ("<html><head><style>.card{width:300px;padding:10px;border:1px solid #ccc} .card button{opacity:0}"
         ".card:hover button{opacity:1}</style></head><body><a href='/'>Home</a><div class='card'><h3>Blue Lamp</h3>"
         "<p>Rs 499</p><div class='actions'><button onclick=\"document.title = 'saved'\">Save to wishlist</button>"
         "</div></div></body></html>")


def test_a_lone_opacity_hidden_copy_in_the_anchors_card_is_clicked(page):
    # the copy's box was its .actions div (shown: only the button is opacity:0), which does not hold "Blue Lamp":
    # nothing was revealed and the line failed with "unsure which element" (before E45 it was clicked)
    page.set_content(CARD1)
    it, planner = interpreter(page, ClickRT(), "save the lamp")
    res = it.run('click "Save to wishlist" near "Blue Lamp"\ndone "saved"')
    assert page.title() == "saved", res["log"]
    assert res["status"] == "done" and not planner.calls


def edit_table(url):
    if not url.endswith("/users"):
        return f"<html><head><title>edit</title></head><body><h1>Edit {url}</h1></body></html>"
    rows = "".join(f"<tr><td>user{n}</td><td>{n}0 posts</td><td>" + ("<a class='edit' href='/users/2/edit'>Edit</a>"
                   if n == 2 else "") + "</td></tr>" for n in (1, 2, 3))
    return ("<html><head><title>Users</title><style>td{padding:6px 12px} .edit{visibility:hidden}"
            "tr:hover .edit{visibility:visible}</style></head><body><a href='/'>Home</a>"
            f"<table><tbody>{rows}</tbody></table></body></html>")


def test_a_lone_visibility_hidden_edit_in_the_anchors_row_is_clicked(page):
    # the copy's box was its own <td>; its row (<tr>) holds the anchor
    page.route("http://u.test/**", lambda r: r.fulfill(status=200, content_type="text/html",
                                                        body=edit_table(r.request.url)))
    page.goto("http://u.test/users")
    it, planner = interpreter(page, ClickRT(), "edit user2")
    res = it.run('click "Edit" near "user2"\ndone "editing user2"')
    assert page.url.endswith("/users/2/edit"), (page.url, res["log"])
    assert res["status"] == "done" and not planner.calls


def test_a_lone_hidden_copy_in_another_row_fails_saying_so(page):
    # the line still fails to the planner - now saying the hidden copy is not next to the anchor
    open_users(page, edits=(1,))
    it, planner = interpreter(page, ClickRT(), "edit user2")
    it.run('click "edit" near "user2"\ndone "edited user2"')
    assert page.url.endswith("/users")
    err = planner.calls[0][1]["error"]
    assert "not next to" in err and "user2" in err and "unsure" not in err, err


def test_a_lone_hidden_copy_in_a_card_list_is_not_taken_for_another_card(page):
    # the walk up to a box that holds the anchor stops at the list: card 1's copy is not "near" card 2's title
    page.set_content("<html><head><style>.card{width:300px;padding:10px} .card button{opacity:0}"
                     ".card:hover button{opacity:1}</style></head><body><a href='/'>Home</a><div class='grid'>"
                     "<div class='card'><h3>Red Lamp</h3><div class='actions'><button onclick=\"document.title = "
                     "'saved red'\">Save to wishlist</button></div></div><div class='card'><h3>Blue Lamp</h3></div>"
                     "</div></body></html>")
    it, planner = interpreter(page, ClickRT(), "save the blue lamp")
    res = it.run('click "Save to wishlist" near "Blue Lamp"\ndone "saved"')
    assert page.title() != "saved red" and res["message"] == "gave up" and planner.calls


# --- R4: a change in another component's shadow root is the press acting --------------------------------------------

SHADOW_CART = ("<html><body><x-btn></x-btn><x-status></x-status>" + AD + """<script>
  customElements.define('x-status', class extends HTMLElement {
    constructor() { super(); this.attachShadow({mode: 'open'}).innerHTML = '<span id="n">0</span>'; } });
  customElements.define('x-btn', class extends HTMLElement {
    constructor() { super(); const r = this.attachShadow({mode: 'open'}); r.innerHTML = '<button>Add to cart</button>';
      r.querySelector('button').addEventListener('pointerup', () => {
        const n = document.querySelector('x-status').shadowRoot.getElementById('n');
        n.textContent = String(+n.textContent + 1); }); } });
</script></body></html>""")


def test_a_press_that_changed_a_sibling_components_shadow_root_is_not_repeated(page):
    page.set_content(SHADOW_CART)
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    env.act({"element": next(e for e in env.observe() if e.label == "Add to cart"), "op": "CLICK", "value": "",
             "command": "click Add to cart"})
    n = page.evaluate("document.querySelector('x-status').shadowRoot.getElementById('n').textContent")
    assert n == "1" and page.context.pages == [page]
    assert not any("closed, clicked again" in x for x in lines), lines


# --- second pass (the refix): the rules above stay narrow, the doubt stays until `done` ----------------------------

def press(page, label):
    lines = []
    env = PlaywrightEnv(page, bare_rt(), say=lines.append)
    out = env.act({"element": next(e for e in env.observe() if e.label == label), "op": "CLICK", "value": "",
                   "command": f"click {label}"})
    return out, lines


def test_a_request_started_by_hovering_and_still_running_is_not_the_press_acting(page):
    # (c) a slow prefetch has no resource entry yet when the press is checked: its start (before the first
    # pointerdown) is what tells it apart from the press's own call
    held = []

    def handler(route):
        url = route.request.url
        if url.endswith("/p"):
            route.fulfill(status=200, content_type="text/html", body=counter_page("click", "range next").replace(
                "</body>", "<script>document.getElementById('b').addEventListener('mouseenter', () => "
                           "fetch('/api/prefetch'));</script></body>"))
        elif "/api/prefetch" in url:
            held.append(route)                                         # still running at the check
        else:
            route.fulfill(status=200, content_type="application/json", body="{}")
    page.route("http://shop.test/**", handler)
    page.goto("http://shop.test/p")
    try:
        _, lines = press(page, "range next")
    finally:
        for r in held:
            r.fulfill(status=200, content_type="application/json", body="{}")
    assert held and page.inner_text("#n") == "1" and page.context.pages == [page]
    assert any("closed, clicked again" in x for x in lines), lines


def test_a_press_that_calls_what_hovering_called_is_the_press_acting(page):
    # the same address asked on mouseenter and by the press (pointerup): one of the two is the press's - no second
    # press (each call is told apart once, not twice: by its start and by its resource entry)
    asked = []
    page.route("http://shop.test/**", lambda r: r.fulfill(status=200, content_type="text/html", body=(
        "<html><body><button id='b'>Add to wishlist</button>" + AD + "<script>const b = document.getElementById('b');"
        "b.addEventListener('mouseenter', () => fetch('/api/wish'));"
        "b.addEventListener('pointerup', () => fetch('/api/wish'));</script></body></html>")
        if r.request.url.endswith("/p") else "{}"))
    page.goto("http://shop.test/p")
    page.on("request", lambda r: "/api/wish" in r.url and asked.append(r.url))
    _, lines = press(page, "Add to wishlist")
    page.wait_for_timeout(200)
    assert len(asked) == 2, asked                                       # the hover's and the press's, no third
    assert not any("closed, clicked again" in x for x in lines), lines


def test_a_focus_mode_class_toggled_by_the_press_is_the_press_acting(page):
    # focus / hover STATE classes are the element's state ("cdk-focused"), not any class naming focus: "focus-mode"
    # toggled on pointerdown is the control acting - a second press turned it off again
    page.set_content("<html><body><button id='b'>Focus mode</button>" + AD + "<script>document.getElementById('b')"
                     ".addEventListener('pointerdown', () => document.body.classList.toggle('focus-mode'));"
                     "</script></body></html>")
    _, lines = press(page, "Focus mode")
    assert page.evaluate("document.body.classList.contains('focus-mode')")
    assert not any("closed, clicked again" in x for x in lines), lines


def test_a_ripple_named_element_outside_the_button_that_changed_is_the_press_acting(page):
    # ripples live inside the pressed element: another Materialize button ("btn waves-effect") enabled by the press
    # is the control acting - a second press disabled it again
    page.set_content("<html><body><button id='b'>Select all</button><button id='del' class='btn waves-effect' "
                     "disabled>Remove</button>" + AD + "<script>document.getElementById('b').addEventListener("
                     "'pointerup', () => { const d = document.getElementById('del'); d.disabled = !d.disabled; });"
                     "</script></body></html>")
    _, lines = press(page, "Select all")
    assert not page.is_disabled("#del")
    assert not any("closed, clicked again" in x for x in lines), lines


def test_skeleton_rows_added_outside_the_button_are_the_press_acting(page):
    # text-less "MuiSkeleton-wave" placeholders put in the results list by the press are no ripple of the button
    page.set_content("<html><body><button id='b'>Load more</button><div id='res'></div>" + AD + "<script>"
                     "document.getElementById('b').addEventListener('pointerup', () => { for (let i = 0; i < 3; i++)"
                     " document.getElementById('res').insertAdjacentHTML('beforeend', '<span class=\"MuiSkeleton-root"
                     " MuiSkeleton-wave\" style=\"display:block;height:20px\"></span>'); });</script></body></html>")
    _, lines = press(page, "Load more")
    assert page.evaluate("document.getElementById('res').children.length") == 3
    assert not any("closed, clicked again" in x for x in lines), lines


def test_a_doubtful_press_is_still_shown_before_done_when_more_lines_follow(page):
    # the doubt about "Add to cart" (its click never arrived) is not cleared by the next line: `done` shows it
    page.set_content(counter_page("pointerup").replace(
        "</body>", "<button onclick=\"document.title = 'cart'\">View cart</button></body>"))
    it, planner = interpreter(page, PressRT(), "add to cart and view it", FakePlanner(patch=['done "added"'] * 3))
    res = it.run('click "Add to cart"\nclick "View cart"\ndone "added"')
    assert page.inner_text("#n") == "1" and page.title() == "cart"
    assert len(planner.calls) == 1 and "pop-under" in planner.calls[0][1]["error"], planner.calls
    assert res["status"] == "done" and res["message"] == "added"


def test_a_lone_hidden_copy_is_not_next_to_an_anchor_in_a_list_elsewhere(page):
    # R3, the other side: the first box up from the copy that holds "Blue Lamp" is the page - where "Blue Lamp" is
    # an item of a "Recently viewed" list that does not hold the copy (it is Red Lamp's)
    page.set_content("<html><head><style>.card{width:300px;padding:10px} .card button{opacity:0}"
                     ".card:hover button{opacity:1}</style></head><body><a href='/'>Home</a><main><div class='card'>"
                     "<h3>Red Lamp</h3><div class='actions'><button onclick=\"document.title = 'saved red'\">"
                     "Save to wishlist</button></div></div></main><aside><h4>Recently viewed</h4><ul><li>Blue Lamp"
                     "</li><li>Green Lamp</li></ul></aside></body></html>")
    it, planner = interpreter(page, ClickRT(), "save the blue lamp")
    res = it.run('click "Save to wishlist" near "Blue Lamp"\ndone "saved"')
    assert page.title() != "saved red" and res["message"] == "gave up" and planner.calls
    err = planner.calls[0][1]["error"]
    assert "not next to" in err and "Blue Lamp" in err, err


def test_a_lists_bulk_delete_is_not_next_to_one_of_its_rows(page):
    # the only hidden "Delete" is the list's own (its toolbar, shown on hovering the list): its box (the list) holds
    # "user2", but only in a row the copy is not in - hovering the list and clicking it deleted every row
    page.set_content("<html><head><style>.bulk{display:none} #l:hover .bulk{display:inline-block} li{height:30px}"
                     "</style></head><body><a href='/'>Home</a><div id='l'><div class='bar'><button class='bulk' "
                     "onclick=\"document.querySelectorAll('#l li.row').forEach((r) => r.remove())\">Delete</button>"
                     "</div><ul><li class='row'><span>user1</span></li><li class='row'><span>user2</span></li></ul>"
                     "</div></body></html>")
    it, planner = interpreter(page, ClickRT(), "delete user2", allow_irreversible=True)
    res = it.run('click "Delete" near "user2"\ndone "deleted user2"')
    assert page.evaluate("document.querySelectorAll('#l li.row').length") == 2, res["log"]
    err = planner.calls[0][1]["error"]
    assert "not next to" in err and "user2" in err, err


def test_a_tables_header_action_is_not_next_to_a_row(page):
    # the only hidden "Export" sits in the header row; "user2" is in a body row without it
    page.set_content("<html><head><style>th .x{opacity:0} tr:hover .x{opacity:1} td,th{padding:6px}</style></head>"
                     "<body><a href='/'>Home</a><table><thead><tr><th>Name</th><th><button class='x' onclick=\""
                     "document.title = 'exported all'\">Export</button></th></tr></thead><tbody><tr><td>user1</td>"
                     "<td>1</td></tr><tr><td>user2</td><td>2</td></tr></tbody></table></body></html>")
    it, planner = interpreter(page, ClickRT(), "export user2")
    res = it.run('click "Export" near "user2"\ndone "exported user2"')
    assert page.title() != "exported all", res["log"]
    assert "not next to" in planner.calls[0][1]["error"]


def test_a_shown_copy_in_another_row_and_a_hidden_one_that_never_shows_fail_saying_so(page):
    # R1: row 2's own Delete is hidden for good, row 1's shows (the mouse is still there): nothing is clicked and the
    # planner is told the copy next to the anchor is hidden (not "cannot find item2" - item2 is on the page)
    page.set_content(delete_rows().replace("</style>", " .row button.gone{display:none !important}</style>").replace(
        "<span>item2</span><button ", "<span>item2</span><button class='gone' "))
    page.hover("#l li >> nth=0")
    page.wait_for_timeout(100)
    it, planner = interpreter(page, ClickRT(), "delete item2", allow_irreversible=True)
    it.run('click "Delete" near "item2"\ndone "deleted item2"')
    assert left(page) == ["item1", "item2", "item3", "item4"]
    err = planner.calls[0][1]["error"]
    assert "hidden" in err and "item2" in err and "cannot find" not in err, err
