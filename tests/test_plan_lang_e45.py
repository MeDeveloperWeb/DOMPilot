r"""
RESEARCH E45: integration review of the E41 groups + E42 (research_notes/autopilot/integration_review_e41.json),
group I1 = dompilot/plan_lang.py, findings 2, 4, 5, 8, 10, 11, 12. Fakes for the interpreter; the page / action side of
findings 2, 11 and 12 is tested in real Chromium in tests/test_e45_checks_chromium.py. The tests named test_rr* come
from the re-review of those fixes (near measured from the anchor element, the refusal rule's success words / shown
errors / query redirects / renumbered messages, same-href anchor names, a picked box's description).
    .venv\Scripts\python -m pytest tests\test_plan_lang_e45.py -q
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
sys.path.insert(0, str(ROOT / "tests"))
import plan_lang as pl                                                     # noqa: E402
import runtime                                                             # noqa: E402
from test_plan_lang import ActEnv, FakePlanner, FakeRT, make              # noqa: E402
from test_plan_lang_e39 import ExactRT                                     # noqa: E402
from test_plan_lang_e41 import StateEnv                                    # noqa: E402

NAMES = ("Alice", "Bob", "Carol")


def box(state="unchecked"):
    return ("checkbox", "Select row", "", "", {"state": state})


def leading(*st):
    """A user table whose checkbox column comes FIRST: box, name, box, name, ... then "Delete selected"."""
    rows = []
    for n, s in zip(NAMES, st or ("unchecked",) * 3):
        rows += [box(s), ("link", n, f"/u/{n.lower()}")]
    return {"users": rows + [("button", "Delete selected", "")]}


def trailing(*st):
    """Name, then its box (the verdict's layout of finding 10)."""
    rows = []
    for n, s in zip(NAMES, st or ("unchecked",) * 3):
        rows += [("link", n, f"/u/{n.lower()}"), box(s)]
    return {"users": rows + [("button", "Delete selected", "")]}


def with_email():
    """Name, e-mail link, box per row: the anchors like "Bob" and the boxes do not alternate one to one."""
    rows = []
    for n in NAMES:
        rows += [("link", n, f"/u/{n.lower()}"), ("link", f"{n.lower()}@x.test", f"mailto:{n.lower()}@x.test"), box()]
    return {"users": rows}


def ticks(env):
    return [r[-1]["state"] for r in env.pages[env.url] if r[0] == "checkbox"]


# ----------------------------------------------------------------------------- finding 2: near in a leading box column

def test_check_near_ticks_the_box_of_the_anchors_row_when_the_box_column_comes_first():
    # Bob's box is before "Bob", Carol's after it, both one step away: the old tie-break took Carol's
    for k, name in enumerate(NAMES):
        env = StateEnv(leading(), "users")
        res = make(env).run(f'check "Select row" near "{name}"\ndone "selected"')
        assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
        assert ticks(env) == ["checked" if i == k else "unchecked" for i in range(3)], name


def test_uncheck_near_in_a_leading_box_column_unticks_that_row_only():
    env = StateEnv(leading("checked", "checked", "checked"), "users")
    res = make(env).run('uncheck "Select row" near "Bob"\ndone "unselected"')
    assert res["status"] == "done" and ticks(env) == ["checked", "unchecked", "checked"]


class NearEnv(StateEnv):
    """StateEnv with the browser's nearest(): `rows` maps an anchor text to the index of the box in its row."""

    def __init__(self, *a, rows=None, **kw):
        super().__init__(*a, **kw)
        self.rows, self.asked = rows or {}, []

    def nearest(self, anchor, candidates):
        self.asked.append((anchor, [e.index for e in candidates]))
        return next((c for c in candidates if c.index == self.rows.get(anchor)), None)


def test_check_near_asks_the_page_which_box_shares_the_anchors_row():
    # name, e-mail, box: "Bob"'s closest box in page order is Alice's; the DOM puts Bob's own box with him. Re-review:
    # asked from the anchor ELEMENT - "Bob" is also inside "bob@x.test", so a text search is no answer on this page
    env = ElemNearEnv(with_email(), "users", rows={"Alice": 2, "Bob": 5, "Carol": 8})
    res = make(env).run('check "Select row" near "Bob"\ndone "selected"')
    assert res["status"] == "done" and ticks(env) == ["unchecked", "checked", "unchecked"]
    assert env.asked[0] == ("Bob", [2, 5])                         # only the two copies around the anchor


def test_check_near_that_the_page_cannot_place_goes_to_the_planner():
    # same table, an env with no DOM proximity (the extension): page order would tick Alice's box - safety: ask
    env = StateEnv(with_email(), "users")
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('check "Select row" near "Bob"\ndone "selected"')
    assert res["message"] == "gave up" and env.actions == [] and ticks(env) == ["unchecked"] * 3
    assert "pick the one you mean" in planner.calls[0][1]["error"]


def test_a_tie_in_the_page_is_no_answer_for_a_check_line():
    # nearest() keeps the first of equally close candidates (the anchor's text in both rows): asked both ways, it
    # answers differently - not taken as the row
    class TieEnv(StateEnv):
        def nearest(self, anchor, candidates):
            return candidates[0]
    env = TieEnv(with_email(), "users")
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('check "Select row" near "Bob"\ndone "selected"')
    assert res["message"] == "gave up" and env.actions == []


def test_click_near_follows_the_list_when_the_page_puts_the_anchor_text_in_another_card():
    # "iPhone 15" is also in the card before it ("iPhone 15 Pro"): nearest() says that card's button, both ways
    shop = {"list": [("link", "iPhone 15 Pro", ""), ("button", "Add to cart", ""), ("link", "iPhone 15", ""),
                     ("button", "Add to cart", ""), ("link", "iPhone 14", ""), ("button", "Add to cart", "")]}

    class Env(StateEnv):
        def nearest(self, anchor, candidates):
            return next(c for c in candidates if c.index == 1)

        def act(self, result, press_enter=False):
            self.clicked = result["element"].index
            super().act(result, press_enter)
    def exact(env, planner=None):                                 # (the anchor by its exact label, as the runtime)
        return pl.Interpreter(ExactRT(), env, planner or FakePlanner(), "test goal", say=lambda *_: None, skills={})
    env = Env(shop, "list")
    res = exact(env).run('click "Add to cart" near "iPhone 15"\ndone "added"')
    assert res["status"] == "done" and env.clicked == 3
    rows = {"users": [("link", "Bob Smith", ""), box(), ("link", "Bob", ""), box(), ("link", "Carol", ""), box()]}
    # the same text search for a box (E45 re-review): no answer, "Bob" is inside "Bob Smith" - the list's name / box
    # alternation decides alone: Bob's own box
    env2 = Env(rows, "users")
    res2 = exact(env2).run('check "Select row" near "Bob"\ndone "x"')
    assert res2["status"] == "done" and env2.clicked == 3


def test_click_near_on_product_cards_still_takes_the_button_after_the_title():
    shop = {"list": [("link", "Backpack", ""), ("button", "Add to cart", ""), ("link", "Bike Light", ""),
                     ("button", "Add to cart", ""), ("link", "Jacket", ""), ("button", "Add to cart", "")]}

    class Env(StateEnv):
        def act(self, result, press_enter=False):
            self.clicked = result["element"].index
            super().act(result, press_enter)
    env = Env(shop, "list")
    res = make(env).run('click "Add to cart" near "Bike Light"\ndone "added"')
    assert res["status"] == "done" and env.clicked == 3


def test_a_picked_box_in_a_leading_column_is_stored_with_its_own_rows_name():
    # the label just before Bob's box is "Alice": the stored line ticked Alice's box on every replay
    env = StateEnv(leading(), "users")
    it = make(env, FakePlanner(patch=['pick 2 "the box in Bob\'s row"']))
    res = it.run('check "Bob"\ndone "ok"')
    assert res["status"] == "done" and ticks(env) == ["unchecked", "checked", "unchecked"]
    prog = it.effective_program()
    assert prog.splitlines()[0] == 'check "Select row" near "Bob"'
    env2 = StateEnv(leading(), "users")
    res2 = make(env2).run(prog)                                    # (no planner replies: a call would raise)
    assert res2["status"] == "done" and ticks(env2) == ["unchecked", "checked", "unchecked"]


def test_a_picked_copy_whose_row_cannot_be_told_is_stored_without_a_wrong_anchor():
    env = StateEnv(with_email(), "users")
    it = make(env, FakePlanner(patch=['pick 5 "the box in Bob\'s row"']))
    assert it.run('check "Bob"\ndone "ok"')["status"] == "done"
    assert it.effective_program().splitlines()[0] == 'check "Select row"'   # a replay asks again, never Alice's box


# ----------------------------------------------------------------------------- finding 10: no generic memory decision

def interp(env, planner, goal, m):
    return pl.Interpreter(FakeRT(), env, planner, goal, say=lambda *_: None, memory=m)


def test_a_picked_box_among_identical_copies_teaches_no_generic_decision(tmp_path):
    import memory as mem
    m = mem.SiteMemory("admin.test", folder=tmp_path)
    env = StateEnv(trailing(), "users")
    it = interp(env, FakePlanner(patch=['pick 3 "Bob\'s box"']), "select Bob", m)
    res = it.run('check "Select row"\ndone "Bob selected"')
    assert res["status"] == "done" and ticks(env) == ["unchecked", "checked", "unchecked"]
    assert it.effective_program().splitlines()[0] == 'check "Select row" near "Bob"'
    it.learn(ok=True, verified=True)
    assert m.decision("users", "check Select row") is None
    # run 2, another goal on the same page, a plain line on the duplicated label: no memory pick, the planner decides
    m2 = mem.SiteMemory("admin.test", folder=tmp_path)
    env2 = StateEnv(trailing(), "users")
    planner = FakePlanner(patch=['done "gave up"'])
    res2 = interp(env2, planner, "select Carol and remove her", m2).run(
        'check "Select row"\nclick "Delete selected"\ndone "Carol removed"')
    assert res2["stats"]["memory_hits"] == 0 and env2.actions == [] and res2["message"] == "gave up"
    assert "unsure" in planner.calls[0][1]["error"]


def test_a_remembered_decision_is_not_used_among_identical_copies(tmp_path):
    # a decision stored before this fix (label + nth) still exists in older memories: never replayed among copies
    import memory as mem
    m = mem.SiteMemory("admin.test", folder=tmp_path)
    m.learn_decision("users", "check Select row", "checkbox", "Select row", 1, True)
    m.learn_decision("users", "check Select row", "checkbox", "Select row", 1, True)
    assert m.decision("users", "check Select row") is not None
    env = StateEnv(trailing(), "users")
    planner = FakePlanner(patch=['done "gave up"'])
    res = interp(env, planner, "select someone", m).run('check "Select row"\ndone "x"')
    assert res["stats"]["memory_hits"] == 0 and env.actions == [] and res["message"] == "gave up"


def test_a_remembered_decision_on_a_unique_label_still_skips_the_model(tmp_path):
    import memory as mem
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    page = {"form": [("checkbox", "Remember me", "", "", {"state": "unchecked"}), ("button", "Log in", "")]}
    it = interp(StateEnv(page, "form"), FakePlanner(), "log in remembered", m)
    it.run('check "Remember me"\ndone "x"')
    it.learn(ok=True, verified=True)
    env2 = StateEnv(page, "form")
    res = interp(env2, FakePlanner(), "log in remembered", m).run('check "Remember me"\ndone "x"')
    assert res["stats"]["memory_hits"] == 1 and ticks(env2) == ["checked"]


# ----------------------------------------------------------------------------- finding 11: tri-state boxes

def select_all(head="mixed"):
    return {"list": [("checkbox", "Select all", "", "", {"state": head}), box("checked"), box(), box()]}


def test_uncheck_on_a_mixed_select_all_ends_unchecked():
    # StateEnv turns mixed into checked on a click, as Chrome does for an indeterminate box: one click selected all
    env = StateEnv(select_all(), "list")
    res = make(env).run('uncheck "Select all"\ndone "cleared"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert ticks(env)[0] == "unchecked" and [a[1] for a in env.actions] == ["Select all", "Select all"]


def test_check_on_a_mixed_select_all_ends_checked_with_one_click():
    env = StateEnv(select_all(), "list")
    res = make(env).run('check "Select all"\ndone "all"')
    assert res["status"] == "done" and ticks(env)[0] == "checked" and len(env.actions) == 1


def test_a_mixed_box_that_stays_mixed_goes_to_the_planner():
    env = StateEnv(select_all(), "list", stuck={"Select all"})
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('uncheck "Select all"\ndone "cleared"')
    assert res["message"] == "gave up" and "mixed" in planner.calls[0][1]["error"]


def test_a_mixed_toggle_button_counts_as_checkable():
    env = StateEnv({"p": [("button", "Bold", "", "", {"state": "mixed"})]}, "p")
    res = make(env).run('check "Bold"\ndone "x"')
    assert res["status"] == "done" and env.actions == [("CLICK", "Bold", "", False)]


# ----------------------------------------------------------------------------- finding 12: the click left the page

def test_a_check_whose_click_opened_another_page_goes_to_the_planner():
    pages = {"form": [("checkbox", "I agree to the Terms of Service", "", "", {"state": "unchecked"}),
                      ("button", "Create account", "")],
             "terms": [("link", "Home", "")]}
    env = StateEnv(pages, "form", on_click={("form", "I agree to the Terms of Service"): "terms"})
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('check "I agree to the Terms of Service"\ndone "terms accepted"')
    assert res["message"] == "gave up" and "opened another page" in planner.calls[0][1]["error"]


def test_a_filter_box_that_reloads_the_page_with_the_box_ticked_is_done():
    # a shop filter: ticking it loads ?brand=nike, where the same box shows checked - no false failure
    pages = {"shop": [("checkbox", "Nike", "", "", {"state": "unchecked"}), ("link", "Shoe", "")],
             "shop?brand=nike": [("checkbox", "Nike", "", "", {"state": "checked"}), ("link", "Shoe", "")]}
    # (stuck: the fake does not flip the box itself - the new page shows it ticked)
    env = StateEnv(pages, "shop", on_click={("shop", "Nike"): "shop?brand=nike"}, stuck={"Nike"})
    res = make(env).run('check "Nike"\ndone "filtered"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0


def test_a_box_that_closes_with_its_menu_on_the_same_page_is_done_as_before():
    pages = {"grid": [("button", "Columns", ""), ("checkbox", "Email", "", "", {"state": "unchecked"})],
             "grid#closed": [("button", "Columns", "")]}
    env = StateEnv(pages, "grid", on_click={("grid", "Email"): "grid#closed"})
    res = make(env).run('check "Email"\ndone "shown"')
    assert res["status"] == "done"


# ----------------------------------------------------------------------------- findings 4, 8: the rejected-press rule

class TextEnv(ActEnv):
    """ActEnv whose visible text is text(n_reads, actions)."""

    def __init__(self, *a, show=None, **kw):
        super().__init__(*a, **kw)
        self.show, self.reads = show, 0

    def text(self):
        self.reads += 1
        return self.show(self.reads, self.actions)


REVIEW = {"product": [("input", "Your review", ""), ("button", "Submit review", "")]}
TWICE = ('type "Great product" into "Your review"\nclick "Submit review"\n'
         'type "Great product" into "Your review"\nclick "Submit review"\ndone "reviewed"')


def presses(env, label):
    return [a[1] for a in env.actions].count(label)


def test_a_ticking_clock_next_to_minimum_does_not_rearm_a_working_submit():
    # finding 4: the clock changes on every read, so the "minimum order" window looked like a new refusal
    def show(n, acts):
        return f"Product\nFlash sale ends in 00:04:{59 - n % 60:02d} | Free delivery, minimum order Rs 499\nReviews"
    env = TextEnv(REVIEW, "product", show=show)
    res = make(env).run(TWICE)
    assert res["status"] == "stopped" and "second time" in res["message"] and presses(env, "Submit review") == 1
    static = TextEnv(REVIEW, "product", show=lambda n, a: "Flash sale ends in 00:04:59 | minimum order Rs 499")
    assert make(static).run(TWICE)["status"] == "stopped"


def test_a_ticking_deal_counter_does_not_rearm_book_now():
    # finding 8 (a)
    page = {"hotel": [("button", "Book now", "")]}
    env = TextEnv(page, "hotel", show=lambda n, a: f"Hotel\nDeal ends in 00:{60 - n:02d} - minimum stay 2 nights")
    res = make(env).run('click "Book now"\nclick "Book now"\ndone "booked"')
    assert res["status"] == "stopped" and presses(env, "Book now") == 1


def booked(n, acts):
    return ("Hotel\nBooking confirmed! A photo ID is required at check-in." if acts else "Hotel\nChoose your room")


def test_a_success_message_with_required_does_not_rearm_confirm_booking():
    # finding 8 (b): the booking worked; "required" in its message is no refusal
    env = TextEnv({"hotel": [("button", "Confirm booking", "")]}, "hotel", show=booked)
    res = make(env).run('click "Confirm booking"\nclick "Confirm booking"\ndone "booked"')
    assert res["status"] == "stopped" and presses(env, "Confirm booking") == 1


def test_a_planner_sent_back_by_the_done_check_cannot_book_twice():
    # finding 8 (b2): the done check shows the "required" sentence; the planner's patch presses again -> still stopped
    env = TextEnv({"hotel": [("button", "Confirm booking", "")]}, "hotel", show=booked)
    planner = FakePlanner(patch=['click "Confirm booking"\ndone "booked"'])
    res = make(env, planner).run('click "Confirm booking"\ndone "booked"')
    assert len(planner.calls) == 1 and res["status"] == "stopped" and presses(env, "Confirm booking") == 1


def test_a_refused_coupon_is_retried_even_when_its_message_is_gone_by_the_retry():
    # F14 on the real shop page: the stepper re-renders the cart and the coupon message is gone at the second Apply;
    # the refusal is read right after the press, so the retry is still allowed
    page = [("input", "Coupon code", ""), ("button", "Apply", ""), ("button", "Increase quantity", "")]

    def show(n, acts):
        last, applied = (acts[-1][1] if acts else ""), [a[1] for a in acts].count("Apply")
        if last != "Apply":
            return "Cart"
        return "Cart\n" + ("Add items worth Rs 601 more to use FLAT200 (minimum order Rs 1,500)" if applied == 1
                           else "Coupon FLAT200 applied")
    env = TextEnv({"cart": page}, "cart", show=show)
    res = make(env).run('type "FLAT200" into "Coupon code"\nclick "Apply"\nclick "Increase quantity"\n'
                        'type "FLAT200" into "Coupon code"\nclick "Apply"\ndone "applied"')
    assert res["status"] == "done" and presses(env, "Apply") == 2


def test_a_press_that_navigated_is_no_refusal():
    pages = {"form": [("button", "Submit", "")], "done": [("button", "Submit", "")]}
    env = TextEnv(pages, "form", on_click={("form", "Submit"): "done"},
                  show=lambda n, a: "Invalid request" if a else "Form")
    it = make(env)
    it.run('click "Submit"\ndone "x"')
    assert it._rejected[("form", "submit")] is False


# ----------------------------------------------------------------------------- finding 5: a refused click is no press

class RefusingEnv(ActEnv):
    """The first press of `label` raises `error` (the browser never clicked: a disabled button)."""

    def __init__(self, *a, label="", error=None, **kw):
        super().__init__(*a, **kw)
        self.label, self.error = label, error

    def act(self, result, press_enter=False):
        if result["element"].label == self.label and self.error is not None:
            e, self.error = self.error, None
            raise e
        super().act(result, press_enter)


CAL = {"book": [("gridcell", "13", ""), ("gridcell", "14", ""), ("button", "Confirm booking", "")]}


def test_a_press_the_browser_refused_is_not_counted_as_the_first_press():
    env = RefusingEnv(CAL, "book", label="Confirm booking",
                      error=runtime.NotEnabled('the button "Confirm booking" is not enabled (disabled)'))
    planner = FakePlanner(patch=['click "14"\nclick "Confirm booking"\ndone "booked"'])
    res = make(env, planner).run('click "Confirm booking"\ndone "booked"')
    assert res["status"] == "done" and res["message"] == "booked"
    assert env.actions == [("CLICK", "14", "", False), ("CLICK", "Confirm booking", "", False)]
    assert "NotEnabled" in planner.calls[0][1]["error"]


def test_a_press_that_failed_for_an_unknown_reason_still_counts():
    # the click may have happened (an error after it): safety - the same press again is still stopped
    env = RefusingEnv(CAL, "book", label="Confirm booking", error=RuntimeError("the action failed in the page"))
    planner = FakePlanner(patch=['click "14"\nclick "Confirm booking"\ndone "booked"'])
    res = make(env, planner).run('click "Confirm booking"\ndone "booked"')
    assert res["status"] == "stopped" and "second time" in res["message"]
    assert env.actions == [("CLICK", "14", "", False)]


def test_a_create_button_that_was_never_pressed_can_be_pressed():
    env = RefusingEnv({"lib": [("button", "New playlist", "")]}, "lib", label="New playlist",
                      error=runtime.NotVisible('the button "New playlist" is not visible'))
    planner = FakePlanner(patch=['click "New playlist"\ndone "created"'])
    res = make(env, planner).run('click "New playlist"\ndone "created"')
    assert res["status"] == "done" and env.actions == [("CLICK", "New playlist", "", False)]


# ============================================================================= E45 re-review of the fixes above
# (rr1: near measured from the anchor element; rr2-rr4: the rejected-press rule; rr5: stored anchors among same-href
# names; rr6: a picked box's description)

class ElemNearEnv(StateEnv):
    """StateEnv with the browser's nearest_element(): `rows` maps an anchor ELEMENT's label to the index of the copy in
    its row / card (PlaywrightEnv: the deepest DOM ancestor shared with the anchor element; a tie -> None)."""

    def __init__(self, *a, rows=None, **kw):
        super().__init__(*a, **kw)
        self.rows, self.asked = rows or {}, []

    def nearest_element(self, anchor, candidates):
        self.asked.append((anchor.label, [e.index for e in candidates]))
        return next((c for c in candidates if c.index == self.rows.get(anchor.label)), None)


def exact(env, planner=None, **kw):
    """The anchor found by its exact label, as the runtime does (E34)."""
    return pl.Interpreter(ExactRT(), env, planner or FakePlanner(), "test goal", say=lambda *_: None, skills={}, **kw)


class Clicks(StateEnv):
    def act(self, result, press_enter=False):
        self.clicked = result["element"].index
        super().act(result, press_enter)


class TextNearClicks(Clicks):
    """A text-search nearest() that answers the WRONG card / row both ways - what the browser's text search does when
    the anchor's text is inside another card's title ("iPhone 15" in "iPhone 15 Pro") or row ("Sam" in "Samantha")."""
    wrong = 1

    def nearest(self, anchor, candidates):
        return next((c for c in candidates if c.index == self.wrong), None)


PHONES = {"list": [("link", "iPhone 15 Pro", "/p/15pro"), ("button", "Add to cart", ""), ("link", "iPhone 15", "/p/15"),
                   ("button", "Add to cart", ""), ("link", "iPhone 14", "/p/14"), ("button", "Notify me", "")]}


def test_rr1_a_text_search_that_finds_the_anchor_inside_another_title_is_not_the_card():
    # card 3 has no copy (out of stock): the list pairing cannot decide, the text search says card 1 both ways; a
    # click keeps the page-order rule (the button after the title), as before E45
    env = TextNearClicks(PHONES, "list")
    res = exact(env).run('click "Add to cart" near "iPhone 15"\ndone "added"')
    assert res["status"] == "done" and env.clicked == 3


SAMS = ("Samantha", "Sam", "Tom")


def sam_rows():
    rows = []
    for n in SAMS:
        rows += [("link", n, f"/u/{n.lower()}"), ("link", f"{n.lower()}@x.test", f"mailto:{n.lower()}@x.test"), box()]
    return {"users": rows + [("button", "Delete selected", "")]}


def test_rr1_a_check_line_whose_anchor_text_is_in_another_row_goes_to_the_planner():
    # "Sam" is in "Samantha" (and her e-mail): the text search's row is no answer; no pairing (an e-mail column) ->
    # the planner picks, no box is ticked
    env = TextNearClicks(sam_rows(), "users")
    env.wrong = 2                                                  # (Samantha's box)
    planner = FakePlanner(patch=['done "gave up"'])
    res = exact(env, planner).run('check "Select row" near "Sam"\ndone "selected"')
    assert res["message"] == "gave up" and env.actions == [] and ticks(env) == ["unchecked"] * 3


def test_rr1_the_anchor_element_itself_places_the_copy():
    # PlaywrightEnv measures from the anchor ELEMENT: "Sam"'s own row, whatever other rows' texts contain
    env = ElemNearEnv(sam_rows(), "users", rows={"Samantha": 2, "Sam": 5, "Tom": 8})
    res = exact(env).run('check "Select row" near "Sam"\ndone "selected"')
    assert res["status"] == "done" and ticks(env) == ["unchecked", "checked", "unchecked"]
    assert env.asked[0] == ("Sam", [2, 5])
    env2 = ElemNearEnv(PHONES, "list", rows={"iPhone 15": 3})
    res2 = exact(env2).run('click "Add to cart" near "iPhone 15"\ndone "added"')
    assert res2["status"] == "done" and ("CLICK", "Add to cart", "", False) in env2.actions
    assert env2.asked[0] == ("iPhone 15", [1, 3])


def test_rr1_an_anchor_element_the_page_cannot_place_is_no_answer():
    # nearest_element() says None (a flat list: both copies share the same ancestor) -> no pairing (e-mail column),
    # a check line goes to the planner
    env = ElemNearEnv(with_email(), "users", rows={})
    planner = FakePlanner(patch=['done "gave up"'])
    res = exact(env, planner).run('check "Select row" near "Bob"\ndone "selected"')
    assert res["message"] == "gave up" and env.actions == []


class CellEnv(StateEnv):
    """Rows whose names are page text (cells), not elements: only the boxes are elements. nearest() is the text search
    and answers box `hit`."""
    hit, shown = 0, ""

    def nearest(self, anchor, candidates):
        return next((c for c in candidates if c.index == self.hit), None)

    def text(self):
        return self.shown


def test_rr1_a_check_line_near_plain_text_inside_another_name_goes_to_the_planner():
    env = CellEnv({"users": [box(), box(), box(), ("button", "Delete selected", "")]}, "users")
    env.shown = "Users\nSamantha samantha@x.test\nSam sam@x.test\nTom tom@x.test\nDelete selected"
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('check "Select row" near "Sam"\ndone "selected"')
    assert res["message"] == "gave up" and env.actions == [] and "pick the one you mean" in planner.calls[0][1]["error"]
    env2 = CellEnv({"users": [box(), box(), box(), ("button", "Delete selected", "")]}, "users")
    env2.shown, env2.hit = "Users\nAlice\nBob\nCarol\nDelete selected", 1      # (a text only Bob's row has)
    res2 = make(env2).run('check "Select row" near "Bob"\ndone "selected"')
    assert res2["status"] == "done" and ticks(env2) == ["unchecked", "checked", "unchecked"]


def test_rr1_a_text_search_is_still_used_when_the_anchor_text_is_only_in_its_own_row():
    # an env with only the text search (no nearest_element): names whose text no other element shares
    rows = []
    for n in NAMES:
        rows += [("link", n, f"/u/{n.lower()}"), ("link", f"mail {n[0]}", f"mailto:{n[0]}@x.test"), box()]
    env = NearEnv({"users": rows}, "users", rows={"Bob": 5})
    res = exact(env).run('check "Select row" near "Bob"\ndone "selected"')
    assert res["status"] == "done" and ticks(env) == ["unchecked", "checked", "unchecked"]


# ----------------------------------------------------------------------------- rr2: success words, shown errors

def test_rr2_a_booking_complete_message_with_required_does_not_rearm_book_now():
    def show(n, acts):
        return ("Hotel\nYour booking is complete. A photo ID is required at check-in." if acts
                else "Hotel\nChoose your room")
    env = TextEnv({"hotel": [("button", "Book now", "")]}, "hotel", show=show)
    planner = FakePlanner(patch=['click "Book now"\ndone "booked"'])
    res = make(env, planner).run('click "Book now"\ndone "booked"')
    assert res["status"] == "stopped" and presses(env, "Book now") == 1


def test_rr2_a_review_submitted_message_with_cannot_does_not_rearm_submit():
    def show(n, acts):
        return "Product\nReview submitted. Reviews cannot be edited after posting." if acts else "Product"
    env = TextEnv({"product": [("button", "Submit review", "")]}, "product", show=show)
    planner = FakePlanner(patch=['click "Submit review"\ndone "reviewed"'])
    res = make(env, planner).run('click "Submit review"\ndone "reviewed"')
    assert res["status"] == "stopped" and presses(env, "Submit review") == 1


def test_rr2_a_refusal_shown_by_the_done_check_does_not_rearm_the_same_press():
    # no success word at all: the done check shows the sentence as the press's result; the planner's patch presses
    # again with nothing changed -> the E23 guard (it may book twice)
    def show(n, acts):
        return "Hotel\nReservation made for 2 nights. A photo ID is required at check-in." if acts else "Hotel"
    env = TextEnv({"hotel": [("button", "Book now", "")]}, "hotel", show=show)
    planner = FakePlanner(patch=['click "Book now"\ndone "booked"'])
    res = make(env, planner).run('click "Book now"\ndone "booked"')
    assert len(planner.calls) == 1 and "required" in planner.calls[0][1]["error"]
    assert res["status"] == "stopped" and presses(env, "Book now") == 1


COUPON_PAGE = [("input", "Coupon code", ""), ("button", "Apply", ""), ("button", "Increase quantity", "")]


def coupon_after(*msgs):
    """text(): the message the k-th Apply showed (kept until the next Apply - a stepper does not clear it)."""
    def show(n, acts):
        applied = [a[1] for a in acts].count("Apply")
        return "Cart" if not applied else "Cart\n" + msgs[min(applied, len(msgs)) - 1]
    return show


MIN601 = "Add items worth Rs 601 more to use FLAT200 (minimum order Rs 1,500)"
MIN101 = "Add items worth Rs 101 more to use FLAT200 (minimum order Rs 1,500)"


def test_rr2_a_refusal_shown_by_the_done_check_is_retried_after_the_quantity_changes():
    # F14 through the done check: the planner raises the quantity (a stepper), then applies again -> allowed
    env = TextEnv({"cart": COUPON_PAGE}, "cart", show=coupon_after(MIN601, "Coupon FLAT200 applied"))
    planner = FakePlanner(patch=['click "Increase quantity"\ntype "FLAT200" into "Coupon code"\nclick "Apply"\n'
                                 'done "applied"'])
    res = make(env, planner).run('type "FLAT200" into "Coupon code"\nclick "Apply"\ndone "applied"')
    assert "Rs 601 more" in planner.calls[0][1]["error"]
    assert res["status"] == "done" and presses(env, "Apply") == 2
    # ... but not with nothing changed
    env2 = TextEnv({"cart": COUPON_PAGE}, "cart", show=coupon_after(MIN601, "Coupon FLAT200 applied"))
    planner2 = FakePlanner(patch=['type "FLAT200" into "Coupon code"\nclick "Apply"\ndone "applied"'])
    res2 = make(env2, planner2).run('type "FLAT200" into "Coupon code"\nclick "Apply"\ndone "applied"')
    assert res2["status"] == "stopped" and presses(env2, "Apply") == 1


# ----------------------------------------------------------------------------- rr3: a redirect with a query

def test_rr3_a_refusal_that_redirects_to_the_same_page_with_a_query_rearms_apply():
    pages = {u: COUPON_PAGE for u in ("cart", "cart?error=min", "cart?ok=1")}
    texts = {"cart": "Cart", "cart?error=min": "Cart\n" + MIN601, "cart?ok=1": "Cart\nCoupon FLAT200 applied"}
    redirects = {("cart", "Apply"): "cart?error=min", ("cart?error=min", "Apply"): "cart?ok=1"}
    env = TextEnv(pages, "cart", on_click=redirects, show=lambda n, acts: texts[env.url])
    res = make(env).run('type "FLAT200" into "Coupon code"\nclick "Apply"\nclick "Increase quantity"\n'
                        'type "FLAT200" into "Coupon code"\nclick "Apply"\ndone "applied"')
    assert res["status"] == "done" and presses(env, "Apply") == 2


# ----------------------------------------------------------------------------- rr4: the same message, a new number

def test_rr4_a_second_refusal_that_only_changes_its_number_rearms_apply():
    env = TextEnv({"cart": COUPON_PAGE}, "cart", show=coupon_after(MIN601, MIN101, "Coupon FLAT200 applied"))
    res = make(env).run('type "FLAT200" into "Coupon code"\nclick "Apply"\nclick "Increase quantity"\n'
                        'type "FLAT200" into "Coupon code"\nclick "Apply"\nclick "Increase quantity"\n'
                        'type "FLAT200" into "Coupon code"\nclick "Apply"\ndone "applied"')
    assert res["status"] == "done" and presses(env, "Apply") == 3


def test_rr4_a_ticking_number_in_the_refusal_is_no_second_refusal():
    # the refusal carries a clock: it changed between the presses on its own, so its change at the press is no answer
    def show(n, acts):
        applied = [a[1] for a in acts].count("Apply")
        return "Cart" if not applied else f"Cart\nOffer ends in 00:{60 - n:02d} - minimum order Rs 1,500 for FLAT200"
    env = TextEnv({"cart": COUPON_PAGE}, "cart", show=show)
    res = make(env).run('type "FLAT200" into "Coupon code"\nclick "Apply"\nclick "Apply"\nclick "Apply"\ndone "x"')
    assert res["status"] == "stopped" and presses(env, "Apply") == 2


# ----------------------------------------------------------------------------- rr5: image link + title link

def cards_with_images():
    rows = []
    for slug, name in (("a", "Backpack"), ("b", "Bike Light"), ("c", "Jacket")):
        rows += [("link", name, f"/p/{slug}"), ("link", name, f"/p/{slug}"), ("button", "Add to cart", "")]
    return {"list": rows}


def test_rr5_a_pick_among_cards_whose_image_and_title_links_share_the_name_is_stored_with_its_anchor():
    env = Clicks(cards_with_images(), "list")
    it = make(env, FakePlanner(patch=['pick 5 "Add to cart of the Bike Light"']))
    res = it.run('click "Add to cart"\ndone "added"')
    assert res["status"] == "done" and env.clicked == 5
    prog = it.effective_program()
    assert prog.splitlines()[0] == 'click "Add to cart" near "Bike Light"'
    env2 = Clicks(cards_with_images(), "list")
    res2 = make(env2).run(prog)                                    # (no planner replies: a call would raise)
    assert res2["status"] == "done" and env2.clicked == 5 and res2["stats"]["llm_calls"] == 0


def test_rr5_near_an_image_link_takes_its_own_cards_copy_in_page_order():
    # the anchor found first is the IMAGE link (before the title): page order measures from the card's two links
    for name, want in (("Backpack", 2), ("Bike Light", 5), ("Jacket", 8)):
        env = Clicks(cards_with_images(), "list")
        res = exact(env).run(f'click "Add to cart" near "{name}"\ndone "added"')
        assert res["status"] == "done" and env.clicked == want, name


# ----------------------------------------------------------------------------- rr6: a picked box's description

def test_rr6_a_picked_box_described_with_a_risky_word_is_still_ticked():
    # "the user to delete" is the planner's description; the tick itself is no irreversible action
    env = StateEnv(with_email(), "users")
    it = make(env, FakePlanner(patch=['pick 5 "Bob\'s row, the user to delete"']))
    res = it.run('check "Bob"\ndone "ok"')
    assert res["status"] == "done" and ticks(env) == ["unchecked", "checked", "unchecked"]
    assert any("Bob's row, the user to delete" in a[1] for a in it.acted)     # (recorded under the description)
