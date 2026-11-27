r"""
RESEARCH E34: the exact-label fast path (runtime.Runtime.exact_match) - when it may skip the model, and when not.
    .venv\Scripts\python -m pytest tests\test_exact.py -q
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
from extractor import Element                                             # noqa: E402
from runtime import Runtime                                               # noqa: E402

E = lambda i, role, label, href="": Element(index=i, role=role, label=label, selector=f"[x='{i}']", href=href)  # noqa: E731
PAGE = [E(0, "input", "Username"), E(1, "input", "Password"), E(2, "button", "Log in"),
        E(3, "link", "Home", "/"), E(4, "link", "Home", "/"), E(5, "button", "Add to cart"), E(6, "button", "Add to cart"),
        E(7, "select", "Sort by"), E(8, "link", "Help", "/help"), E(9, "link", "Help", "/support")]
X = Runtime.exact_match


def test_unique_exact_labels():
    assert X("click Log in", PAGE) == ("CLICK", PAGE[2])
    assert X('click   "log  IN"', PAGE) == ("CLICK", PAGE[2])            # case / spacing / quotes
    assert X("type demo into Username", PAGE) == ("TYPE", PAGE[0])
    assert X("select Price (low to high) from Sort by", PAGE) == ("SELECT", PAGE[7])


def test_copies_to_the_same_place_count_as_one():
    assert X("open Home", PAGE) == ("CLICK", PAGE[3])


def test_ambiguous_or_partial_goes_to_the_model():
    assert X("click Add to cart", PAGE) is None                             # two buttons, no link
    assert X("open Help", PAGE) is None                                     # same label, different places
    assert X("click Log", PAGE) is None                                     # partial label
    assert X("click Username", PAGE) is None                                # a click on a text field: model decides
    assert X("type demo into Log in", PAGE) is None                         # wrong role for typing
    assert X("type cats into the search box", PAGE) is None
    assert X("go back", PAGE) is None


def test_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("DOMPILOT_EXACT", "0")
    assert X("click Log in", PAGE) is None
