r"""
RESEARCH E39: fixes for the adversarial review of E37/E38 (research_notes/autopilot/review_e37_e38.json, group G1 =
the interpreter). Each test is a reproduced review scenario; the finding number is in its comment. Fakes only.
    .venv\Scripts\python -m pytest tests\test_plan_lang_e39.py -q
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_lang as pl                                                     # noqa: E402
from runtime import Runtime                                               # noqa: E402
from test_plan_lang import (LOAD_MORE, LOAD_PROG, SHOP, ActEnv, FakeEnv, FakePlanner, FakeRT,  # noqa: E402
                            make)


class Off:
    """mcp_server llm_help=False: the caller wrote the program; nothing may ask an LLM."""
    off = True


class PageEnv(ActEnv):
    """ActEnv with visible text: `texts` maps url -> text, or a function (env) -> text."""

    def __init__(self, *a, texts=None, **kw):
        super().__init__(*a, **kw)
        self.texts = texts or {}

    def text(self):
        t = self.texts(self) if callable(self.texts) else self.texts.get(self.url, "")
        return t


class ExactRT(FakeRT):
    """FakeRT with the real exact-label shortcut in front of it, as Runtime.decide does with Laya (E34)."""
    exact_match = staticmethod(Runtime.exact_match)

    def decide(self, page, command, elements):
        hit = Runtime.exact_match(command, elements)
        if hit is not None:
            op, el = hit
            return {"element": el, "op": op, "value": "", "confidence": 1.0, "model_ms": 0, "model": "exact",
                    "ranking": [(el, 1.0)], "p_op": 1.0, "top": [], "top_logit": 99.0, "status": "act",
                    "reason": "exact label match", "mismatch": False}
        return super().decide(page, command, elements)


def interp(env, planner=None, rt=None, **kw):
    return pl.Interpreter(rt or FakeRT(), env, planner or FakePlanner(), "test goal", say=lambda *_: None,
                          skills={}, **kw)


# ----------------------------------------------------------------------------- 1, 26: error-text checks

LOGIN_TEXT = ("Login Page\nThis is where you can log into the secure area. Enter tomsmith for the username and "
              "SuperSecretPassword! for the password. If the information is wrong you should see error messages.\n"
              "Username\nPassword\nLogin")


def test_done_after_a_navigation_to_a_page_with_static_error_words_finishes():
    # 1: practice task 1 - Logout loads the login page, whose static help text says "wrong ... error messages"
    pages = {"secure": [("link", "Logout", "")],
             "login": [("input", "Username", ""), ("input", "Password", ""), ("button", "Login", "")]}
    texts = {"secure": "Secure Area\nWelcome to the Secure Area. When you are done click logout below.\nLogout",
             "login": LOGIN_TEXT}
    for planner in (Off(), FakePlanner()):
        env = PageEnv(pages, "secure", on_click={("secure", "Logout"): "login"}, texts=texts)
        res = make(env, planner).run('click "Logout"\ndone "logged out"')
        assert res["status"] == "done" and res["stats"]["llm_calls"] == 0


def test_a_live_counter_next_to_old_error_words_is_not_a_new_error():
    # 1: "Sale ends in 00:299 Minimum order 499" - the window changed only by the ticking counter
    class Counter(ActEnv):
        reads = 0

        def text(self):
            self.reads += 1
            return f"Sale ends in 00:{300 - self.reads:03d} Minimum order 499 for free delivery\nCart: {len(self.actions)} items"
    env = Counter({"shop": [("button", "Add to cart", "")]}, "shop")
    res = make(env, FakePlanner(patch=['done "added"'] * 6)).run('click "Add to cart"\ndone "added"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0


COUPON_PAGE = {"cart": [("input", "Coupon code", ""), ("button", "Apply", "")]}
# for `if found "Invalid coupon"`: FakeRT would take a "Coupon code" element for it (a shared word)
PROMO_PAGE = {"cart": [("input", "Promo code", ""), ("button", "Apply", "")]}


def test_a_guessed_error_check_ignores_text_that_was_there_before_the_action():
    # 1: the coupon worked; the footer "Can't find your order?" was on the page all along
    def texts(env):
        applied = "Coupon WELCOME20 applied\n" if any(a[1] == "Apply" for a in env.actions) else ""
        return f"Cart\n{applied}Can't find your order? Contact us"
    prog = ('type "WELCOME20" into "Coupon code"\nclick "Apply"\nif text "Invalid coupon":\n'
            '    type "FLAT200" into "Coupon code"\n    click "Apply"\nelse:\n    done "applied"')
    for planner in (Off(), FakePlanner()):
        env = PageEnv(COUPON_PAGE, "cart", texts=texts)
        res = make(env, planner).run(prog)
        assert res["status"] == "done" and res["message"] == "applied" and res["stats"]["llm_calls"] == 0


def test_a_guessed_error_check_fires_once_per_statement_and_message():
    # 1: a planner that keeps its check used to be asked 4 times and the run stopped "stuck"
    def texts(env):
        return "Cart\nThis coupon has expired." if any(a[1] == "Apply" for a in env.actions) else "Cart"
    check = 'if found "Invalid coupon":\n    type "FLAT200" into "Promo code"\n    click "Apply"'
    env = PageEnv(PROMO_PAGE, "cart", texts=texts)
    planner = FakePlanner(patch=[check] * 6)
    res = make(env, planner).run('type "WELCOME20" into "Promo code"\nclick "Apply"\n' + check)
    assert "This coupon has expired" in planner.calls[0][1]["error"]
    assert res["stats"]["llm_calls"] == 1 and res["status"] == "finished"


def test_done_check_with_llm_help_off_finishes_and_notes_the_message():
    # 1: with LLM help off the checks never stop a run (the caller sees the message in the log)
    class SignupEnv(ActEnv):
        def text(self):
            return ("Review\nYou must accept the Terms of Service to continue"
                    if any(a[1] == "Create account" for a in self.actions) else "Review your details")
    env = SignupEnv({"review": [("checkbox", "I agree to the Terms of Service", ""),
                                ("button", "Create account", "")]}, "review")
    res = make(env, Off()).run('click "Create account"\ndone "created"')
    assert res["status"] == "done"
    assert any("You must accept the Terms of Service" in line for line in res["log"])


def test_a_fresh_error_on_the_same_page_still_reaches_the_planner():
    # F8 kept: the same page shows a new error after the action -> the planner sees it once
    def texts(env):
        return ("Review\nYou must accept the Terms of Service to continue"
                if any(a[1] == "Create account" for a in env.actions) else "Review your details")
    env = PageEnv({"review": [("checkbox", "I agree to the Terms of Service", ""), ("button", "Create account", "")]},
                  "review", texts=texts)
    planner = FakePlanner(patch=['done "created"'])
    res = make(env, planner).run('click "Create account"\ndone "created"')
    assert len(planner.calls) == 1 and "You must accept the Terms of Service" in planner.calls[0][1]["error"]
    assert res["status"] == "done"


def test_error_sentences_are_cut_at_line_and_sentence_ends():
    # 26: the window stops at . ! ? and at a line break (newlines used to be collapsed before the scan)
    text = "Welcome back\nThis coupon has expired. Try FLAT200!\nCan't find your order? Contact us"
    assert pl.error_sentences(text) == ["This coupon has expired.", "Can't find your order?"]


def test_the_error_scan_is_fast_on_a_big_page():
    # 26: the old regex backtracked ~80 times per character: ~2.7 s per scan of a 200k-character page
    words = ("lorem ipsum dolor sit amet consectetur " * 6000)[:200_000]
    t0 = time.perf_counter()
    assert pl.error_sentences(words) == []
    assert time.perf_counter() - t0 < 0.5
    env = PageEnv({"p": [("button", "Next", "")]}, "p", texts={"p": words})
    t0 = time.perf_counter()
    res = make(env).run('click "Next"\ndone "x"')             # the done check scans the page twice
    assert res["status"] == "done" and time.perf_counter() - t0 < 1.0


# ----------------------------------------------------------------------------- 2, 15: dialog-first decisions

BANNER_PAGE = {"home": [("link", "Home", ""), ("link", "Settings", ""), ("button", "Cookie settings", ""),
                        ("button", "Accept all", "")]}
BANNER = {"Cookie settings", "Accept all"}


def test_a_non_modal_banner_does_not_take_a_page_click():
    # 2: a cookie banner built as role=dialog (not modal) used to win over the page's exact "Settings" link
    env = ActEnv(BANNER_PAGE, "home", dialog=BANNER, modal=set())
    res = interp(env, rt=ExactRT()).run('click "Settings"\ndone "x"')
    assert env.actions == [("CLICK", "Settings", "", False)] and res["status"] == "done"


def test_without_a_modal_flag_a_full_page_exact_label_beats_a_dialog_pick():
    # 2: the collector gave no modal flag (every dialog counts as on top): an exact label that exactly one page
    # element has wins. With a KNOWN modal the page behind it is blocked (re-review 1, below).
    env = ActEnv(BANNER_PAGE, "home", dialog=BANNER)
    interp(env, rt=ExactRT()).run('click "Settings"\ndone "x"')
    assert env.actions == [("CLICK", "Settings", "", False)]


def test_a_modal_dialog_still_comes_first_when_nothing_is_exact():
    # F9 kept: "Name" is the modal invite dialog's "Full name", not the page's search box
    els = [("input", "Search by name or email", ""), ("input", "Full name", ""), ("button", "Send invite", "")]
    env = ActEnv({"users": els}, "users", dialog={"Full name", "Send invite"}, modal={"Full name", "Send invite"})
    interp(env, rt=ExactRT()).run('type "Neha Bansal" into "Name"\ndone "x"')
    assert env.actions == [("TYPE", "Full name", "Neha Bansal", False)]


def test_an_exact_page_label_the_line_cannot_use_does_not_hide_the_dialog():
    # 2 (kept F9/F10): the nav link "Team" goes elsewhere - it is no answer to the invite dialog's "Team" dropdown
    dialog = [("input", "Team: All teams ▾", ""), ("button", "Send invite", "")]
    pages = {"users": [("link", "Team", "/team")] + dialog,
             "open": [("link", "Team", "/team")] + dialog + [("button", "Marketing", ""), ("button", "Sales", "")]}
    inside = {"Team: All teams ▾", "Send invite", "Marketing", "Sales"}
    env = ActEnv(pages, "users", on_click={("users", "Team: All teams ▾"): "open"}, dialog=inside, modal=inside)
    res = interp(env, rt=ExactRT()).run('select "Marketing" from "Team"\ndone "x"')
    assert env.actions == [("CLICK", "Team: All teams ▾", "", False), ("CLICK", "Marketing", "", False)]
    assert res["status"] == "done"


def test_a_dialog_pick_of_the_wrong_kind_falls_back_to_the_page():
    # 2 (TYPE variant): a confident button pick in a dialog with no inputs used to fail "needs a input"
    els = [("input", "Email address", ""), ("button", "Email preferences", "")]
    env = ActEnv({"p": els}, "p", dialog={"Email preferences"}, modal={"Email preferences"})
    res = make(env, FakePlanner(patch=['done "gave up"'])).run('type "a@b.co" into "Email address"\ndone "x"')
    assert env.actions == [("TYPE", "Email address", "a@b.co", False)] and res["stats"]["llm_calls"] == 0


def test_a_non_modal_banner_does_not_skip_the_ambiguity_defer():
    # 15: `click "Accept"` clicked the banner's "Accept all cookies" (consent never given)
    els = [("button", "Accept invitation", ""), ("link", "Team settings", ""), ("button", "Accept all cookies", ""),
           ("button", "Reject all", "")]
    env = ActEnv({"inv": els}, "inv", dialog={"Accept all cookies", "Reject all"}, modal=set())
    make(env, FakePlanner(patch=['done "asked"'])).run('click "Accept"\ndone "x"')
    assert ("CLICK", "Accept all cookies", "", False) not in env.actions
    env2 = ActEnv({"inv": els}, "inv", dialog={"Accept all cookies", "Reject all"}, modal=set())
    interp(env2, rt=ExactRT()).run('click "Accept invitation"\ndone "x"')
    assert env2.actions == [("CLICK", "Accept invitation", "", False)]


# ----------------------------------------------------------------------------- 3: `if found` with a dialog open

def test_if_found_with_an_else_runs_the_else_while_a_banner_is_open():
    # 3: the else branch never ran while any dialog was visible; with LLM help off the run stopped
    pages = {"home": [("button", "Accept all cookies", ""), ("button", "Reject", ""), ("link", "Login", "")],
             "login": [("input", "Username", "")]}
    prog = 'if found "Sign out":\n    done "already in"\nelse:\n    click "Login"\ndone "on the login page"'
    for planner in (Off(), FakePlanner()):
        env = ActEnv(pages, "home", on_click={("home", "Login"): "login"}, dialog={"Accept all cookies", "Reject"})
        res = make(env, planner).run(prog)
        assert res["status"] == "done" and env.actions == [("CLICK", "Login", "", False)]
        assert res["stats"]["llm_calls"] == 0


def test_a_non_modal_dialog_that_was_there_before_the_last_action_stays_quiet():
    # 3: only a dialog that appeared after the last action (or a modal one) can mean a skipped required step
    banner = [("button", "Accept all cookies", ""), ("button", "Reject", "")]
    pages = {"home": banner + [("link", "Products", "")], "products": banner + [("link", "Milton Flask", "")]}
    env = ActEnv(pages, "home", on_click={("home", "Products"): "products"}, dialog={"Accept all cookies", "Reject"},
                 modal=set())
    res = make(env, FakePlanner(patch=['done "patched"'])).run(
        'click "Products"\nif found "Newsletter":\n    click "Newsletter"\ndone "x"')
    assert res["message"] == "x" and res["stats"]["llm_calls"] == 0


DELETE_PAGES = {"users": [("button", "Delete", ""), ("link", "Karan Malhotra", "")],
                "confirm": [("button", "Cancel", ""), ("button", "Delete user", "")]}
DELETE_PROG = 'click "Delete"\nif found "Confirm":\n    click "Confirm"\ndone "deleted"'


def test_the_dialog_check_fires_once_per_statement():
    # 3: a planner that answers with the same `if found` was asked again and again until "stuck"
    env = ActEnv(DELETE_PAGES, "users", on_click={("users", "Delete"): "confirm"}, dialog={"Cancel", "Delete user"})
    planner = FakePlanner(patch=['if found "Confirm":\n    click "Confirm"'] * 6)
    res = make(env, planner, allow_irreversible=True).run(DELETE_PROG)
    assert res["stats"]["llm_calls"] == 1 and res["status"] == "done"
    assert "a dialog" in planner.calls[0][1]["error"]


def test_the_dialog_check_with_llm_help_off_keeps_the_old_skip_and_notes_it():
    env = ActEnv(DELETE_PAGES, "users", on_click={("users", "Delete"): "confirm"}, dialog={"Cancel", "Delete user"})
    res = make(env, Off(), allow_irreversible=True).run(DELETE_PROG)
    assert res["status"] == "done" and any("Delete user" in line for line in res["log"])


# ----------------------------------------------------------------------------- 5, 11: repeated submit

def test_an_identical_refill_does_not_rearm_a_submit_button():
    # 5: the E23 failure - re-fill with the same value, then submit again
    env = ActEnv({"form": [("input", "Name", ""), ("button", "Submit", "")]}, "form")
    res = make(env).run('type "Bob" into "Name"\nclick "Submit"\ntype "Bob" into "Name"\nclick "Submit"\ndone "x"')
    assert res["status"] == "stopped" and "second time" in res["message"]
    assert [a[1] for a in env.actions].count("Submit") == 1


def test_a_done_check_patch_that_refills_the_form_does_not_register_twice():
    # 11: "You must verify your email" on the success page sent `done` to the planner, whose re-fill + Register
    # pressed Register a second time
    def texts(env):
        return ("Thanks for registering! You must verify your email before you can log in."
                if any(a[1] == "Register" for a in env.actions) else "Create your account")
    env = PageEnv({"reg": [("input", "Name", ""), ("input", "Email", ""), ("button", "Register", "")]}, "reg",
                  texts=texts)
    fill = 'type "Ann" into "Name"\ntype "ann@x.io" into "Email"\nclick "Register"\n'
    res = make(env, FakePlanner(patch=[fill + 'done "registered"'])).run(fill + 'done "registered"')
    assert [a[1] for a in env.actions].count("Register") == 1 and res["status"] == "stopped"


def test_ticking_a_box_then_unticking_it_is_the_same_input():
    env = ActEnv({"f": [("checkbox", "Remember me", ""), ("button", "Submit", "")]}, "f")
    res = make(env).run('click "Submit"\nclick "Remember me"\nclick "Remember me"\nclick "Submit"\ndone "x"')
    assert res["status"] == "stopped" and [a[1] for a in env.actions].count("Submit") == 1
    env2 = ActEnv({"f": [("checkbox", "Remember me", ""), ("button", "Submit", "")]}, "f")
    res2 = make(env2).run('click "Submit"\nclick "Remember me"\nclick "Submit"\ndone "x"')
    assert res2["status"] == "done" and [a[1] for a in env2.actions].count("Submit") == 2


# ----------------------------------------------------------------------------- 6, 12, 13, 14: custom dropdowns

def test_a_dropdown_trigger_that_would_commit_is_refused():
    # 13: `select ... from "Delivery slot"` pressed "Confirm delivery slot" as the trigger
    env = ActEnv({"slot": [("input", "Choose a time", ""), ("button", "Confirm delivery slot", "")]}, "slot")
    planner = FakePlanner(patch=['done "gave up"'])
    make(env, planner).run('select "Tomorrow 9-11" from "Delivery slot"\ndone "x"')
    assert env.actions == [] and "Confirm delivery slot" in planner.calls[0][1]["error"]


def test_a_commit_word_that_is_part_of_the_field_name_is_a_trigger():
    pages = {"list": [("input", "Sort order: Newest ▾", "")],
             "open": [("input", "Sort order: Newest ▾", ""), ("button", "Newest", ""), ("button", "Oldest", "")]}
    env = ActEnv(pages, "list", on_click={("list", "Sort order: Newest ▾"): "open"})
    res = make(env).run('select "Oldest" from "Sort order"\ndone "x"')
    assert res["status"] == "done" and env.actions[-1] == ("CLICK", "Oldest", "", False)


def test_select_custom_does_not_type_into_a_field_that_does_not_fit():
    # 12: "City name" -> the "Full name" input was opened and overwritten with "Mumbai"
    env = ActEnv({"profile": [("input", "Full name", ""), ("button", "Continue", "")]}, "profile")
    planner = FakePlanner(patch=['done "gave up"'])
    make(env, planner).run('select "Mumbai" from "City name"\ndone "x"')
    assert env.actions == [] and "City name" in planner.calls[0][1]["error"]


def test_dropdown_steps_are_not_learned_as_type_decisions(tmp_path):
    # 12: memory learned 'type|city name' -> the wrong input from a dropdown's typing step
    import memory as mem
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    pages = {"form": [("input", "Country", ""), ("button", "Continue", "")],
             "sugg": [("input", "Country", ""), ("button", "India", ""), ("button", "Indonesia", ""),
                      ("button", "Continue", "")]}
    env = ActEnv(pages, "form", on_type={("form", "Country"): "sugg"})
    it = pl.Interpreter(FakeRT(), env, FakePlanner(), "set the country to India", say=lambda *_: None, memory=m)
    assert it.run('select "India" from "Country"\ndone "ok"')["status"] == "done"
    it.learn(ok=True)
    assert m.decision("form", "type Pune into Country") is None


def test_select_custom_needs_an_exact_or_whole_word_option():
    # 6: "UK" -> Ukraine (the only label starting with "uk")
    pages = {"form": [("link", "Home", ""), ("button", "Country", "")],
             "open": [("link", "Home", ""), ("button", "Country", ""), ("button", "United Kingdom", ""),
                      ("button", "Ukraine", ""), ("button", "United States", "")]}
    env = ActEnv(pages, "form", on_click={("form", "Country"): "open"})
    planner = FakePlanner(patch=['done "asked"'])
    make(env, planner).run('select "UK" from "Country"\ndone "x"')
    assert ("CLICK", "Ukraine", "", False) not in env.actions and "United Kingdom" in planner.calls[0][1]["error"]
    env2 = ActEnv({"form": pages["form"], "open": pages["open"][:2] + [("button", "United Kingdom (UK)", ""),
                                                                       ("button", "United States", "")]},
                  "form", on_click={("form", "Country"): "open"})
    res = make(env2).run('select "United Kingdom" from "Country"\ndone "x"')
    assert env2.actions[-1] == ("CLICK", "United Kingdom (UK)", "", False) and res["status"] == "done"


def test_select_custom_never_clicks_an_unrelated_page_element():
    # 6 / 14: nothing new appeared, so the whole page was searched: the "Blue" link, "Upgrade to Premium"
    for page, prog, wrong in (
            ([("link", "Blue", ""), ("button", "Colour", ""), ("link", "Red", "")], 'select "Blue" from "Colour"', "Blue"),
            ([("button", "Plan: Basic", ""), ("button", "Upgrade to Premium", "")], 'select "Premium" from "Plan"',
             "Upgrade to Premium")):
        env = ActEnv({"p": page}, "p")
        planner = FakePlanner(patch=['done "asked"'])
        make(env, planner).run(prog + '\ndone "x"')
        assert ("CLICK", wrong, "", False) not in env.actions and len(planner.calls) == 1


def test_an_autocomplete_types_before_it_looks_for_the_option():
    # 14: the stale page link "Shipping to India" was clicked before the value was even typed
    pages = {"form": [("input", "Country", ""), ("link", "Shipping to India", "")],
             "sugg": [("input", "Country", ""), ("link", "Shipping to India", ""), ("button", "India", "")]}
    env = ActEnv(pages, "form", on_type={("form", "Country"): "sugg"})
    res = make(env).run('select "India" from "Country"\ndone "ok"')
    assert env.actions[-1] == ("CLICK", "India", "", False) and res["status"] == "done"
    assert ("CLICK", "Shipping to India", "", False) not in env.actions


# ----------------------------------------------------------------------------- 8: `if found` page-text fallback

def test_if_found_text_fallback_matches_whole_words_only():
    # 8: "Close" was found in "Our store is closed on Sundays"
    class Env(ActEnv):
        def text(self):
            return "Our store is closed on Sundays"
    env = Env({"home": [("link", "Home", ""), ("link", "Products", ""), ("link", "Login", "")]}, "home")
    res = make(env).run('if found "Close":\n    done "a pop-up"\ndone "no pop-up"')
    assert res["message"] == "no pop-up"


def test_if_found_needs_an_element_when_its_branch_clicks_that_label():
    # 8: instruction text "Verify button Log out is displayed" made `if found "Log out": click "Log out"` a yes
    class Env(ActEnv):
        def text(self):
            return "Test login\nVerify button Log out is displayed on the new page"
    env = Env({"login": [("input", "Username", ""), ("button", "Submit", "")]}, "login")
    res = make(env, FakePlanner(patch=['done "patched"'])).run('if found "Log out":\n    click "Log out"\ndone "x"')
    assert res["message"] == "x" and res["stats"]["llm_calls"] == 0


# ----------------------------------------------------------------------------- 18, 20: the stored program

def test_a_patched_conditional_keeps_its_condition_in_the_stored_program():
    # 18: the guessed-error patch replaced the whole `if found "Invalid coupon"` block -> FLAT200 always
    def texts(env):
        return "Cart\nThis coupon has expired." if any(a[1] == "Apply" for a in env.actions) else "Cart"
    env = PageEnv(PROMO_PAGE, "cart", texts=texts)
    planner = FakePlanner(patch=['type "FLAT200" into "Promo code"\nclick "Apply"'])
    res = make(env, planner).run('type "WELCOME20" into "Promo code"\nclick "Apply"\nif found "Invalid coupon":\n'
                                 '    type "FLAT200" into "Promo code"\n    click "Apply"\ndone "applied"')
    assert res["status"] == "done" and ("TYPE", "Promo code", "FLAT200", False) in env.actions
    assert len(planner.calls) == 1 and "This coupon has expired" in planner.calls[0][1]["error"]
    assert 'if found "Invalid coupon":' in res["program"]


def test_a_one_line_patch_of_a_dialog_check_does_not_overwrite_the_check():
    # 18: `click "Allow all"` became an unconditional first line; replays without the banner failed
    pages = {"home": [("button", "Allow all", ""), ("button", "Reject", ""), ("link", "Products", "")],
             "products": [("link", "Home", "")]}
    env = ActEnv(pages, "home", on_click={("home", "Products"): "products"}, dialog={"Allow all", "Reject"})
    res = make(env, FakePlanner(patch=['click "Allow all"'])).run(
        'if found "Accept cookies":\n    click "Accept cookies"\nopen "Products"\ndone "x"')
    assert res["status"] == "done" and env.actions[0] == ("CLICK", "Allow all", "", False)
    assert res["program"].startswith('if found "Accept cookies":')


def test_a_one_line_loop_round_patch_does_not_replace_a_line_that_worked_before():
    # 20: rounds 1-2 clicked "Load more"; round 3's 1-line patch overwrote it for every round (bench F3)
    env = ActEnv(LOAD_MORE, "p1", on_click={("p1", "Load more"): "p2", ("p2", "Load more"): "p3"})
    res = make(env, FakePlanner(patch=['click "Add to cart"'])).run(LOAD_PROG)
    assert res["status"] == "done" and ("CLICK", "Add to cart", "", False) in env.actions
    assert 'click "Load more"' in res["program"]


def test_a_one_line_patch_of_a_line_that_never_worked_is_still_kept_for_later_rounds():
    env = FakeEnv(SHOP, "list", flip={"Add to cart": "Remove"})
    planner = FakePlanner(patch=['click next "Add to cart"'])
    res = make(env, planner).run('repeat 3:\n    click next "buy button"\ndone "x"')
    assert res["status"] == "done" and len(planner.calls) == 1
    assert 'click next "Add to cart"' in res["program"]


# ----------------------------------------------------------------------------- 22: a recalled program that does not parse

def test_a_given_program_that_does_not_parse_stops_and_counts_as_a_fail(tmp_path):
    import memory as mem
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    it = pl.Interpreter(FakeRT(), FakeEnv(SHOP, "shop"), FakePlanner(), "search for red shoes", say=lambda *_: None,
                        memory=m)
    res = it.run('search ""red shoes""')
    assert res["status"] == "stopped" and "parse" in res["message"]
    # a real recalled item (the memory's own, as run_task passes it - a bare dict reads as a fuzzy fit since E39 G2)
    m.learn_program("search for red shoes", 'search "red shoes"', ok=True, verified=True)
    _, recalled = m.recall("search for red shoes")
    it.learn(res["status"] == "done", recalled)
    assert recalled["fails"] == 1


# ----------------------------------------------------------------------------- re-review of G1 (E39)

def test_a_known_modal_keeps_the_page_behind_it_out_even_for_an_exact_page_label():
    # re-review 1 (F9): the modal blocks the page, so the page's exact "Save" / "Email" is not what the line means
    modal = {"Display name", "Cancel", "Save changes"}
    els = [("link", "Home", ""), ("button", "Save", ""), ("input", "Display name", ""), ("button", "Cancel", ""),
           ("button", "Save changes", "")]
    env = ActEnv({"profile": els}, "profile", dialog=modal, modal=modal)
    interp(env, rt=ExactRT()).run('click "Save"\ndone "x"')
    assert env.actions == [("CLICK", "Save changes", "", False)]
    invite = {"Full name", "Email address", "Send invite"}
    els2 = [("input", "Email", ""), ("input", "Full name", ""), ("input", "Email address", ""),
            ("button", "Send invite", "")]
    env2 = ActEnv({"users": els2}, "users", dialog=invite, modal=invite)
    interp(env2, rt=ExactRT()).run('type "neha@acme.test" into "Email"\ndone "x"')
    assert env2.actions == [("TYPE", "Email address", "neha@acme.test", False)]


def test_a_dialog_check_patch_is_stored_inside_the_check_and_replays_without_the_planner(tmp_path):
    # re-review 2 (F6): the stored program kept the wrong guess, so every warm replay asked the planner again,
    # and with LLM help off it ended "done" without deleting the user
    import memory as mem
    m = mem.SiteMemory("admin.test", folder=tmp_path)
    goal = "delete the user Karan Malhotra"

    def env():
        return ActEnv(DELETE_PAGES, "users", on_click={("users", "Delete"): "confirm"},
                      dialog={"Cancel", "Delete user"})
    e1 = env()
    it = pl.Interpreter(FakeRT(), e1, FakePlanner(patch=['click "Delete user"']), goal, say=lambda *_: None,
                        memory=m, allow_irreversible=True)
    res = it.run(DELETE_PROG)
    assert res["status"] == "done" and e1.actions[-1] == ("CLICK", "Delete user", "", False)
    assert res["program"].startswith('click "Delete"\nif found "Confirm":')      # the check is kept
    it.learn(ok=True, verified=True)
    prog, _ = m.recall(goal)
    for planner in (FakePlanner(), Off()):
        e2 = env()
        r2 = pl.Interpreter(FakeRT(), e2, planner, goal, say=lambda *_: None, memory=m,
                            allow_irreversible=True).run(prog)
        assert r2["status"] == "done" and r2["stats"]["llm_calls"] == 0
        assert e2.actions[-1] == ("CLICK", "Delete user", "", False)


def test_a_stored_dialog_patch_runs_only_when_that_dialog_is_there():
    # re-review 2 / finding 18: the patch of a cookie-banner check must not fail replays without the banner
    banner = [("button", "Allow all", ""), ("button", "Reject", "")]
    pages = {"home": banner + [("link", "Products", "")], "products": [("link", "Home", "")]}
    clicks = {("home", "Products"): "products"}
    env = ActEnv(pages, "home", on_click=clicks, dialog={"Allow all", "Reject"})
    res = make(env, FakePlanner(patch=['click "Allow all"'])).run(
        'if found "Accept cookies":\n    click "Accept cookies"\nopen "Products"\ndone "x"')
    prog = res["program"]
    assert prog.startswith('if found "Accept cookies":') and 'click "Allow all"' in prog
    plain = ActEnv({"home": [("link", "Products", "")], "products": [("link", "Home", "")]}, "home", on_click=clicks)
    r2 = make(plain, Off()).run(prog)
    assert r2["status"] == "done" and plain.actions == [("CLICK", "Products", "", False)]
    again = ActEnv(pages, "home", on_click=clicks, dialog={"Allow all", "Reject"})
    r3 = make(again, Off()).run(prog)
    assert r3["status"] == "done" and again.actions[0] == ("CLICK", "Allow all", "", False)


def test_a_guessed_error_patch_is_stored_under_a_check_on_the_real_message():
    # re-review 2 (F7): the warm replay of the coupon program asked the planner again; a working coupon must
    # still not be replaced by FLAT200 (finding 18)
    def expired(env):
        return "Cart\nThis coupon has expired." if any(a[1] == "Apply" for a in env.actions) else "Cart"

    def works(env):
        return "Cart\nCoupon applied." if any(a[1] == "Apply" for a in env.actions) else "Cart"
    prog = ('type "WELCOME20" into "Promo code"\nclick "Apply"\nif found "Invalid coupon":\n'
            '    type "FLAT200" into "Promo code"\n    click "Apply"\ndone "applied"')
    env = PageEnv(PROMO_PAGE, "cart", texts=expired)
    res = make(env, FakePlanner(patch=['type "FLAT200" into "Promo code"\nclick "Apply"'])).run(prog)
    stored = res["program"]
    assert 'if text "This coupon has expired."' in stored and 'if found "Invalid coupon":' in stored
    for planner in (FakePlanner(), Off()):
        e2 = PageEnv(PROMO_PAGE, "cart", texts=expired)
        r2 = make(e2, planner).run(stored)
        assert r2["status"] == "done" and r2["stats"]["llm_calls"] == 0
        assert ("TYPE", "Promo code", "FLAT200", False) in e2.actions
    e3 = PageEnv(PROMO_PAGE, "cart", texts=works)
    r3 = make(e3, Off()).run(stored)
    assert r3["status"] == "done" and all(a[2] != "FLAT200" for a in e3.actions)


def test_a_planner_that_writes_the_check_again_leaves_it_as_it_was():
    # re-review 2: "write the line again" = the message does not change this step - nothing new to store
    def texts(env):
        return "Cart\nThis coupon has expired." if any(a[1] == "Apply" for a in env.actions) else "Cart"
    check = 'if found "Invalid coupon":\n    type "FLAT200" into "Promo code"\n    click "Apply"'
    env = PageEnv(PROMO_PAGE, "cart", texts=texts)
    res = make(env, FakePlanner(patch=[check])).run('type "WELCOME20" into "Promo code"\nclick "Apply"\n' + check)
    assert res["program"] == 'type "WELCOME20" into "Promo code"\nclick "Apply"\n' + check


def _signup_env():
    def texts(env):
        return ("Review\nYou must accept the Terms of Service to continue"
                if any(a[1] == "Create account" for a in env.actions) else "Review your details")
    return PageEnv({"review": [("checkbox", "I agree to the Terms of Service", ""),
                               ("button", "Create account", "")]}, "review", texts=texts)


def test_with_llm_help_off_the_check_notes_are_said_as_problems():
    # re-review 3: mcp_server returns the say() lines starting with "!" (its `problems`), not the log
    def problems(env, prog, **kw):
        lines = []
        res = pl.Interpreter(FakeRT(), env, Off(), "test goal", say=lines.append, skills={}, **kw).run(prog)
        return res, [line.strip() for line in lines if line.strip().startswith("!")]
    res, said = problems(_signup_env(), 'click "Create account"\ndone "created"')
    assert res["status"] == "done" and any("You must accept the Terms of Service" in p for p in said)

    def coupon(env):
        return "Cart\nThis coupon has expired." if any(a[1] == "Apply" for a in env.actions) else "Cart"
    res, said = problems(PageEnv(PROMO_PAGE, "cart", texts=coupon),
                         'type "WELCOME20" into "Promo code"\nclick "Apply"\nif found "Invalid coupon":\n'
                         '    click "Apply"\ndone "applied"')
    assert any("This coupon has expired" in p for p in said)
    res, said = problems(ActEnv(DELETE_PAGES, "users", on_click={("users", "Delete"): "confirm"},
                                dialog={"Cancel", "Delete user"}), DELETE_PROG, allow_irreversible=True)
    assert any("Delete user" in p and "dialog" in p for p in said)


def test_the_mcp_result_of_an_llm_off_run_carries_the_done_check_note(tmp_path):
    # re-review 3, through the real mcp_server.Runs._result (in a child process: mcp_server takes over fd 0 / 1)
    import json
    import subprocess
    root = Path(__file__).resolve().parent.parent
    code = r"""
