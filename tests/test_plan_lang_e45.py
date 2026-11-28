r"""
RESEARCH E45: integration review of the E41 groups + E42 (research_notes/autopilot/integration_review_e41.json),
group I1 = dompilot/plan_lang.py, findings 2, 4, 5, 8, 10, 11, 12. Fakes for the interpreter; the page / action side of
findings 2, 11 and 12 is tested in real Chromium in tests/test_e45_checks_chromium.py.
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
    # name, e-mail, box: "Bob"'s closest box in page order is Alice's; the DOM puts Bob's own box with him
    env = NearEnv(with_email(), "users", rows={"Alice": 2, "Bob": 5, "Carol": 8})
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
    env2 = Env(rows, "users")                                     # the same conflict for a box: the planner picks
    planner = FakePlanner(patch=['done "gave up"'])
    assert exact(env2, planner).run('check "Select row" near "Bob"\ndone "x"')["message"] == "gave up"
    assert env2.actions == []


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
