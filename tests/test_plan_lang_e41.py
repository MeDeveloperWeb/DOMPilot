r"""
RESEARCH E41: root causes of the failing public-suite tasks (research_notes/autopilot/public_failure_analysis.json),
group P2 = the interpreter and the planner prompt. Each test reproduces one entry; its id is in the comment.
Fakes only (the collector side of `state` / `chrome` / `options` is tested with real Chromium by group P1).
    .venv\Scripts\python -m pytest tests\test_plan_lang_e41.py -q
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_lang as pl                                                     # noqa: E402
import plan_run                                                            # noqa: E402
from extractor import Element                                             # noqa: E402
from test_plan_lang import ActEnv, FakeEnv, FakePlanner, FakeRT, make     # noqa: E402


class StateEnv(ActEnv):
    """ActEnv whose rows may end with a dict of the collector's E41 fields (state, chrome, options). A click on a
    checkbox / radio flips its state as a browser would (a radio only ever becomes checked); `stuck` labels never
    change (a click that does not toggle). Elements get a selector, so the interpreter can find one again."""

    def __init__(self, *a, stuck=(), **kw):
        super().__init__(*a, **kw)
        self.stuck = set(stuck)

    def observe(self):
        els = super().observe()
        for e, row in zip(els, self.pages[self.url]):
            e.selector = f'[data-dompilot="{e.index}"]'
            if row and isinstance(row[-1], dict):
                for k, v in row[-1].items():
                    setattr(e, k, v)
        return els

    def act(self, result, press_enter=False):
        super().act(result, press_enter)
        el = result["element"]
        row = self.pages[self.url][el.index] if el.index < len(self.pages[self.url]) else None
        if (result["op"] == "CLICK" and row is not None and isinstance(row[-1], dict) and "state" in row[-1]
                and el.label not in self.stuck):
            on = "checked" in row[-1]["state"].split(",")
            row[-1]["state"] = "checked" if (el.role == "radio" or not on) else "unchecked"


class WordRT(FakeRT):
    """FakeRT with Laya's word guard (E28 / E36 no-overlap): a click whose words match no label is a mismatch, never
    an act (FakeRT alone calls one element, or several identical ones, a confident match for any command)."""

    def decide(self, page, command, elements):
        r = super().decide(page, command, elements)
        if r["top_logit"] <= 0:
            r.update(status="defer", mismatch=True, reason="no element on the page shares a word with the command")
        return r


def wmake(env, planner=None, **kw):
    return pl.Interpreter(WordRT(), env, planner or FakePlanner(), "test goal", say=lambda *_: None, skills={}, **kw)


def boxes(a="unchecked", b="checked"):
    return {"form": [("checkbox", "checkbox 1", "", "", {"state": a}),
                     ("checkbox", "checkbox 2", "", "", {"state": b})]}


def states(env):
    return [row[-1]["state"] for row in env.pages[env.url]]


# ----------------------------------------------------------------------------- ti-checkboxes: check / uncheck

@pytest.mark.parametrize("line, kind, args", [
    ('check "checkbox 1"', "check", ["checkbox 1"]),
    ('uncheck "Remember me"', "uncheck", ["Remember me"]),
    ('check the "Remember me" checkbox', "check", ["Remember me"]),
    ('tick "checkbox 1"', "check", ["checkbox 1"]),
    ('untick "checkbox 2"', "uncheck", ["checkbox 2"]),
])
def test_check_and_uncheck_parse(line, kind, args):
    st = pl.parse(line)[0]
    assert (st.kind, st.args) == (kind, args)


def test_check_ticks_only_the_boxes_that_are_not_ticked_yet():
    # ti-checkboxes "tick both": box 2 starts ticked; `click "checkbox 2"` used to UNtick it
    env = StateEnv(boxes(), "form")
    res = make(env).run('check "checkbox 1"\ncheck "checkbox 2"\ndone "both ticked"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert env.actions == [("CLICK", "checkbox 1", "", False)] and states(env) == ["checked", "checked"]
    assert any("already checked" in line for line in res["log"])


def test_uncheck_unticks_only_the_boxes_that_are_ticked():
    # ti-checkboxes "untick both": `click "checkbox 1"` used to TICK box 1
    env = StateEnv(boxes(), "form")
    res = make(env).run('uncheck "checkbox 1"\nuncheck "checkbox 2"\ndone "both unticked"')
    assert res["status"] == "done" and env.actions == [("CLICK", "checkbox 2", "", False)]
    assert states(env) == ["unchecked", "unchecked"]


def test_a_check_replayed_from_another_start_state_still_ends_ticked():
    # a click program depends on the start state; a check program does not (memory replays)
    for start in (("unchecked", "unchecked"), ("checked", "checked"), ("checked", "unchecked")):
        env = StateEnv(boxes(*start), "form")
        res = make(env).run('check "checkbox 1"\ncheck "checkbox 2"\ndone "ok"')
        assert res["status"] == "done" and states(env) == ["checked", "checked"]


def test_a_check_whose_click_does_not_tick_the_box_goes_to_the_planner():
    env = StateEnv(boxes(), "form", stuck={"checkbox 1"})
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('check "checkbox 1"\ndone "ticked"')
    assert res["message"] == "gave up" and "still unchecked" in planner.calls[0][1]["error"]


def test_check_on_an_element_that_is_no_checkbox_goes_to_the_planner():
    env = StateEnv({"form": [("button", "Subscribe to the newsletter", "")]}, "form")
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('check "newsletter"\ndone "ticked"')
    assert env.actions == [] and res["message"] == "gave up"
    assert "not a checkbox" in planner.calls[0][1]["error"]


def test_a_radio_cannot_be_unticked_by_clicking_it():
    env = StateEnv({"form": [("radio", "Express delivery", "", "", {"state": "checked"})]}, "form")
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('uncheck "Express delivery"\ndone "x"')
    assert env.actions == [] and "radio" in planner.calls[0][1]["error"]
    env2 = StateEnv({"form": [("radio", "Express delivery", "", "", {"state": "unchecked"})]}, "form")
    res2 = make(env2).run('check "Express delivery"\ndone "chosen"')
    assert res2["status"] == "done" and env2.actions == [("CLICK", "Express delivery", "", False)]


def test_a_toggle_button_with_a_pressed_state_can_be_checked():
    env = StateEnv({"form": [("button", "Dark mode", "", "", {"state": "unchecked"})]}, "form")
    res = make(env).run('check "Dark mode"\ndone "on"')
    assert res["status"] == "done" and env.actions == [("CLICK", "Dark mode", "", False)]


def test_a_check_line_is_not_read_as_check_out():
    env = StateEnv({"shop": [("checkbox", "Out of stock", "", "", {"state": "unchecked"})]}, "shop")
    res = make(env).run('check "Out of stock"\ndone "filtered"')
    assert res["status"] == "done" and env.actions == [("CLICK", "Out of stock", "", False)]
    env2 = StateEnv({"shop": [("button", "Check out now", "")]}, "shop")
    assert make(env2).run('click "Check out now"\ndone "x"')["message"].startswith("needs permission")


def test_check_without_a_known_state_clicks_as_before():
    # an element list without the collector's state (an old extension build): the line still acts
    env = FakeEnv({"form": [("checkbox", "Remember me", "")]}, "form")
    res = make(env).run('check "Remember me"\ndone "x"')
    assert res["status"] == "done" and env.actions == [("CLICK", "Remember me", "", False)]


def test_the_planner_is_told_about_check_and_uncheck(monkeypatch):
    assert 'check "<label>"' in pl.LANGUAGE and 'uncheck "<label>"' in pl.LANGUAGE
    monkeypatch.setattr(plan_run.shutil, "which", lambda name: "claude")
    p = plan_run.ClaudePlanner()
    assert 'check "<label>"' in p.system and "never click" in p.system
    assert "SAME list" in p.system
    off = plan_run.ClaudePlanner(next_result=False)            # the baseline switch drops the whole statement
    assert "SAME list" not in off.system and "next result" not in off.system


# ----------------------------------------------------------------------------- pta-table-filter: state in page_text

def test_page_text_shows_the_state_of_each_control():
    env = StateEnv({"p": [("link", "Home", ""), ("checkbox", "Beginner", "", "", {"state": "checked"}),
                          ("checkbox", "Java", "", "", {"state": "unchecked"}),
                          ("button", "Apply", "", "", {"state": "disabled"})]}, "p")
    text = pl.page_text(env, env.observe())
    assert '[0] link "Home"\n' in text
    assert '[1] checkbox "Beginner" (checked)' in text and '[2] checkbox "Java" (unchecked)' in text
    assert '[3] button "Apply" (disabled)' in text


# ----------------------------------------------------------------------------- pst-cart-quantity/wood-saw

class FormFirstRT(FakeRT):
    """Laya's pick on the Wood Saw search page: the sidebar filter checkbox "Saw" (0.76), whenever it is offered."""

    def decide(self, page, command, elements):
        r = super().decide(page, command, elements)
        box = next((e for e in elements if e.role in ("checkbox", "radio", "input", "select")), None)
        if box is not None:
            r.update(element=box, status="act", confidence=0.76, ranking=[(box, 0.76)], mismatch=False)
        return r