import json, sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])
import mcp_server, plan_lang as pl
from test_plan_lang import FakeRT
from test_plan_lang_e39 import _signup_env
trace = SimpleNamespace(log=[], dir=Path(sys.argv[3]), final=None, reads=[])
r = pl.Interpreter(FakeRT(), _signup_env(), mcp_server.OffPlanner(), "sign up", say=trace.log.append,
                   skills={}).run('click "Create account"\ndone "created"')
Path(sys.argv[4]).write_text(json.dumps(mcp_server.Runs._result({"run_id": "r1", "expect_text": ""}, trace, r)))
"""
    out = tmp_path / "out.json"
    subprocess.run([sys.executable, "-c", code, str(root / "dompilot"), str(root / "tests"), str(tmp_path), str(out)],
                   check=True, timeout=120, capture_output=True, stdin=subprocess.DEVNULL)
    result = json.loads(out.read_text())
    assert result["dompilot_status"] == "done"
    assert any("You must accept the Terms of Service" in p for p in result.get("problems", []))


EDIT_ROWS = [("link", "Karan Malhotra", ""), ("button", "Edit", ""), ("link", "Neha Bansal", ""),
             ("button", "Edit", "")]
EDIT_MODAL = [("select", "Team", ""), ("button", "Cancel", ""), ("button", "Save changes", "")]
EDIT_PAGES = {"/users": EDIT_ROWS, "/users#edit": EDIT_ROWS + EDIT_MODAL}      # the same page, a modal open
EDIT_ONE = 'click "Edit" near "{}"\nselect "Marketing" from "Team"\nclick "Save changes"\n'


def test_the_same_value_saved_for_another_record_in_a_new_dialog_is_not_a_resubmit():
    # re-review 4: a bulk edit (same team for two people) was stopped at the second "Save changes"
    clicks = {("/users", "Edit"): "/users#edit", ("/users#edit", "Save changes"): "/users"}
    env = ActEnv(EDIT_PAGES, "/users", on_click=clicks, dialog={"Team", "Cancel", "Save changes"})
    res = make(env).run(EDIT_ONE.format("Karan Malhotra") + EDIT_ONE.format("Neha Bansal") + 'done "moved"')
    assert res["status"] == "done" and [a[1] for a in env.actions].count("Save changes") == 2


def test_an_identical_refill_in_the_same_open_dialog_is_still_stopped():
    # re-review 4, E23 kept: the dialog stayed open after Save; the same value again + Save is a re-submit
    env = ActEnv(EDIT_PAGES, "/users", on_click={("/users", "Edit"): "/users#edit"},
                 dialog={"Team", "Cancel", "Save changes"})
    res = make(env).run(EDIT_ONE.format("Karan Malhotra") + 'select "Marketing" from "Team"\nclick "Save changes"\n'
                        'done "x"')
    assert res["status"] == "stopped" and [a[1] for a in env.actions].count("Save changes") == 1
    # ... and so is the same record's dialog opened again (the same Edit button) with the same value
    clicks = {("/users", "Edit"): "/users#edit", ("/users#edit", "Save changes"): "/users"}
    env2 = ActEnv(EDIT_PAGES, "/users", on_click=clicks, dialog={"Team", "Cancel", "Save changes"})
    res2 = make(env2).run(EDIT_ONE.format("Karan Malhotra") * 2 + 'done "x"')
    assert res2["status"] == "stopped" and [a[1] for a in env2.actions].count("Save changes") == 1


def test_a_page_submit_is_not_rearmed_by_a_dialog_that_appeared_after_it():
    # re-review 4, E23 kept: a "Thanks" dialog after Submit, then the same re-fill + Submit
    pages = {"form": [("input", "Name", ""), ("button", "Submit", "")],
             "form#thanks": [("input", "Name", ""), ("button", "Submit", ""), ("button", "Close", ""),
                             ("link", "Back to shop", "")]}
    env = ActEnv(pages, "form", on_click={("form", "Submit"): "form#thanks"}, dialog={"Close", "Back to shop"})
    res = make(env).run('type "Bob" into "Name"\nclick "Submit"\ntype "Bob" into "Name"\nclick "Submit"\ndone "x"')
    assert res["status"] == "stopped" and [a[1] for a in env.actions].count("Submit") == 1


def test_a_combobox_trigger_showing_a_commit_word_as_its_value_is_opened():
    # re-review 5: "Sort by: Order date" has "order" in its current value; a combobox submits nothing
    pages = {"list": [("link", "Orders", ""), ("input", "Sort by: Order date ▾", "")],
             "open": [("link", "Orders", ""), ("input", "Sort by: Order date ▾", ""), ("button", "Order date", ""),
                      ("button", "Price: High to Low", "")]}
    env = ActEnv(pages, "list", on_click={("list", "Sort by: Order date ▾"): "open"})
    res = make(env).run('select "Price: High to Low" from "Sort by"\ndone "sorted"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert env.actions == [("CLICK", "Sort by: Order date ▾", "", False), ("CLICK", "Price: High to Low", "", False)]
