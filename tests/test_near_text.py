r"""
RESEARCH E32: `click X near "<text>"` when the text is not an element (a product name in a card,
a table cell). Real Chromium, PlaywrightEnv.nearest.
    .venv\Scripts\python -m pytest tests\test_near_text.py -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract                                             # noqa: E402
from plan_run import PlaywrightEnv                                        # noqa: E402

SHOP = (ROOT / "tests" / "fixtures" / "mini_app" / "shop.html").read_text(encoding="utf-8")
# cards in a grid: each button sits geometrically closer to the NEXT card's title than to its own
GRID = """<html><body><div style="display:flex;gap:4px">
  <div style="width:200px"><button>Add to cart</button><p style="margin-top:120px"><b>Red</b> Lamp</p></div>
  <div style="width:200px"><p>Blue Mug</p><button style="margin-top:110px">Add to cart</button></div>
</div></body></html>"""
TABLE = """<table><tr><td>Invoice 7</td><td><button>Delete</button></td></tr>
<tr><td>Invoice 8</td><td><button>Delete</button></td></tr>
<tr><td>Invoice 9</td><td><button>Delete</button></td></tr></table>"""


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


def pick(browser, html, label, anchor):
    page = browser.new_page()
    page.set_content(html)
    els = extract(page)
    copies = [e for e in els if e.label == label]
    el = PlaywrightEnv(page, rt=None).nearest(anchor, copies)
    result = None if el is None else copies.index(el)
    page.close()
    return result


def test_list_items(browser):
    assert pick(browser, SHOP, "Add to cart", "Green Plant") == 2
    assert pick(browser, SHOP, "Add to cart", "blue mug") == 0          # case and spacing don't matter


def test_same_card_beats_closer_on_screen(browser):
    assert pick(browser, GRID, "Add to cart", "Red Lamp") == 0          # name split over <b>
    assert pick(browser, GRID, "Add to cart", "Blue Mug") == 1


def test_table_row(browser):
    assert pick(browser, TABLE, "Delete", "Invoice 8") == 1


def test_text_not_on_page(browser):
    assert pick(browser, SHOP, "Add to cart", "Teapot") is None