SAW = {"search": [("checkbox", "Hand Saw", ""), ("checkbox", "Saw", ""), ("input", "Search", ""),
                  ("link", "ECO Wood Saw A B C D E $12.18", "product")],
       "product": [("input", "Quantity", "")]}


def test_open_never_picks_a_checkbox_radio_input_or_select():
    env = FakeEnv(SAW, "search")
    res = pl.Interpreter(FormFirstRT(), env, FakePlanner(), "g", say=lambda *_: None, skills={}).run(
        'open "Wood Saw"\ndone "opened"')
    assert res["status"] == "done" and env.actions == [("CLICK", "ECO Wood Saw A B C D E $12.18", "", False)]


def test_click_still_reaches_a_checkbox():
    env = FakeEnv(SAW, "search")
    res = pl.Interpreter(FormFirstRT(), env, FakePlanner(), "g", say=lambda *_: None, skills={}).run(
        'click "Saw"\ndone "filtered"')
    assert res["status"] == "done" and env.actions[0][1] == "Hand Saw"     # FormFirstRT's pick: any form control


# ----------------------------------------------------------------------------- yt-playback-speed/no-overlap-after-open

class LateMenuEnv(ActEnv):
    """The player's Settings menu: its "Playback speed" item is readable only after a short wait."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.waits = []

    def wait(self, ms):
        self.waits.append(ms)
        if self.url == "menu":
            self.url = self.title = "menu-ready"


MENU = {"player": [("button", "Settings", "")], "menu": [("button", "Quality", "")],
        "menu-ready": [("button", "Quality", ""), ("button", "Playback speed Normal", "")]}


def test_an_unsure_click_right_after_an_action_waits_once_and_decides_again():
    env = LateMenuEnv(MENU, "player", on_click={("player", "Settings"): "menu"})
    res = wmake(env).run('click "Settings"\nclick "Playback speed"\ndone "open"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert env.waits == [pl.SETTLE_RETRY_MS]
    assert [a[1] for a in env.actions] == ["Settings", "Playback speed Normal"]


def test_no_wait_without_a_recent_action():
    env = LateMenuEnv(MENU, "menu")
    planner = FakePlanner(patch=['done "gave up"'])
    res = wmake(env, planner).run('click "Playback speed"\ndone "open"')
    assert env.waits == [] and res["message"] == "gave up"


# ----------------------------------------------------------------------------- ws-static-pagination

PRODUCT = "div.col-md-4>div.thumbnail>div.caption>h4>a"
SOCIAL = "div.container>div.row>div.v2-footer__social>ul>li>a"
TOC = "div.page>div.toc>ul>li>a"
LAPTOPS = "https://webscraper.io/test-sites/e-commerce/static/computers/laptops?page=3"


def ws_page():
    chrome = {"chrome": True}
    return {LAPTOPS: [("link", "Jump to the product list", LAPTOPS + "#list", TOC),
                      ("link", "Jump to the page filters", LAPTOPS + "#filters", TOC),
                      ("link", "Jump to the page footer", LAPTOPS + "#footer", TOC),
                      ("link", "HP 350 G1", "/p/1", PRODUCT), ("link", "Asus VivoBook X441NA-GA190", "/p/2", PRODUCT),
                      ("link", "Lenovo V110-15IAP", "/p/3", PRODUCT), ("link", "Acer Aspire 3", "/p/4", PRODUCT),
                      ("link", "Dell Vostro 15", "/p/5", PRODUCT), ("link", "Asus X541NA", "/p/6", PRODUCT),
                      ("link", "Web Scraper on Facebook", "https://facebook.com/ws", SOCIAL, chrome),
                      ("link", "Web Scraper on Twitter", "https://twitter.com/ws", SOCIAL, chrome),
                      ("link", "Web Scraper on LinkedIn", "https://linkedin.com/ws", SOCIAL, chrome)],
            "/p/1": [("link", "Home", "")]}


def test_open_next_result_skips_page_chrome_and_in_page_links():
    env = StateEnv(ws_page(), LAPTOPS)
    res = make(env).run('open next result\ndone "opened"')
    assert res["status"] == "done" and env.actions == [("CLICK", "HP 350 G1", "", False)]


def test_a_chrome_list_is_still_used_when_the_page_has_no_other():
    # an element list without the flag, or a page whose only list sits in page chrome: as before
    env = StateEnv({"p": [("link", "Web Scraper on Facebook", "f", SOCIAL, {"chrome": True}),
                          ("link", "Web Scraper on Twitter", "t", SOCIAL, {"chrome": True}),
                          ("link", "Web Scraper on LinkedIn", "l", SOCIAL, {"chrome": True})], "f": []}, "p")
    res = make(env).run('open next result\ndone "opened"')
    assert res["status"] == "done" and env.actions[0][1] == "Web Scraper on Facebook"


# ----------------------------------------------------------------------------- books-deep-page

BOOK = "ol.row>li>article.product_pod>h3>a"
ALSO = "ul.row>li>article.product_pod>div.image_container>a"


def books():
    also = [("link", "Hungry Girl Clean and Hungry", "x1", ALSO), ("link", "The Dirty Little Secrets", "x2", ALSO),
            ("link", "Mesaerion The Best Science Fiction", "x3", ALSO)]
    return {"cat": [("link", "Fruits Basket Vol 7", "b1", BOOK), ("link", "Saga Volume 1 Compendium", "b2", BOOK),
                    ("link", "Lumberjanes Vol 2 Friendship", "b3", BOOK)],
            "b1": list(also), "b2": list(also), "b3": list(also)}


def test_two_open_next_results_in_a_row_open_the_next_item_of_the_same_list():
    # Sequential Art: the expansion for "open the second book" was `open next result` twice, no `go back`
    env = FakeEnv(books(), "cat")
    res = make(env).run('open next result\nopen next result\ndone "second book"')
    assert res["status"] == "done" and env.url == "b2"
    assert [a[1] for a in env.actions] == ["Fruits Basket Vol 7", "Saga Volume 1 Compendium"]
    assert any("go back" in line for line in res["log"])


def test_an_explicit_go_back_between_results_is_not_doubled():
    env = FakeEnv(books(), "cat")
    res = make(env).run('repeat 3:\n    open next result\n    go back\ndone "three"')
    assert res["status"] == "done" and env.url == "cat"
    assert [a[1] for a in env.actions] == ["Fruits Basket Vol 7", "Saga Volume 1 Compendium",
                                           "Lumberjanes Vol 2 Friendship"]


def test_a_result_that_opened_in_place_is_not_followed_by_a_go_back():
    # the first open did not navigate (a result that expands on the page): the second is the next of the list
    class InPlaceEnv(FakeEnv):
        backs = 0

        def act(self, result, press_enter=False):
            self.actions.append((result["op"], result["element"].label, result["value"], press_enter))

        def back(self):
            self.backs += 1
    env = InPlaceEnv({"cat": books()["cat"]}, "cat")      # (a quick-view: the link's click opens no page)
    res = make(env).run('open next result\nopen next result\ndone "two"')
    assert res["status"] == "done" and env.backs == 0
    assert [a[1] for a in env.actions] == ["Fruits Basket Vol 7", "Saga Volume 1 Compendium"]


# ----------------------------------------------------------------------------- yt-playback-speed: nested do

SPEED = {"player": [("button", "Settings", "")],
         "menu": [("button", "Tempo", ""), ("button", "Quality", "")],
         "speeds": [("button", "Increase playback speed 0.05", ""), ("button", "2", ""), ("button", "1.5", "")]}


def test_a_patch_inside_an_expansion_skips_the_later_line_whose_value_it_already_put():
    # the nested `do` chose 2; the expansion's own `select "2"` then ran and set the speed back (yt-playback-speed)
    env = FakeEnv(SPEED, "player", on_click={("player", "Settings"): "menu", ("menu", "Tempo"): "speeds"})
    planner = FakePlanner(
        expand=['click "Settings"\nclick "Playback speed"\nselect "2" from "Playback speed"',
                'click "Tempo"\nclick "2"'],
        patch=['do "open Tempo and choose 2"'])
    it = make(env, planner)
    res = it.run('do "set the playback speed to 2"\ndone "speed 2"')
    assert res["status"] == "done" and res["stats"]["patches"] == 1
    assert [a[1] for a in env.actions] == ["Settings", "Tempo", "2"]           # the old select never ran
    assert any(line.startswith('skipped select "2" from "Playback speed"') for line in res["log"])
    assert not any("set the playback speed" in k for k in it.skills)          # it needed a patch: not stored


def test_a_do_patch_for_one_line_of_an_expansion_keeps_the_lines_after_it():
    # re-review of P2 (major): a `do` patch that replaced only the failed line dropped the rest of the expansion -
    # the playlist was never ticked, and the run reached the main program's done (a false done)
    pages = {"video": [("button", "More actions", ""), ("button", "Close", "")],
             "menu": [("button", "Save", ""), ("button", "Close", "")],
             "dialog": [("checkbox", "Breakfast", ""), ("button", "Close", "")]}
    env = FakeEnv(pages, "video", on_click={("video", "More actions"): "menu", ("menu", "Save"): "dialog"})
    planner = FakePlanner(expand=['click "Save"\nclick "Breakfast"\nclick "Close"',
                                  'click "More actions"\nclick "Save"'],
                          patch=['do "open the more actions menu and click Save"'])
    res = make(env, planner).run('do "save this video to playlist Breakfast"\ndone "saved"')
    assert res["status"] == "done"
    assert [a[1] for a in env.actions] == ["More actions", "Save", "Breakfast", "Close"]


def test_a_do_patch_that_typed_the_failed_value_keeps_the_other_fields_of_the_expansion():
    pages = {"dlg": [("input", "Full name", ""), ("input", "Email address", ""), ("button", "Send invite", "")]}
    env = FakeEnv(pages, "dlg")
    planner = FakePlanner(expand=['type "Neha" into "Name of person"\ntype "n@x.in" into "Email"\n'
                                  'click "Send invite"', 'type "Neha" into "Full name"'],
                          patch=['do "fill in the full name Neha"'])
    res = make(env, planner).run('do "invite Neha n@x.in"\ndone "invited"')
    assert env.actions == [("TYPE", "Full name", "Neha", False), ("TYPE", "Email address", "n@x.in", False)]
    assert res["message"].startswith("needs permission") and "Send invite" in res["message"]


def test_the_same_value_for_a_second_field_is_still_typed():
    # a patch that typed the failed line's own value is that line - "Confirm email" with the same value still runs
    pages = {"form": [("input", "Email address", ""), ("input", "Confirm email", ""), ("button", "Next", "")]}
    env = FakeEnv(pages, "form")
    planner = FakePlanner(expand=['type "a@b.in" into "Mail"\ntype "a@b.in" into "Confirm email"\nclick "Next"'],
                          patch=['type "a@b.in" into "Email address"'])
    res = make(env, planner).run('do "fill in the email twice"\ndone "ok"')
    assert res["status"] == "done"
    assert env.actions == [("TYPE", "Email address", "a@b.in", False), ("TYPE", "Confirm email", "a@b.in", False),
                           ("CLICK", "Next", "", False)]


def test_a_do_patch_in_the_main_program_keeps_the_lines_after_it():
    env = FakeEnv(SPEED, "player", on_click={("player", "Settings"): "menu", ("menu", "Tempo"): "speeds"})
    planner = FakePlanner(expand=['click "Tempo"'], patch=['do "open the speed menu"'])
    res = make(env, planner).run('click "Settings"\nclick "Playback speed"\nclick "2"\ndone "speed 2"')
    assert res["status"] == "done" and [a[1] for a in env.actions] == ["Settings", "Tempo", "2"]


def test_a_stepper_is_never_a_dropdown_trigger():
    env = FakeEnv({"speeds": SPEED["speeds"][:1] + [("button", "1.15x - + 1.0 Normal 1.25 1.5 2.0 3.0", "")]},
                  "speeds")
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('select "2" from "Playback speed"\ndone "x"')
    assert env.actions == [] and res["message"] == "gave up"
    assert "stepper" in planner.calls[0][1]["error"]


# ----------------------------------------------------------------------------- ti-hovers: reveal for near / next

class HoverEnv(ActEnv):
    """/hovers: three avatars; each one's "View profile" link and caption show only while it is hovered. With an
    anchor the env hovers that card ("name: user3" -> card 3); without one, card 2."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.revealed, self.asked = [], None

    def reveal(self, text, near=""):
        self.revealed.append((text, near))
        self.url = self.title = "hover" + (near[-1] if near.startswith("name: user") else "2")
        return True

    def nearest(self, anchor, candidates):
        self.asked = (anchor, [e.label for e in candidates])
        return candidates[0] if anchor == "name: user" + self.url[-1] else None


