r"""
RESEARCH E36: icon and badge controls. The collector named an element by its visible text first, so the
saucedemo cart link was "1" (its badge) or was dropped when the badge was empty. Text that is empty or only
digits/symbols now gives way to aria-label / title / alt, then to the developer's own words (data-test, id,
class, an icon's class, the link's path), with a count kept as a suffix. Normal text labels never change.
Offline pages, real Chromium (Playwright).
    .venv\Scripts\python -m pytest tests\test_icon_labels.py -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract                                             # noqa: E402

BOX = 'style="display:inline-block;width:32px;height:32px"'                # icons have a size from CSS
# data-k only names the element for the test (an id would itself be a label source)
PAGE = f"""<html><body>
<div class="shopping_cart_container" id="shopping_cart_container">
  <a data-k="cart" class="shopping_cart_link" data-test="shopping-cart-link" href="#" {BOX}><span
     class="shopping_cart_badge" data-test="shopping-cart-badge">1</span></a></div>
<div class="shopping_cart_container"><a data-k="cart-empty" class="shopping_cart_link"
     data-test="shopping-cart-link" href="#" {BOX}></a></div>
<button data-k="bell" aria-label="Notifications"><svg width="16" height="16"></svg><span>99+</span></button>
<a data-k="cart-aria" aria-label="Cart, 2 items" href="/cart"><svg width="16" height="16"></svg><span>2</span></a>
<button data-k="close" aria-label="Close">&times;</button>
<button data-k="eye" aria-label="Show password">&#x1F441;</button>
<button data-k="plus" class="qty-plus">+</button>
<button data-k="minus" class="qty-minus">&minus;</button>
<a data-k="page2" class="page-link" href="?page=2">2</a>
<a data-k="page3" class="page-link" aria-label="Page 3" href="?page=3">3</a>
<button data-k="add" class="btn_inventory" data-test="add-to-cart-sauce-labs-backpack">Add to cart</button>
<a data-k="mini-cart" href="#cart" id="cart">Cart (1)</a>
<button data-k="initials" aria-label="Account menu">AA</button>
<input data-k="user" id="user-name" data-test="username" placeholder="Username">
<a data-k="trash" href="#" class="btn btn-link" {BOX}><i class="fa fa-trash"></i></a>
<button data-k="lucide" class="p-2 rounded hover:bg-gray-100" {BOX}><svg class="lucide lucide-trash-2 w-4 h-4"
        width="16" height="16"></svg></button>
<button data-k="utility" class="p-2 rounded-full hover:bg-gray-100" {BOX}><svg class="w-4 h-4"></svg></button>
<button data-k="hashed" class="css-1x2y3z sc-bdVaJa" {BOX}></button>
<a data-k="cart-path" href="http://localhost:8000/shop/cart.html" {BOX}><svg width="16" height="16"></svg></a>
<a data-k="thumb" id="thumbnail" href="/watch?v=1" style="display:block;width:360px;height:200px"></a>
</body></html>"""


@pytest.fixture(scope="module")
def labels():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        page = b.new_page(viewport={"width": 1000, "height": 900})
        page.set_content(PAGE)
        out = {page.eval_on_selector(e.selector, "el => el.dataset.k || ''"): e.label for e in extract(page)}
        b.close()
    return out


def test_badge_count_becomes_a_suffix_of_the_developers_name(labels):
    assert labels["cart"] == "shopping cart (1)"            # saucedemo: was "1"


def test_empty_icon_link_gets_a_name_instead_of_being_dropped(labels):
    assert labels["cart-empty"] == "shopping cart"          # saucedemo, empty cart: was not listed


def test_aria_label_names_a_badge_and_keeps_the_count(labels):
    assert labels["bell"] == "Notifications (99+)"
    assert labels["cart-aria"] == "Cart, 2 items"           # the name already says the count


def test_symbols_give_way_to_aria_label(labels):
    assert labels["close"] == "Close"
    assert labels["eye"] == "Show password"
    assert labels["page3"] == "Page 3"


def test_symbols_without_a_name_keep_the_symbol_next_to_the_code_words(labels):
    assert labels["plus"] == "qty plus (+)"                 # + and - must stay apart
    assert labels["minus"] == "qty minus (−)"


def test_page_number_that_is_the_elements_own_text_is_unchanged(labels):
    assert labels["page2"] == "2"


def test_normal_text_labels_are_unchanged(labels):
    assert labels["add"] == "Add to cart"
    assert labels["mini-cart"] == "Cart (1)"
    assert labels["initials"] == "AA"
    assert labels["user"] == "Username"


def test_icon_class_and_link_path(labels):
    assert labels["trash"] == "trash"                       # fa fa-trash, inside a "btn btn-link"
    assert labels["lucide"] == "trash"                      # lucide-trash-2 inside Tailwind utilities
    assert labels["cart-path"] == "cart"                    # /shop/cart.html


def test_meaningless_code_words_and_big_boxes_still_dropped(labels):
    assert "utility" not in labels                          # only Tailwind utility classes
    assert "hashed" not in labels                           # CSS-in-JS hashes
    assert "thumb" not in labels                            # a big empty box is a card/overlay, not an icon


def test_extension_reads_pages_with_the_same_collector():
    src, ext = ROOT / "dompilot" / "collect.js", ROOT / "extension" / "collect.js"
    assert src.read_bytes() == ext.read_bytes()             # server.py syncs it too; keep the copy current
