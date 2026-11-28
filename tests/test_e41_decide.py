r"""
RESEARCH E41 (public-suite root causes, group P3): Runtime decisions with a stand-in for Laya (no model loaded).
- number guard (dq-date-picker/number-guard, ak-episode-range): a CLICK whose target has numbers must not act on a
  label whose numbers differ ("May 20th" -> "May 28th", "Episode 250" -> "130 Episode 130"); with no element of that
  number on the page the decision reads "not on the page" for every gate (`if found` says no)
- ordinals: "20th" is the word "20" (`click "20"` shares a word with "Choose Tuesday, May 20th, 2025")
- chrome rule (yt-channel-tab = F11, yt-subtitles-language/settings-duplicate): among same-label copies of any role,
  exactly one outside the page's header / nav / footer -> that one, without a defer
- typed_kept: the read-back after typing normalises (spaces, case, masks, number formatting, password = length)
    .venv\Scripts\python -m pytest tests\test_e41_decide.py -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
import plan_lang as pl  # noqa: E402
import runtime  # noqa: E402
from extractor import Element  # noqa: E402
from runtime import Runtime, typed_kept, words  # noqa: E402


def page(*rows):
    """rows: (role, label[, href[, chrome]])"""
    out = []
    for i, row in enumerate(rows):
        role, label, href, chrome = (list(row) + ["", False])[:4]
        e = Element(index=i, role=role, label=label, selector=f"[x='{i}']", href=href)
        e.chrome = chrome                       # the collector's flag (E41 contract): inside header / nav / footer
        out.append(e)
    return out


@pytest.fixture
def rt(monkeypatch):
    """A Runtime whose Laya is a stand-in: it picks the element labelled rt.pick (p 0.9) and records each call."""
    r = Runtime.__new__(Runtime)
    r.laya, r.history = object(), []
    r.a, r.b = 1.0, 0.0
    r.tau, r.act_logit, r.found_logit = runtime.LAYA_TAU, runtime.LAYA_ACT_LOGIT, runtime.LAYA_FOUND_LOGIT
    r.page_url = r.page_title = r.page_text = ""
    r.pick, r.calls = None, []

    def fake(model, items, command, history, **kw):
        r.calls.append(command)
        t = next(i for i, (_, label) in enumerate(items) if label == r.pick)
        p = [0.9 if i == t else 0.1 / max(1, len(items) - 1) for i in range(len(items))]
        return {"op": "CLICK", "target": t, "select_value": "", "p_op": 1.0, "p_target": 0.9, "elem_p": p,
                "elem_logit": [5.0] * len(items), "top_logit": 5.0, "ms": 1.0}
    monkeypatch.setattr(runtime, "laya_decide", fake)
    monkeypatch.delenv("DOMPILOT_EXACT", raising=False)
    monkeypatch.delenv("DOMPILOT_NOOVERLAP", raising=False)
    return r


# ------------------------------------------------------------------------------------------------ number guard

# a month grid shows its days as a series (several Wednesdays, neighbouring days) under a "May 2025" heading
CALENDAR = page(("button", "Previous Month"), ("button", "May 2025"), ("button", "Next Month"),
                ("button", "Choose Wednesday, May 21st, 2025"), ("button", "Choose Tuesday, May 27th, 2025"),
                ("button", "Choose Wednesday, May 28th, 2025"))


def test_a_date_whose_day_differs_is_not_clicked(rt):
    rt.pick = "Choose Wednesday, May 28th, 2025"
    r = rt.decide(None, "click Choose Tuesday, May 20th, 2025", CALENDAR)
    assert rt.calls                                                   # Laya ran (words are shared)
    assert r["status"] == "defer" and r["mismatch"] is True
    assert "number" in r["reason"] and "28th" in r["reason"]
    # no element has the 20th - "May 2025" holds only some of its numbers: not on the page, and the reason does not
    # send the patch to the heading (re-review of E41)
    assert r["top_logit"] <= -1000 and "May 2025" not in r["reason"]


def test_a_missing_day_is_not_found_because_of_the_month_heading(rt):
    rt.pick = "Choose Wednesday, May 28th, 2025"

    class Env:
        url, title = "https://dq.test/date-picker", "Date picker"

        def observe(self):
            return CALENDAR

        def text(self):
            return "May 2025 Su Mo Tu We Th Fr Sa 21 27 28"

    it = pl.Interpreter(rt, Env(), planner=None, goal="t", say=lambda *_: None, skills={})
    assert it._found("Choose Tuesday, May 20th, 2025") is False


def test_a_series_sibling_with_part_of_the_numbers_still_fits(rt):
    # "Season 2 Episode 5": the page lists the season's episodes without the season number
    els = page(("link", "Episode 4", "/e4"), ("link", "Episode 5", "/e5"), ("link", "Episode 6", "/e6"))
    rt.pick = "Episode 6"
    r = rt.decide(None, "click Season 2 Episode 5", els)
    assert r["status"] == "defer" and r["top_logit"] == 5.0 and '"Episode 5"' in r["reason"]


# re-review of E41: numbers that are amounts (prices) or counts are no identity. The program was written on the
# monthly view; the yearly view shows the same plan cards with other prices (e37_local signup-wizard, verified True)
PLANS = page(("button", "Monthly"), ("button", "Yearly (save 20%)"),
             ("button", "Free ₹0 / year 1 project · community support"),
             ("button", "Pro ₹4,790 / year 10 projects · email support · custom domain"),
             ("button", "Team ₹12,470 / year unlimited projects · priority support · SSO"))


@pytest.mark.parametrize("command, pick, rows", [
    ("click Pro ₹499 / month 10 projects · email support · custom domain",
     "Pro ₹4,790 / year 10 projects · email support · custom domain", PLANS),
    ("click Pro $9.99/mo", "Pro $99/yr", page(("button", "Free $0/mo"), ("button", "Pro $99/yr"))),
    ("click Basic Rs. 199 per month", "Basic Rs. 249 per month", page(("button", "Basic Rs. 249 per month"))),
    ("click Cart (2)", "Cart (3)", page(("link", "Cart (3)", "/cart"), ("link", "Orders", "/orders"))),
    ("click Notifications 5", "Notifications 7", page(("button", "Notifications 7"), ("button", "Home"))),
])
def test_changing_prices_and_counts_still_act(rt, command, pick, rows):
    rt.pick = pick
    r = rt.decide(None, command, rows)
    assert r["status"] == "act" and not r["mismatch"], r.get("reason")
    assert r["top_logit"] == 5.0


def test_an_episode_whose_number_differs_is_not_clicked_and_not_found(rt):
    els = page(("link", "130 Episode 130", "/ep-130"), ("link", "131 Episode 131", "/ep-131"), ("button", "range next"))
    rt.pick = "130 Episode 130"
    r = rt.decide(None, "click Episode 250", els)
    assert r["status"] == "defer" and r["mismatch"] is True and r["top_logit"] <= -1000

    class Env:
        url, title = "https://anime.test/watch/naruto/ep-1", "Naruto"

        def observe(self):
            return els

        def text(self):
            return "Episodes 101-200 range next"

    it = pl.Interpreter(rt, Env(), planner=None, goal="t", say=lambda *_: None, skills={})
    assert it._found("Episode 250") is False                           # `if found` follows the same rule


def test_number_mismatch_with_the_right_element_on_the_page_keeps_it_findable(rt):
    els = page(("button", "Choose Wednesday, May 28th, 2025"), ("button", "Choose Tuesday, May 20th, 2025"))
    rt.pick = "Choose Wednesday, May 28th, 2025"
    r = rt.decide(None, "click May 20th, 2025", els)
    assert r["status"] == "defer" and r["mismatch"] is True
    assert r["top_logit"] == 5.0                                      # the 20th is there: Laya only picked wrong
    assert "May 20th" in r["reason"]                                  # the patch is told which label fits


@pytest.mark.parametrize("command, pick", [
    ("click Episode 5", "Episode 5 (2009)"),                         # extra numbers in the label
    ("click Season 2 Episode 5", "Episode 5"),                       # extra numbers in the command
    ("click Size 10", "Size 10.0"),                                  # 10 == 10.0
    ("click page 2", "2"),
    ("click Episode 7", "Next episode"),                             # no number in the label: no guard
])
def test_fitting_numbers_still_act(rt, command, pick):
    els = page(("button", pick), ("button", "Home"), ("button", "Episode list"))
    rt.pick = pick
    r = rt.decide(None, command, els)
    assert r["status"] == "act" and not r["mismatch"], r.get("reason")


def test_numbers_in_a_typed_value_are_not_checked(rt):
    els = page(("input", "Episode number"), ("button", "Go"))
    rt.pick = "Episode number"
    r = rt.decide(None, "type 250 into Episode 1 field", els)
    assert not r.get("mismatch")


@pytest.mark.parametrize("a, b, series", [
    ("130 Episode 130", "131 Episode 131", True),
    ("2", "3", True),                                                 # pagination
    ("Order #1234", "Order #1235", True),
    ("Choose Wednesday, May 21st, 2025", "Choose Tuesday, May 27th, 2025", True),   # a weekday apart
    ("May 2025", "Choose Wednesday, May 28th, 2025", False),          # a heading: fewer numbers
    ("Cart (3)", "Notifications 5", False),
    ("Starter 5 users", "Growth 20 users", False),                    # plan names are no date words
    ("Pro ₹4,790 / year", "Team ₹12,470 / year", False),              # amounts are no numbers of a series
    ("Episode 5", "Episode 5", False),                                # the same number: a copy, not a series
])
def test_numbered_series(a, b, series):
    assert runtime.numbered_series(a, b) is series


def test_amounts_are_not_identifying_numbers():
    assert runtime.id_numbers("Pro ₹4,790 / year 10 projects") == {10}
    assert runtime.id_numbers("$9.99/mo, Rs. 199 per month, 12 EUR, 30 / user, 2 seats") == {2}
    assert runtime.id_numbers("Choose Tuesday, May 20th, 2025") == {20, 2025}


def test_ordinal_suffixes_are_words_of_their_number():
    assert words("May 20th, 2nd 1st 3rd") == {"may", "20", "2", "1", "3"}
    assert Runtime._shares_no_word("20", page(("button", "Choose Tuesday, May 20th, 2025"))) is False


# ------------------------------------------------------------------------------------------------ chrome rule

def test_exact_label_in_nav_and_page_takes_the_page_copy():
    els = page(("link", "Shorts", "https://yt.test/shorts/", True), ("button", "Shorts"), ("button", "Videos"))
    assert Runtime.exact_match("click Shorts", els) == ("CLICK", els[1])
    assert Runtime.exact_match("open Shorts", els) == ("CLICK", els[1])


def test_exact_same_role_copies_masthead_and_player_take_the_player():
    els = page(("button", "Settings", "", True), ("button", "Subtitles/closed captions"), ("button", "Settings"))
    assert Runtime.exact_match("click Settings", els) == ("CLICK", els[2])


@pytest.mark.parametrize("rows", [
    [("button", "Settings"), ("button", "Settings")],                                    # no chrome info: ambiguous
    [("button", "Settings", "", True), ("button", "Settings", "", True)],                # both chrome
    [("button", "Settings", "", True), ("button", "Settings"), ("button", "Settings")],  # two page copies
])
def test_exact_still_ambiguous_without_exactly_one_page_copy(rows):
    assert Runtime.exact_match("click Settings", page(*rows)) is None


def test_laya_picking_the_nav_copy_is_moved_to_the_page_copy(rt):
    els = page(("link", "Shorts", "https://yt.test/shorts/", True), ("button", "Home"), ("button", "Shorts"))
    rt.pick = "Shorts"                                                 # the first "Shorts": the sidebar link
    r = rt.decide(None, "click the Shorts tab", els)
    assert r["status"] == "act" and r["element"] is els[2], r.get("reason")


@pytest.mark.parametrize("pick_index", [0, 2])
def test_same_role_settings_copies_do_not_defer_when_one_is_chrome(rt, monkeypatch, pick_index):
    els = page(("button", "Settings", "", True), ("button", "Subtitles"), ("button", "Settings"))
    calls = {"n": 0}

    def fake(model, items, command, history, **kw):
        calls["n"] += 1
        p = [0.05] * len(items)
        p[pick_index] = 0.9
        return {"op": "CLICK", "target": pick_index, "select_value": "", "p_op": 1.0, "p_target": 0.9, "elem_p": p,
                "elem_logit": [5.0] * len(items), "top_logit": 5.0, "ms": 1.0}
    monkeypatch.setattr(runtime, "laya_decide", fake)
    r = rt.decide(None, "click player Settings", els)
    assert calls["n"] == 1
    assert r["status"] == "act" and r["element"] is els[2], r.get("reason")


def test_two_page_copies_still_defer(rt):
    els = page(("button", "Settings", "", True), ("button", "Settings"), ("button", "Settings"))
    rt.pick = "Settings"
    r = rt.decide(None, "click the Settings", els)
    assert r["status"] == "defer" and "elements are named" in r["reason"]


# ------------------------------------------------------------------------------------------------ read-back

@pytest.mark.parametrize("typed, got, kind", [
    ("Prakash", "Prakash", "text"),
    ("  Prakash   Sharma ", "Prakash Sharma", "text"),                # whitespace
    ("flat200", "FLAT200", "text"),                                   # the page upper-cases
    ("9876543210", "(987) 654-3210", "tel"),                          # phone mask
    ("1000", "1,000.00", "text"),                                     # number formatting
    ("1000", "₹ 1,000", "text"),
    ("5", "05", "number"),
    ("2025-05-20", "20/05/2025", "text"),                             # date re-ordered by a mask
    ("Ind", "India", "text"),                                         # inline completion
    ("9876543210", "+91 9876543210", "tel"),                          # a prefix added
    ("4111111111111234", "•••• •••• •••• 1234", "text"),              # masked card number
    ("secret1", "1terces", "password"),                               # password: only the length
    ("hello world", "hello world\n", "editable"),
    ("", "", "text"),
])
def test_correct_typing_is_kept(typed, got, kind):
    assert typed_kept(typed, got, kind) is True


@pytest.mark.parametrize("typed, got, kind", [
    ("Prakash", "", "text"),                                          # cleared by the page
    ("Prakash", "Prak", "text"),                                      # cut by maxlength
    ("hunter22", "hunt", "password"),
    ("1000", "100", "text"),
    ("Neha", "Karan", "text"),
])
def test_text_the_page_did_not_keep(typed, got, kind):
    assert typed_kept(typed, got, kind) is False


def test_fields_keep_asking_which_copy(rt):
    # the chrome rule is for clicks: a header search box and a page filter both named "Search" stay a question
    els = page(("input", "Search", "", True), ("input", "Search"), ("button", "Go"))
    assert Runtime.exact_match("type cats into Search", els) is None
    rt.pick = "Search"
    r = rt.decide(None, "type cats into the Search field", els)
    assert r["element"] is els[0]
