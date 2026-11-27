r"""
RESEARCH E39 (review of E37/E38, findings 7, 23-25, 27-30): the collector on web-component pages, hover menus and
dialogs. Real Chromium (one browser for the module), offline pages, no model.
    .venv\Scripts\python -m pytest tests\test_e39_collector.py -q
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract, locate                                     # noqa: E402
from plan_run import PlaywrightEnv                                        # noqa: E402


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    yield pg
    pg.close()


def by_label(els, text):
    return next((e for e in els if e.label.strip() == text), None)


# --- findings 7 + 23: shadow-DOM elements in page order, `near` finds them -------------------------------------

CARDS = """<html><body>
<product-card data-k="red"><a href="/p/1">Red Lamp</a></product-card>
<product-card data-k="blue"><a href="/p/2">Blue Vase</a></product-card>
<product-card data-k="green"><a href="/p/3">Green Mug</a></product-card>
<script>
customElements.define('product-card', class extends HTMLElement {
  connectedCallback() {
    const r = this.attachShadow({ mode: 'open' });
    r.innerHTML = '<div style="border:1px solid #ccc;padding:8px;margin:6px;width:240px"><slot></slot><br>' +
                  '<button>Add to cart</button></div>';
    r.querySelector('button').addEventListener('click', () => document.body.dataset.added = this.dataset.k);
  }
});
</script></body></html>"""


def test_shadow_elements_are_numbered_in_page_order(page):
    page.set_content(CARDS)
    labels = [e.label for e in extract(page)]
    assert labels == ["Red Lamp", "Add to cart", "Blue Vase", "Add to cart", "Green Mug", "Add to cart"]


def test_near_a_link_anchor_takes_the_button_of_the_same_card(page):
    page.set_content(CARDS)
    els = extract(page)
    # plan_lang._near, page-order branch: the copy closest to the anchor in index order, after it on a tie
    order = {e.index: i for i, e in enumerate(els)}
    ai = order[by_label(els, "Green Mug").index]
    group = [e for e in els if e.label == "Add to cart"]
    el = min(group, key=lambda e: (abs(order[e.index] - ai), order[e.index] < ai))
    locate(page, el).click(timeout=3000)
    assert page.evaluate("document.body.dataset.added") == "green"


def test_near_text_finds_shadow_candidates(page):
    page.set_content(CARDS)
    copies = [e for e in extract(page) if e.label == "Add to cart"]
    el = PlaywrightEnv(page, rt=None).nearest("Green Mug", copies)
    assert el is not None
    locate(page, el).click(timeout=3000)
    assert page.evaluate("document.body.dataset.added") == "green"


INFO = """<html><body>
<info-card name="Red Lamp" data-k="red"></info-card><info-card name="Blue Vase" data-k="blue"></info-card>
<info-card name="Green Mug" data-k="green"></info-card>
<script>
customElements.define('info-card', class extends HTMLElement {
  connectedCallback() {
    const r = this.attachShadow({ mode: 'open' });
    r.innerHTML = '<div style="margin:6px;width:240px"><h3></h3><button>Details</button></div>';
    r.querySelector('h3').textContent = this.getAttribute('name');
    r.querySelector('button').addEventListener('click', () => document.body.dataset.opened = this.dataset.k);
  }
});
</script></body></html>"""


def test_near_text_reads_text_inside_shadow_roots(page):
    page.set_content(INFO)
    copies = [e for e in extract(page) if e.label == "Details"]
    assert len(copies) == 3
    el = PlaywrightEnv(page, rt=None).nearest("Blue Vase", copies)
    assert el is not None
    locate(page, el).click(timeout=3000)
    assert page.evaluate("document.body.dataset.opened") == "blue"


# --- finding 27: no cap that drops deep shadow trees ------------------------------------------------------------

DEEP = """<html><body><div id="leaves"></div><outer-x></outer-x>
<script>
customElements.define('leaf-x', class extends HTMLElement {
  connectedCallback() { this.attachShadow({ mode: 'open' }).innerHTML = '<span>*</span>'; } });
customElements.define('inner-x', class extends HTMLElement {
  connectedCallback() { this.attachShadow({ mode: 'open' }).innerHTML = '<button>Deep button</button>'; } });
customElements.define('outer-x', class extends HTMLElement {
  connectedCallback() { this.attachShadow({ mode: 'open' }).innerHTML = '<div><inner-x></inner-x></div>'; } });
