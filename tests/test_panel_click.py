r"""
The extension's actInPage (copied from extension/panel.js at test time) must click like a person:
links navigate, checkboxes tick, submit buttons submit, and widgets that need a positioned click
after pointer/mouse down-up react (RESEARCH E31: JW Player's caption menu ignored el.click()).
    .venv\Scripts\python -m pytest tests\test_panel_click.py -q
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
ACT = re.search(r"function actInPage\(.*?\n}\n", (ROOT / "extension" / "panel.js").read_text(encoding="utf-8"),
                re.S).group(0)

PAGE = """<html><body>
<a id="a" href="#moved">Go</a>
<input id="c" type="checkbox">
<form id="f" onsubmit="event.preventDefault(); document.body.dataset.sent = 'yes'"><button id="s">Send</button></form>
<div id="w" role="button" style="width:80px;height:30px">Widget</div>
<script>
  // like JW Player: needs pointerdown first and a click with a position
  let down = false;
  w.addEventListener('pointerdown', () => down = true);
  w.addEventListener('click', (e) => { if (down && e.clientX > 0) document.body.dataset.widget = 'on'; });
</script>
</body></html>"""


@pytest.fixture()
def page():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page()
        pg.set_content(PAGE)
        for i, el_id in enumerate(["a", "c", "s", "w"]):
            pg.evaluate(f"document.getElementById('{el_id}').setAttribute('data-dompilot', '{i}')")
        yield pg
        b.close()


def click(page, index):
    return page.evaluate(f"([i]) => {{ {ACT}; return actInPage(i, 'CLICK', '', false); }}", [str(index)])


def test_link_navigates(page):
    assert click(page, 0)["ok"]
    assert page.evaluate("location.hash") == "#moved"


def test_checkbox_ticks(page):
    click(page, 1)
    assert page.evaluate("document.getElementById('c').checked") is True


def test_submit_button_submits(page):
    click(page, 2)
    assert page.evaluate("document.body.dataset.sent") == "yes"


def test_widget_needing_a_real_click_sequence(page):
    click(page, 3)
    assert page.evaluate("document.body.dataset.widget") == "on"
