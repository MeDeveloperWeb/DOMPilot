r"""
RESEARCH E37 (bench findings F1, F4, F6): what the collector must see on component-library pages.
Real Chromium, offline pages.
    .venv\Scripts\python -m pytest tests\test_e37_collector.py -q
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
from extractor import extract, locate                                     # noqa: E402

PAGE = """<html><head><style>
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0,0,0,0); margin: -1px; }
.card { display: block; border: 1px solid #ccc; padding: 8px; width: 240px; }
</style></head><body>
<div role="combobox" tabindex="0" aria-label="Sort by">Sort by: Featured</div>
<div role="listbox">
  <div role="option" tabindex="-1">Price: Low to High</div>
  <div role="option" tabindex="-1">Price: High to Low</div>
</div>
<label class="card"><input type="radio" class="sr-only" name="d" value="std" checked> Standard delivery</label>
<label class="card"><input type="radio" class="sr-only" name="d" value="exp" id="exp"> Express delivery</label>
<div role="switch" aria-checked="false" tabindex="0">Show when I am online</div>
<div role="dialog" aria-modal="true"><p>Delete user?</p><button>Cancel</button><button>Delete user</button></div>
<button>Outside</button>
</body></html>"""


@pytest.fixture(scope="module")
def page():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page()
        pg.set_content(PAGE)
        yield pg
        b.close()


def by_label(els, text):
    return next((e for e in els if e.label.strip() == text), None)


def test_dropdown_options_and_switches_are_collected(page):
    els = extract(page)
    assert by_label(els, "Price: High to Low") is not None
    assert by_label(els, "Price: Low to High") is not None
    sw = by_label(els, "Show when I am online")
    assert sw is not None and sw.role == "checkbox"


def test_hidden_radio_is_collected_through_its_label_and_clicking_it_checks_it(page):
    els = extract(page)
    exp = next((e for e in els if "Express delivery" in e.label), None)
    assert exp is not None and exp.role == "radio"
    locate(page, exp).click(timeout=3000)
    assert page.evaluate("document.getElementById('exp').checked") is True


def test_elements_inside_an_open_dialog_are_flagged(page):
    els = extract(page)
    assert by_label(els, "Delete user").dialog is True and by_label(els, "Cancel").dialog is True
    assert by_label(els, "Outside").dialog is False


SHADOW = """<html><body><button>Outside</button><token-box></token-box>
<script>
customElements.define('token-box', class extends HTMLElement {
  connectedCallback() {
    const r = this.attachShadow({ mode: 'open' });
    r.innerHTML = '<label for="tn">Token name</label><input id="tn"><button id="nt">New token</button>';
    r.getElementById('nt').addEventListener('click', () => document.body.dataset.made = r.getElementById('tn').value);
  }
});
</script></body></html>"""


def test_shadow_dom_elements_are_read_and_usable(page):
    import re
    ROOT = Path(__file__).resolve().parent.parent
    act = re.search(r"function actInPage\(.*?\n}\n", (ROOT / "extension" / "panel.js").read_text(encoding="utf-8"), re.S).group(0)
    if True:
        pg = page.context.browser.new_page()         # the module browser (one sync Playwright per thread)
        pg.set_content(SHADOW)
        els = extract(pg)
        name, new = by_label(els, "Token name"), by_label(els, "New token")
        assert name is not None and name.role == "input" and new is not None
        locate(pg, name).fill("ci-bot")                                  # Playwright pierces open shadow roots
        idx = re.search(r'"(\d+)"', new.selector).group(1)               # the extension's own click code finds it too
        assert pg.evaluate(f"([i]) => {{ {act}; return actInPage(i, 'CLICK', '', false); }}", [idx])["ok"]
        assert pg.evaluate("document.body.dataset.made") == "ci-bot"
        pg.close()


HOVER = """<html><head><style>.wrap { width: 220px; height: 120px; background: #ddd; } .wrap .menu { display: none; }
.wrap:hover .menu { display: flex; }</style></head><body>
<div class="wrap"><img alt="Profile picture" width="100" height="100">
  <div class="menu"><button onclick="document.body.dataset.removed = 'yes'">Remove photo</button></div></div>
<button>Save</button></body></html>"""


def test_hover_menu_is_revealed_by_hovering_its_container(page):
    from plan_run import PlaywrightEnv
    pg = page.context.browser.new_page()
    pg.set_content(HOVER)
    env = PlaywrightEnv(pg, rt=None)
    assert by_label(env.observe(), "Remove photo") is None              # hidden until the mouse is over it
    assert env.reveal("Remove photo") is True
    el = by_label(env.observe(), "Remove photo")
    assert el is not None
    locate(pg, el).click(timeout=3000)
    assert pg.evaluate("document.body.dataset.removed") == "yes"
    assert env.reveal("Delete everything") is False                       # nothing hidden by that name
    pg.close()
