"""Laya adapter: page format, history and the value/op rules (no model needed)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
from laya_adapter import filled_from, history_of, make_page, value_from  # noqa: E402
from laya_model import build_request  # noqa: E402
from runtime import op_of, words  # noqa: E402


def test_values():
    assert value_from("type standard_user into the username field") == "standard_user"
    assert value_from("enter 9876543210 as the telephone number") == "9876543210"
    assert value_from("type cheap flights to goa in the search box") == "cheap flights to goa"
    assert value_from('type "Breakfast Week" into Choose a title') == "Breakfast Week"
    assert value_from("select Option 2 from the dropdown") == "Option 2"
    assert value_from("search for Alan Turing") == "Alan Turing"
    assert value_from("click login") == ""


def test_ops():
    assert op_of("click login") == "CLICK"
    assert op_of("open the Travel category") == "CLICK"
    assert op_of("type x into y") == "TYPE"
    assert op_of("search for x") == "TYPE"
    assert op_of("select a from b") == "SELECT"
    assert op_of("add extra cheese") is None


def test_page_and_request():
    items = [("link", "Travel"), ("input", "Search"), ("select", "Size"), ("checkbox", "Extra cheese")]
    page = make_page(items, "https://x.com/", "X", "some text", options={2: ["Small", "Large"]})
    kinds = [(a["kind"], a.get("node")) for a in page["actions"]]
    assert ("click", 0) in kinds and ("fill", 1) in kinds and ("click", 1) in kinds
    assert ("select", 2) in kinds and ("click", 3) in kinds
    _, questions, targets, controls = build_request(page, "open Travel", [])
    assert set(targets) == {"CLICK", "TYPE_TEXT", "SELECT"}
    assert {a["node"] for a in targets["CLICK"].values()} == {0, 1, 3}
    assert {a["node"] for a in targets["TYPE_TEXT"].values()} == {1}
    assert len(targets["SELECT"]) == 2 and "operation" in questions


def test_filled_values():
    hist = ["[input] Username -> TYPE: standard_user", "[link] Travel -> CLICK"]
    assert filled_from(hist) == {"username": "standard_user"}
    page = make_page([("input", "Username"), ("input", "Password")], filled=filled_from(hist))
    fills = {a["label"]: a["current_value"] for a in page["actions"] if a["kind"] == "fill"}
    assert fills == {"Username": "standard_user", "Password": ""}


def test_words():
    assert words("open shopping cart") == {"open", "shopping", "cart"}
    assert not words("shopping cart") & words("Login")
    assert words("Add to cart") & words("Add to cart")


def test_history():
    h = history_of(["[link]  Travel -> CLICK", "[textbox]  Search -> TYPE: goa"])
    assert h[0] == {"action": "[link] Travel", "kind": "click", "text": None, "page_changed": True}
    assert h[1]["kind"] == "fill" and h[1]["text"] == "goa" and h[1]["page_changed"] is False


def test_select_added_to_an_element_that_already_has_a_click():
    # Kaggle fine-tune crash (KeyError 'options'): train_laya inserts the gold SELECT next to a click on the
    # same node; the element was created by the click without an option list
    from laya_model import action_space
    acts = [{"kind": "click", "node": 0, "id": "click:0", "label": "Country", "role": "combobox"},
            {"kind": "select", "node": 0, "id": "select:0", "label": "Country → Country", "role": "combobox",
             "value": "Country", "current_value": ""}]
    elements, targets, _ = action_space(acts)
    assert elements[0]["options"][0]["label"] == "Country → Country" and "SELECT" in targets