const box = document.getElementById('leaves');
for (let i = 0; i < 250; i++) box.appendChild(document.createElement('leaf-x'));
</script></body></html>"""


def test_shadow_trees_below_many_components_are_read(page):
    page.set_content(DEEP)
    assert by_label(extract(page), "Deep button") is not None


# --- findings 24, 29, 30: hover menus -----------------------------------------------------------------------------

HOVER2 = """<html><head><style>.wrap { width: 220px; height: 120px; background: #ddd; } .wrap .menu { display: none; }
.wrap:hover .menu { display: flex; }</style></head><body>
<div class="wrap"><img alt="Profile picture" width="100" height="100">
  <div class="menu"><button onclick="document.body.dataset.did = 'change'">Change photo</button>
                    <button onclick="document.body.dataset.did = 'remove'">Remove photo</button></div></div>
<button>Save</button></body></html>"""


@pytest.mark.parametrize("item,did", [("Change photo", "change"), ("Remove photo", "remove")])
def test_every_item_of_a_hover_menu_can_be_revealed(page, item, did):
    page.set_content(HOVER2)
    env = PlaywrightEnv(page, rt=None)
    assert by_label(env.observe(), item) is None
    assert env.reveal(item) is True
    el = by_label(env.observe(), item)
    assert el is not None
    locate(page, el).click(timeout=3000)
    assert page.evaluate("document.body.dataset.did") == did


NAV = ("<html><head><style>.wrap { width: 220px; height: 120px; background: #ddd; } .wrap .menu { display: none; }"
       ".wrap:hover .menu { display: flex; } .sub { display: none; }</style></head><body><nav><ul>"
       + "".join(f'<li>Cat {i}<div class="sub"><a href="/c/{i}">Category {i}</a></div></li>' for i in range(70))
       + """</ul></nav><div class="wrap"><img alt="Profile picture" width="100" height="100">
  <div class="menu"><button onclick="document.body.dataset.did = 'remove'">Remove photo</button></div></div>
</body></html>""")


def test_hover_target_after_many_hidden_nav_links_is_found(page):
    page.set_content(NAV)
    env = PlaywrightEnv(page, rt=None)
    assert env.reveal("Remove photo") is True
    el = by_label(env.observe(), "Remove photo")
    assert el is not None
    locate(page, el).click(timeout=3000)
    assert page.evaluate("document.body.dataset.did") == "remove"


def test_hover_that_shows_nothing_is_not_a_reveal(page):
    page.set_content("<html><body><div style='width:200px;height:80px'>Box<button style='display:none'>Archive</button>"
                     "</div><button>Save</button></body></html>")
    assert PlaywrightEnv(page, rt=None).reveal("Archive") is False   # hidden for good: hovering the box shows nothing


PORTAL = ("<html><body><div id='app'><button>Save</button></div><div id='portal' style='display:none'>"
          + "".join(f"<button>Menu item {i}</button>" for i in range(400))
          + "<button></button>" * 100 + "</div></body></html>")


def test_a_read_pays_one_style_lookup_per_hidden_element(page):
    page.set_content(PORTAL)
    page.evaluate("""() => { const g = window.getComputedStyle; window.__calls = 0;
                             window.getComputedStyle = function (...a) { window.__calls++; return g.apply(this, a); }; }""")
    assert [e.label for e in extract(page)] == ["Save"]
    assert page.evaluate("window.__calls") <= 500 + 20      # 500 hidden buttons: one visible() each, no ancestor walk


# --- findings 25 + 28 (and 2): the dialog / modal flags -----------------------------------------------------------

def flags(page, html, *labels):
    page.set_content(html)
    page.wait_for_timeout(50)
    els = extract(page)
    out = {}
    for lab in labels:
        e = by_label(els, lab)
        out[lab] = None if e is None else (e.dialog, e.modal)
    return out


SHOWN = """<html><body><button>Outside</button>
<div role="dialog" aria-modal="true"><p>Delete user?</p><button>Delete user</button></div>
<div role="dialog" aria-label="Cookies" style="position:fixed;bottom:0;left:0;right:0"><button>Accept all</button></div>
<div role="alertdialog"><button>Discard</button></div>
</body></html>"""


def test_shown_dialogs_are_flagged_and_only_modal_ones_are_modal(page):
    f = flags(page, SHOWN, "Outside", "Delete user", "Accept all", "Discard")
    assert f == {"Outside": (False, False), "Delete user": (True, True), "Accept all": (True, False),
                 "Discard": (True, True)}


def test_dialog_elements_open_and_modal(page):
    page.set_content("<html><body><button>Outside</button><dialog id='a'><button>Plain</button></dialog>"
                     "<dialog id='b'><button>Modal one</button></dialog></body></html>")
    page.evaluate("document.getElementById('a').show(); document.getElementById('b').showModal()")
    els = extract(page)
    assert (by_label(els, "Plain").dialog, by_label(els, "Plain").modal) == (True, False)
    assert (by_label(els, "Modal one").dialog, by_label(els, "Modal one").modal) == (True, True)
    assert (by_label(els, "Outside").dialog, by_label(els, "Outside").modal) == (False, False)


HIDDEN_DIALOGS = """<html><body><button>Outside</button>
<div role="dialog" aria-modal="true" style="opacity:0;pointer-events:none"><button>Accept all cookies</button></div>
<div style="opacity:0"><div role="dialog"><button>Faded parent</button></div></div>
<div role="dialog" style="position:fixed;top:-3000px;left:0"><button>Slid up</button></div>
<div role="dialog" style="position:fixed;bottom:0;left:0;right:0;transform:translateY(100%)"><button>Slid down</button></div>
<div role="dialog" aria-modal="true" aria-hidden="true"><button>Aria hidden</button></div>
<div role="dialog" inert><button>Inert one</button></div>
</body></html>"""


def test_dialogs_that_are_not_really_shown_are_not_flagged(page):
    f = flags(page, HIDDEN_DIALOGS, "Outside", "Accept all cookies", "Faded parent", "Slid up", "Slid down",
              "Aria hidden", "Inert one")
    for lab, v in f.items():
        assert v in (None, (False, False)), (lab, v)


HEADLESS_UI = """<html><body><button>Outside</button>
<div role="dialog" aria-modal="true" style="position:relative;z-index:10">
  <div style="position:fixed;inset:0;background:rgba(0,0,0,.25)"></div>
  <div style="position:fixed;inset:0;overflow-y:auto"><div style="margin:100px auto;width:300px;background:#fff">
    <button>Got it</button></div></div></div></body></html>"""


def test_a_zero_height_dialog_wrapper_with_fixed_panels_is_shown(page):
    assert flags(page, HEADLESS_UI, "Got it")["Got it"] == (True, True)    # Headless UI's markup


SHADOW_DIALOGS = """<html><body><button>Outside</button>
<div role="dialog" aria-modal="true"><x-btn label="Delete user"></x-btn></div>
<sl-dialog><button>Cancel</button><button>Confirm delete</button></sl-dialog>
<md-dialog><button>Keep</button></md-dialog>
<script>
customElements.define('x-btn', class extends HTMLElement {
  connectedCallback() { this.attachShadow({ mode: 'open' }).innerHTML = `<button>${this.getAttribute('label')}</button>`; } });
customElements.define('sl-dialog', class extends HTMLElement {
  connectedCallback() { this.attachShadow({ mode: 'open' }).innerHTML =
    '<div role="dialog" aria-modal="true" style="border:1px solid #000;padding:8px"><slot></slot><button>Close</button></div>'; } });
customElements.define('md-dialog', class extends HTMLElement {
  connectedCallback() { const r = this.attachShadow({ mode: 'open' });
    r.innerHTML = '<dialog><slot></slot></dialog>'; r.querySelector('dialog').showModal(); } });
</script></body></html>"""


def test_dialogs_across_shadow_boundaries_are_flagged(page):
    f = flags(page, SHADOW_DIALOGS, "Outside", "Delete user", "Cancel", "Confirm delete", "Close", "Keep")
    assert f["Outside"] == (False, False)
    for lab in ("Delete user", "Cancel", "Confirm delete", "Close", "Keep"):
        assert f[lab] == (True, True), (lab, f[lab])


# --- the modal flag reaches the extension's reader and the server ----------------------------------------------

def test_extension_reader_carries_the_modal_flag(page):
    src = (ROOT / "extension" / "panel.js").read_text(encoding="utf-8")
    funcs = "".join(re.search(rf"async function {n}\(.*?\n}}\n", src, re.S).group(0) for n in ("collectFrames", "readPage"))
    page.set_content("<html><body></body></html>")
    out = page.evaluate("""(funcs) => {
      const chrome = { tabs: { get: async () => ({ url: 'u', title: 't' }) }, scripting: { executeScript: async (o) =>
        o.files ? [] : o.target.allFrames ? [{ frameId: 0, result: [{ role: 'button', label: 'OK', dialog: true, modal: true },
                                                                  { role: 'button', label: 'Page', dialog: false }] }]
                                          : [{ result: 'text' }] } };
      let frameOf = [];
      return eval(funcs + '; readPage(1)');
    }""", funcs)
    assert [(e["label"], e["dialog"], e["modal"]) for e in out["elements"]] == [("OK", True, True), ("Page", False, False)]


def test_server_env_carries_the_modal_flag():
    from server import ExtensionEnv
    env = ExtensionEnv({"elements": [{"index": 0, "role": "button", "label": "OK", "dialog": True, "modal": True},
                                     {"index": 1, "role": "button", "label": "Page"}]})
    assert [(e.dialog, e.modal) for e in env.elements] == [(True, True), (False, False)]


def test_extension_collector_is_the_same_file():
    assert (ROOT / "extension" / "collect.js").read_bytes() == (ROOT / "dompilot" / "collect.js").read_bytes()