HOVERS = {"users": [("button", "User avatar", ""), ("button", "User avatar", ""), ("button", "User avatar", "")],
          "hover2": [("button", "User avatar", ""), ("button", "User avatar", ""),
                     ("link", "View profile", "/users/2"), ("button", "User avatar", "")],
          "/users/2": [("link", "Home", "")]}


def test_click_near_reveals_the_hover_card_of_the_anchor_and_decides_again():
    env = HoverEnv(HOVERS, "users")
    res = wmake(env).run('click "View profile" near "name: user2"\ndone "profile 2"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert env.revealed == [("View profile", "name: user2")] and env.url == "/users/2"


def test_near_never_hovers_by_label_alone():
    # re-review of P2 (blocker): an env whose reveal takes no anchor hovers the FIRST card; its copy was then the only
    # one, and the browser's nearest() matched the anchor through card 2's hidden caption - user 1's profile was
    # opened as "near name: user2", a confident wrong click and a false done. Such a line now goes to the planner.
    class OldHoverEnv(ActEnv):
        revealed = []

        def reveal(self, text):
            self.revealed.append(text)
            self.url = self.title = "hover1"
            return True

        def nearest(self, anchor, candidates):
            return candidates[0]                          # (the JS second pass: the only candidate)
    pages = dict(HOVERS, hover1=[("button", "User avatar", ""), ("link", "View profile", "/users/1"),
                                 ("button", "User avatar", ""), ("button", "User avatar", "")],
                 **{"/users/1": [("link", "Home", "")]})
    env = OldHoverEnv(pages, "users")
    planner = FakePlanner(patch=['done "gave up"'])
    res = wmake(env, planner).run('click "View profile" near "name: user2"\ndone "profile 2"')
    assert env.revealed == [] and env.actions == [] and res["message"] == "gave up"
    assert "unsure" in planner.calls[0][1]["error"]


def test_a_copy_left_shown_by_an_earlier_hover_is_not_taken_for_another_anchor():
    # card 2 is still hovered (an earlier step); `near "name: user3"`: the one shown copy is user 2's, and the anchor is
    # not shown - the env is asked to hover the anchor's card, then the line decides again
    env = HoverEnv(dict(HOVERS, hover3=[("button", "User avatar", ""), ("button", "User avatar", ""),
                                        ("button", "User avatar", ""), ("link", "View profile", "/users/3")],
                        **{"/users/3": [("link", "Home", "")]}), "hover2")
    res = wmake(env).run('click "View profile" near "name: user3"\ndone "profile 3"')
    assert res["status"] == "done" and env.revealed == [("View profile", "name: user3")] and env.url == "/users/3"


def test_a_copy_left_shown_with_an_env_that_cannot_hover_by_anchor_goes_to_the_planner():
    class NoRevealEnv(ActEnv):
        def nearest(self, anchor, candidates):
            return None                                   # "name: user3" is not shown anywhere
    env = NoRevealEnv(HOVERS, "hover2")
    planner = FakePlanner(patch=['done "gave up"'])
    res = wmake(env, planner).run('click "View profile" near "name: user3"\ndone "profile 3"')
    assert env.actions == [] and res["message"] == "gave up"
    assert 'cannot find "name: user3"' in planner.calls[0][1]["error"]


def test_click_next_reveals_a_hover_menu_too():
    env = HoverEnv(HOVERS, "users")
    res = wmake(env).run('click next "View profile"\ndone "x"')
    assert res["status"] == "done" and env.revealed == [("View profile", "")] and env.url == "/users/2"


def test_the_reveal_memory_is_per_target_and_anchor():
    env = HoverEnv(HOVERS, "users")
    it = wmake(env)
    assert it._reveal("View profile", near="name: user2") is True
    env.url = "users"
    assert it._reveal("View profile", near="name: user2") is False               # tried here already
    assert it._reveal("View profile", near="name: user3") is True                # another anchor


# ----------------------------------------------------------------------------- cross/patch-history

def test_a_patch_is_told_what_already_failed_for_that_step():
    env = FakeEnv({"shop": [("link", "Home", ""), ("button", "Checkout", "")]}, "shop")
    planner = FakePlanner(patch=['click "Red lamp"\ndone "x"', 'click "Blue lamp"', 'done "gave up"'])
    res = make(env, planner).run('click "Lamp"\ndone "added"')
    assert res["message"] == "gave up"
    first, second, third = (kw for _, kw in planner.calls)
    assert "tried" not in first or not first["tried"]
    assert 'click "Lamp"' in second["tried"] and 'click "Red lamp"' not in second["tried"]
    assert third["failing"] == 'click "Blue lamp"' and 'click "Blue lamp"' not in third["tried"]
    assert 'click "Lamp"' in third["tried"] and 'click "Red lamp"' in third["tried"]
    # the nested patch line is not in the program: the original line is marked instead
    assert '-> click "Lamp"' in second["program"]
    assert any(line.startswith('FAILED click "Lamp"') for line in res["log"])


def test_the_patch_prompt_lists_the_failed_attempts(monkeypatch):
    monkeypatch.setattr(plan_run.shutil, "which", lambda name: "claude")
    p = plan_run.ClaudePlanner()
    asked = []
    monkeypatch.setattr(p, "_ask", lambda prompt: asked.append(prompt) or 'done "x"')
    p.patch(goal="g", log=[], program='-> click "Lamp"', failing='click "Red lamp"', error="unsure",
            page="Page: x", tried='- click "Lamp": DOMPilot is unsure')
    assert "Already tried for this step (all failed) - do not write these again:" in asked[0]
    assert '- click "Lamp": DOMPilot is unsure' in asked[0]
    p.patch(goal="g", log=[], program='-> click "Lamp"', failing='click "Lamp"', error="unsure", page="Page: x")
    assert "Already tried" not in asked[1]


# ----------------------------------------------------------------------------- ti-tinymce-iframe#patch-drops-value

EDITOR = {"edit": [("button", "Your content goes here.", "")],
          "focused": [("button", "Your content goes here.", ""), ("input", "Editor body", "")]}


def test_a_setup_patch_of_a_type_line_is_followed_by_the_line_itself():
    env = FakeEnv(EDITOR, "edit", on_click={("edit", "Your content goes here."): "focused"})
    planner = FakePlanner(patch=['do "select all the text in the editor body"'],
                          expand=['click "Your content goes here."'])
    it = make(env, planner)
    res = it.run('type "Hello from DOMPilot" into "Editor"\ndone "replaced"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 2
    assert env.actions == [("CLICK", "Your content goes here.", "", False),
                           ("TYPE", "Editor body", "Hello from DOMPilot", False)]
    assert 'type "Hello from DOMPilot" into "Editor"' in it.effective_program()


def test_a_setup_do_patch_inside_an_expansion_keeps_the_rest_of_the_expansion():
    # the nested-do rule (yt-playback-speed) must not drop the line a setup `do` was for, nor what follows it
    pages = {"edit": EDITOR["edit"] + [("button", "Save", "")], "focused": EDITOR["focused"] + [("button", "Save", "")]}
    env = FakeEnv(pages, "edit", on_click={("edit", "Your content goes here."): "focused"})
    planner = FakePlanner(expand=['type "Hello from DOMPilot" into "Editor"\nclick "Save"',
                                  'click "Your content goes here."'],
                          patch=['do "focus the editor"'])
    res = make(env, planner).run('do "replace the editor text"\ndone "replaced"')
    assert res["status"] == "done"
    assert env.actions == [("CLICK", "Your content goes here.", "", False),
                           ("TYPE", "Editor body", "Hello from DOMPilot", False), ("CLICK", "Save", "", False)]


def test_a_setup_patch_whose_line_still_fails_asks_the_planner_once_more():
    env = FakeEnv(EDITOR, "edit")                          # the click changes nothing
    planner = FakePlanner(patch=['click "Your content goes here."', 'done "gave up"'])
    res = make(env, planner).run('type "Hello from DOMPilot" into "Editor"\ndone "replaced"')
    assert res["message"] == "gave up" and len(planner.calls) == 2
    assert 'did not type "Hello from DOMPilot"' in planner.calls[1][1]["error"]


def test_in_a_chain_of_patches_only_the_last_failed_line_is_run_again():
    # cold tinymce run: type -> type (failed) -> setup do. The last typing attempt runs again; the older lines,
    # which already failed, are not retried one by one (each retry would cost a planner call)
    env = FakeEnv(EDITOR, "edit")
    planner = FakePlanner(patch=['type "Hello from DOMPilot" into "Box"', 'click "Your content goes here."',
                                 'click "Your content goes here."'])         # (a 4th call would raise IndexError)
    res = make(env, planner).run('type "Hello from DOMPilot" into "Editor"\ndone "replaced"')
    assert len(planner.calls) == 3 and res["status"] == "done"
    assert planner.calls[2][1]["failing"] == 'type "Hello from DOMPilot" into "Box"'
    assert 'did not type "Hello from DOMPilot"' in planner.calls[2][1]["error"]


def test_a_patch_that_types_the_value_itself_is_not_run_again():
    env = FakeEnv(EDITOR, "focused")
    planner = FakePlanner(patch=['type "Hello from DOMPilot" into "Editor body"'])
    res = make(env, planner).run('type "Hello from DOMPilot" into "Rich text"\ndone "replaced"')
    assert res["status"] == "done" and env.actions == [("TYPE", "Editor body", "Hello from DOMPilot", False)]


def test_a_patch_that_sets_the_value_with_clicks_is_not_run_again():
    # a stepper or an option clicked instead of typing: the value is in place, the line must not run again
    env = FakeEnv({"cart": [("button", "Increase quantity", ""), ("button", "Checkout", "")]}, "cart")
    planner = FakePlanner(patch=['repeat 2:\n    click "Increase quantity"'])
    res = make(env, planner).run('type "3" into "Qty"\ndone "three"')
    assert res["status"] == "done" and len(planner.calls) == 1 and len(env.actions) == 2
    env2 = FakeEnv({"p": [("button", "Speed", ""), ("button", "2", "")]}, "p")
    planner2 = FakePlanner(patch=['click "2"'])
    res2 = make(env2, planner2).run('select "2" from "Rate"\ndone "x"')
    assert res2["status"] == "done" and len(planner2.calls) == 1 and env2.actions == [("CLICK", "2", "", False)]


# ----------------------------------------------------------------------------- dq-autocomplete/parse

@pytest.mark.parametrize("line", [
    'type "Red" into the "Type multiple color names" text input box',
    'type "Red" into "Type multiple color names" input field',
    'type "Red" into the "Type multiple color names" text input field',
    'type "Red" into "Type multiple color names" text field',
])
def test_multi_word_role_suffixes_are_dropped(line):
    st = pl.parse(line)[0]
    assert (st.kind, st.args) == ("type", ["Red", "Type multiple color names"])


# ----------------------------------------------------------------------------- dq-date-picker/year-select

YEARS = [str(y) for y in range(1900, 2101)]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def cut(options):
    return " ".join(options)[:80]


def test_an_unlabelled_select_fits_a_value_among_its_options():
    assert pl.field_fits("Year", cut(YEARS), "SELECT", "2025", options=YEARS)
    assert pl.field_fits("Month", cut(MONTHS), "SELECT", "December", options=MONTHS)
    assert not pl.field_fits("Year", cut(YEARS), "SELECT", "2201", options=YEARS)
    assert not pl.field_fits("Year", cut(YEARS), "SELECT", "2025")               # no options: as before


def test_a_labelled_select_of_another_field_still_does_not_fit():
    countries = ["Afghanistan", "India", "Japan"]
    assert not pl.field_fits("Nationality", "Country of residence", "SELECT", "India", options=countries)


class YearRT(FakeRT):
    """Laya's pick for `select "2025" from "Year"`: the year select (its label is its first options)."""

    def decide(self, page, command, elements):
        r = super().decide(page, command, elements)
        el = next(e for e in elements if e.role == "select" and e.label.startswith("1900"))
        r.update(element=el, status="act", confidence=0.9, model="laya", ranking=[(el, 0.9)])
        return r


def test_select_a_year_from_an_unlabelled_year_select():
    env = StateEnv({"form": [("select", cut(MONTHS), "", "", {"options": MONTHS}),
                             ("select", cut(YEARS), "", "", {"options": YEARS})]}, "form")
    res = pl.Interpreter(YearRT(), env, FakePlanner(), "g", say=lambda *_: None, skills={}).run(
        'select "2025" from "Year"\ndone "picked"')
    assert res["status"] == "done" and env.actions == [("SELECT", cut(YEARS), "2025", False)]


# ----------------------------------------------------------------------------- re-review of P2
# (the blocker and the nested-do finding are with ti-hovers and yt-playback-speed above)

def test_check_decides_among_the_checkable_elements():
    # signup-wizard: the terms checkbox's label holds a "Terms of Service" link, which matched as well or better
    env = StateEnv({"step4": [("link", "Terms of Service", "/signup/terms"),
                              ("checkbox", "I agree to the Terms of Service and Privacy Policy", "", "",
                               {"state": "unchecked"}),
                              ("button", "Create account", "")]}, "step4")
    res = wmake(env).run('check "Terms of Service"\ndone "agreed"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert env.actions == [("CLICK", "I agree to the Terms of Service and Privacy Policy", "", False)]
    env2 = StateEnv({"p": [("link", "Beginner courses Beginner", "/x"),
                           ("checkbox", "Beginner", "", "", {"state": "unchecked"})]}, "p")
    res2 = wmake(env2).run('check "Beginner courses"\ndone "ok"')
    assert res2["status"] == "done" and env2.actions == [("CLICK", "Beginner", "", False)]


def test_a_picked_element_that_is_not_checkable_is_stored_as_a_click():
    # a custom toggle with no state: a stored `check` line failed on every replay ("not a checkbox")
    page = {"form": [("button", "I agree to the terms", ""), ("button", "Create account", "")]}
    env = FakeEnv(page, "form")
    it = make(env, FakePlanner(patch=['pick 0 "the terms toggle"']))
    res = it.run('check "Terms"\ndone "ok"')
    assert res["status"] == "done" and env.actions == [("CLICK", "I agree to the terms", "", False)]
    prog = it.effective_program()
    assert prog.splitlines()[0] == 'click "I agree to the terms"'
    env2 = FakeEnv(page, "form")
    res2 = make(env2).run(prog)                                   # (no planner replies: a call would raise)
    assert res2["status"] == "done" and env2.actions == [("CLICK", "I agree to the terms", "", False)]


def test_a_picked_checkbox_is_stored_as_a_check_line():
    env = StateEnv({"form": [("checkbox", "I agree to the terms", "", "", {"state": "unchecked"}),
                             ("button", "Create account", "")]}, "form")
    it = wmake(env, FakePlanner(patch=['pick 0 "the terms box"']))
    res = it.run('check "Consent"\ndone "ok"')
    assert res["status"] == "done" and it.effective_program().splitlines()[0] == 'check "I agree to the terms"'


def test_a_pick_described_as_check_out_still_needs_permission():
    # the verb of a check line is no part of its words - but only for check / uncheck lines, not a pick's description
    env = FakeEnv({"cart": [("button", "Continue ›", ""), ("link", "Home", "")]}, "cart")
    res = make(env, FakePlanner(patch=['pick 0 "check out now"'])).run('click "Proceed"\ndone "ok"')
    assert res["message"].startswith("needs permission") and env.actions == []


def test_a_patch_that_made_the_line_optional_is_not_run_again():
    # the planner's `if found` around the same line, and the field is not there: the step was skipped on purpose
    env = FakeEnv({"cart": [("input", "Search products", ""), ("button", "Place order", "")]}, "cart")
    planner = FakePlanner(patch=['if found "Coupon code":\n    type "SAVE10" into "Coupon code"'])
    res = make(env, planner).run('type "SAVE10" into "Coupon code"\ndone "no coupon field"')
    assert res["status"] == "done" and len(planner.calls) == 1 and env.actions == []


@pytest.mark.parametrize("line, kind, args", [
    ('check "Select" near "Karan Malhotra"', "check_near", ["Select", "Karan Malhotra"]),
    ('uncheck "Select" near "Karan Malhotra"', "uncheck_near", ["Select", "Karan Malhotra"]),
    ('check the "Select" checkbox next to "Karan Malhotra"', "check_near", ["Select", "Karan Malhotra"]),
    ('tick "Select" for "Karan Malhotra"', "check_near", ["Select", "Karan Malhotra"]),
    ('untick "Select" beside "Karan Malhotra"', "uncheck_near", ["Select", "Karan Malhotra"]),
    ('check "Select" next to Karan Malhotra', "check_near", ["Select", "Karan Malhotra"]),
])
def test_check_near_parses(line, kind, args):
    st = pl.parse(line)[0]
    assert (st.kind, st.args) == (kind, args)


def rows(a="unchecked", b="unchecked"):
    return {"admin": [("link", "Neha Sharma", "/u/1"), ("checkbox", "Select row", "", "", {"state": a}),
                      ("link", "Karan Malhotra", "/u/2"), ("checkbox", "Select row", "", "", {"state": b})]}


def test_check_near_ticks_the_copy_in_the_anchors_row():
    env = StateEnv(rows(), "admin")
    res = make(env).run('check "Select row" near "Karan Malhotra"\ndone "selected"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert [r[-1]["state"] for r in env.pages["admin"] if r[0] == "checkbox"] == ["unchecked", "checked"]
    env2 = StateEnv(rows(b="checked"), "admin")
    res2 = make(env2).run('check "Select row" near "Karan Malhotra"\ndone "selected"')
    assert res2["status"] == "done" and env2.actions == []                       # already ticked: no click
    env3 = StateEnv(rows(a="checked", b="checked"), "admin")
    res3 = make(env3).run('uncheck "Select row" near "Neha Sharma"\ndone "unselected"')
    assert res3["status"] == "done"
    assert [r[-1]["state"] for r in env3.pages["admin"] if r[0] == "checkbox"] == ["unchecked", "checked"]


def test_a_picked_copy_among_identical_checkboxes_is_stored_with_its_anchor():
    env = StateEnv(rows(), "admin")
    it = make(env, FakePlanner(patch=['pick 3 "the box in Karan\'s row"']))
    res = it.run('check "Karan"\ndone "ok"')
    assert res["status"] == "done"
    assert it.effective_program().splitlines()[0] == 'check "Select row" near "Karan Malhotra"'


def test_the_planner_is_told_about_check_near():
    assert 'check "<label>" near "<' in pl.LANGUAGE
