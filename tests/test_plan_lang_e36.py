r"""
RESEARCH E36: interpreter and planner robustness (audit: research_notes/autopilot/audit_failures.md).
Lenient parser, `do` expansions, reload after `go back`, the TYPE/SELECT field check. Fakes only.
    .venv\Scripts\python -m pytest tests\test_plan_lang_e36.py -q
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_lang as pl                                                     # noqa: E402
from test_plan_lang import SHOP, FakeEnv, FakePlanner, FakeRT, make        # noqa: E402


# ----------------------------------------------------------------------------- 1. lenient parser
# every line below is one the planner really wrote; each cost a full LLM re-call (audit x15)

@pytest.mark.parametrize("bad, fixed", [
    ('click "Add to cart" for "Sauce Labs Backpack"', 'click "Add to cart" near "Sauce Labs Backpack"'),
    ('click "Add to cart" on the "Sauce Labs Backpack" item', 'click "Add to cart" near "Sauce Labs Backpack"'),
    ('click "Add to cart" next to "Sauce Labs Bike Light"', 'click "Add to cart" near "Sauce Labs Bike Light"'),
    ('click "Login" button', 'click "Login"'),
    ('click "Login" button below the password field', 'click "Login" near "password"'),
])
def test_real_planner_lines_are_read_as_what_they_mean(bad, fixed):
    st = pl.parse(bad)[0]
    assert st.src == fixed
    assert [(s.kind, s.args) for s in pl.parse(fixed)] == [(st.kind, st.args)]


def test_if_found_with_a_near_anchor_drops_the_anchor():
    stmts = pl.parse('if found "Remove" near "Sauce Labs Bike Light":\n    done "added"\nelse:\n    report "not added"')
    assert stmts[0].kind == "if_found" and stmts[0].args == ["Remove"] and stmts[0].src == 'if found "Remove":'
    assert stmts[0].body[0].kind == "done" and stmts[0].orelse[0].kind == "report"


def test_one_line_if_with_else_is_split_into_blocks():
    # E23 4:on:0 - the planner wrote the whole check on one line
    line = ('if text "Prakash": done "Filled the text box form with name Prakash." '
            'else: report "Submitted but Prakash is not shown"')
    stmts = pl.parse('click "Submit"\n' + line)
    assert [s.kind for s in stmts] == ["click", "if_text"]
    assert stmts[1].args == ["Prakash"]
    assert stmts[1].body[0].args == ["Filled the text box form with name Prakash."]
    assert stmts[1].orelse[0].kind == "report"
    again = pl.parse(pl.to_text(stmts))                                    # what memory stores re-parses
    assert [s.kind for s in again] == ["click", "if_text"] and again[1].orelse[0].kind == "report"


def test_one_line_if_without_else_and_a_colon_inside_the_quotes():
    stmts = pl.parse('if text "Congratulations student. You successfully logged in!": done "Logged in: student"')
    assert stmts[0].args == ["Congratulations student. You successfully logged in!"]
    assert stmts[0].body[0].kind == "done" and stmts[0].body[0].args == ["Logged in: student"]


def test_if_text_or_text_is_any_of():
    prog = ('if text "Thank you for submitting" or text "submitted":\n    done "yes"\nelse:\n    done "no"')
    st = pl.parse(prog)[0]
    assert st.kind == "if_text" and st.args == ["Thank you for submitting", "submitted"]
    from test_plan_lang import TextEnv
    env = TextEnv({"p": [("link", "Home", "")]}, "p", texts={"p": "Your form was submitted."})
    assert make(env).run(prog)["message"] == "yes"
    env2 = TextEnv({"p": [("link", "Home", "")]}, "p", texts={"p": "Nothing here"})
    assert make(env2).run(prog)["message"] == "no"


def test_if_found_or_found_is_any_of():
    env = FakeEnv(SHOP, "list")
    res = make(env).run('if found "zebra" or found "Jacket":\n    done "one of them"\nelse:\n    done "none"')
    assert res["message"] == "one of them"


def test_a_few_spaces_too_many_under_a_plain_line_is_a_misalignment():
    # e19b 8:near:0: the patch reply was 'open "1"' and a done indented by 3 spaces
    stmts = pl.parse('open "1"\n   done "Logged in, added the backpack and opened the cart."')
    assert [s.kind for s in stmts] == ["open", "done"]
    stmts = pl.parse('repeat 2:\n    click "a"\n      click "b"\ndone "x"')     # inside a block too
    assert [s.kind for s in stmts[0].body] == ["click", "click"] and stmts[1].kind == "done"


@pytest.mark.parametrize("bad, fixed", [
    ('click \u201cLogin\u201d', 'click "Login"'),                              # smart quotes
    ("click 'Login'", 'click "Login"'),                                        # single quotes
    ("type 'tom' into 'Username'", 'type "tom" into "Username"'),
    ("open 'It's Only the Himalayas'", 'open "It\'s Only the Himalayas"'),     # an apostrophe inside
    ('click "Login":', 'click "Login"'),                                       # trailing colon
    ('done "ok".', 'done "ok"'),                                               # trailing full stop
    ('click on "Login"', 'click "Login"'),
    ('click on the "Login" button', 'click "Login"'),
    ('open the "Cart" link', 'open "Cart"'),
    ('Click "Login"', 'click "Login"'),
    ('type "tom" into the "Username" field', 'type "tom" into "Username"'),
    ('type "tom" into the username field', 'type "tom" into "username"'),      # unquoted field
    ('select "Option 2" from the "Dropdown" menu', 'select "Option 2" from "Dropdown"'),
    ('click "Add to cart" beside "Jacket"', 'click "Add to cart" near "Jacket"'),
    ('open "Edit" in the "Invoice 7" row', 'open "Edit" near "Invoice 7"'),
    ('click "Delete" next to Invoice 7', 'click "Delete" near "Invoice 7"'),   # unquoted anchor
    ('click "C#"', 'click "C#"'),                                              # not a comment
    ("click 'C#'", 'click "C#"'),
])
def test_obvious_forms_are_corrected(bad, fixed):
    assert pl.parse(bad)[0].src == fixed


def test_block_headers_get_their_colon():
    stmts = pl.parse('repeat 3 times\n    click next "Add to cart"\nif found "Remove"\n    done "a"\nelse\n    done "b"')
    assert [s.src for s in stmts] == ["repeat 3:", 'if found "Remove":']
    assert stmts[0].args == [3] and stmts[1].orelse[0].args == ["b"]


@pytest.mark.parametrize("bad", [
    'click "a"\n    click "b"',                # a full block step under a plain line: a lost header?
    'click Sign in',                           # nothing quoted: where does the label end?
    'click "Login" and click "Logout"',        # two statements in one
    'click "Add to cart" for the second time',  # `for` + bare words is prose, not an anchor
    'if found "A" or text "B":\n    done "x"',  # mixed checks
    "click 'He said \"hi\"'",                   # mixed quotes
    'type hello into "comments"',               # unquoted value
    'if found "x": done "a" else:',            # else with nothing after it
    'click "Login" near the top of the page and then submit it',   # a long bare anchor is prose
    'search',
    # review of E36: `near` breaks a tie toward the copy AFTER the anchor, the opposite of above
    'click "Edit" above "Invoice 8"',
    'click "Edit" above Invoice 8',
    # mixed quote styles stay unclear, also in the bare-words rules (the quotes became part of the label)
    "type \"tom\" into 'Username'",
    'click "Add to cart" next to \u2018Backpack\u2019',
    'click "Add to cart" next to \u201cBackpack\u201d',
])
def test_ambiguous_lines_are_still_rejected(bad):
    with pytest.raises(pl.PlanError):
        pl.parse(bad)


def test_an_apostrophe_in_bare_words_is_not_a_quote():
    assert pl.parse("type \"x\" into the user's name field")[0].args == ["x", "user's name"]


@pytest.mark.parametrize("line, n", [
    ('go back  # to \u201cresults\u201d', 0),        # only the comment changed: not a fix of the statement
    ("go back # it's 'fine'", 0),
    ("click 'Login'  # the main one", 1),
    ("click 'C#'", 1),
    ('click "Login"  # fine', 0),
])
def test_parse_fixes_count_only_changed_statements(line, n):
    fx = []
    pl.parse(line, fx)
    assert len(fx) == n


def test_the_run_result_lists_how_corrected_lines_were_read():
    # an MCP caller's program can be read differently from how it was written (if found ... near ...)
    env = FakeEnv(SHOP, "list", flip={"Add to cart": "Remove"})
    res = make(env).run('click "Add to cart" near "Jacket"\nif found "Remove" near "Jacket":\n    done "ok"')
    assert res["message"] == "ok"
    assert res["parse_fixes"] == [{"line": 2, "written": 'if found "Remove" near "Jacket":',
                                   "read_as": 'if found "Remove":'}]
    assert make(FakeEnv(SHOP, "list")).run('done "x"')["parse_fixes"] == []


def test_a_corrected_reply_costs_no_second_llm_call():
    env = FakeEnv(SHOP, "list")
    planner = FakePlanner(write=['click "Jacket" link\ndone "ok"'])
    res = make(env, planner).run()
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 1
    assert res["stats"]["parse_fixes"] == 1 and env.actions[0][1] == "Jacket"


# ----------------------------------------------------------------------------- 2. do expansions

CHECKED = ('click "Add to cart" near "Bike Light"\nif found "Remove":\n'
           '    done "Bike Light added"\nelse:\n    report "not added; show the page"')
BIKE = "|add the bike light to the cart"                                     # FakeEnv urls have no host


def with_skills(env, skills, planner=None):
    return pl.Interpreter(FakeRT(), env, planner or FakePlanner(), "test goal", say=lambda *_: None, skills=skills)


def test_expansion_with_a_verification_block_runs_and_its_report_is_dropped():
    # e19 2:plain:0 (x6 in the logs): rejected whole, then a patch call
    env = FakeEnv(SHOP, "list", flip={"Add to cart": "Remove"})
    it = make(env, FakePlanner(expand=[CHECKED]))
    res = it.run('do "add the Bike Light to the cart"\ndone "all done"')
    assert res["status"] == "done" and res["message"] == "all done"
    assert res["stats"]["llm_calls"] == 1 and res["stats"]["patches"] == 0 and res["stats"]["reports"] == 0
    # the check is kept whole, so a reuse where it fails is a patch too (not a silent pass)
    [stored] = it.skills.values()
    st = pl.parse(stored)
    assert [s.kind for s in st] == ["click_near", "if_found"] and st[1].orelse[0].kind == "report"
    again = with_skills(FakeEnv(SHOP, "list", flip={"Add to cart": "Remove"}), dict(it.skills))
    res = again.run('do "add the Bike Light to the cart"\ndone "all done"')
    assert res["stats"]["skill_hits"] == 1 and res["stats"]["llm_calls"] == 0 and res["message"] == "all done"


def test_an_expansion_whose_own_check_fails_is_patched_and_not_stored():
    # review of E36: dropping the else-report hid the failure - the run said done and stored the expansion
    env = FakeEnv(SHOP, "list")                                           # no flip: "Remove" never shows
    planner = FakePlanner(expand=[CHECKED], patch=['ask "the Bike Light was not added"'])
    it = make(env, planner)
    res = it.run('do "add the Bike Light to the cart"\ndone "Bike Light is in the cart"')
    assert res["status"] == "ask" and res["stats"]["patches"] == 1 and res["stats"]["reports"] == 0
    assert planner.calls[1][0] == "patch"
    assert "own check failed: not added; show the page" in planner.calls[1][1]["error"]
    assert it.skills == {}


def test_a_failed_check_after_a_patch_that_retried_still_blocks_storage():
    env = FakeEnv(SHOP, "list")
    planner = FakePlanner(expand=[CHECKED], patch=['click "Add to cart" near "Bike Light"'])
    it = make(env, planner)
    res = it.run('do "add the Bike Light to the cart"\ndone "x"')
    assert res["status"] == "done" and res["stats"]["patches"] == 1 and it.skills == {}


def test_a_reused_skill_whose_check_fails_is_patched():
    env = FakeEnv(SHOP, "list")
    planner = FakePlanner(patch=['done "gave up"'])
    it = with_skills(env, {BIKE: CHECKED}, planner)
    it.run('do "add the Bike Light to the cart"\ndone "x"')
    assert it.stats["skill_hits"] == 1 and it.stats["patches"] == 1
    assert "own check failed" in planner.calls[0][1]["error"]


def test_a_failed_check_without_llm_help_stops_the_run():
    # mcp run_program with llm_help=false: the caller is told, not given a pass
    class Off(FakePlanner):
        off = True

    it = with_skills(FakeEnv(SHOP, "list"), {BIKE: CHECKED}, Off())
    res = it.run('do "add the Bike Light to the cart"\ndone "x"')
    assert res["status"] == "stopped" and "own check failed" in res["message"]


def test_a_check_only_expansion_is_not_stored():
    # no action: it says how THIS page is, like a reply that is only `done`
    env = FakeEnv(SHOP, "list", flip={})
    env.pages["list"][1][1] = "Remove"
    it = make(env, FakePlanner(expand=['if found "Remove":\n    done "already there"\nelse:\n    report "not there"']))
    res = it.run('do "add the backpack to the cart"\ndone "x"')
    assert res["message"] == "x" and res["stats"]["patches"] == 0 and it.skills == {}


def test_expansion_report_in_a_block_is_dropped_and_empty_blocks_go():
    # a report under a check = the check failed (an internal `fail`); elsewhere it is only dropped
    body = pl.parse('click "a"\nif found "x":\n    report "look"\nrepeat 2:\n    report "look"\n'
                    'if found "y":\n    click "y"\nelse:\n    report "no y"\nreport "show me"')
    out = pl.drop_reports(body)
    assert [s.kind for s in pl.walk(out)] == ["click", "if_found", "fail", "if_found", "click", "fail"]
    assert [s.args for s in pl.walk(out) if s.kind == "fail"] == [["look"], ["no y"]]
    assert pl.to_text(out) == ('click "a"\nif found "x":\n    report "look"\n'
                               'if found "y":\n    click "y"\nelse:\n    report "no y"')     # stored as written
    assert pl.drop_reports(pl.parse(pl.to_text(out)))[1].body[0].kind == "fail"


def test_the_llm_cannot_write_the_internal_fail():
    with pytest.raises(pl.PlanError):
        pl.parse('fail "x"')


def test_expansion_is_stored_only_after_its_body_worked():
    seen_during = []

    class WatchEnv(FakeEnv):
        def act(self, result, press_enter=False):
            seen_during.append(dict(it.skills))
            super().act(result, press_enter)

    env = WatchEnv(SHOP, "shop")
    it = make(env, FakePlanner(expand=['type "tom" into "Username"\nclick "Login"']))
    res = it.run('do "log in as tom"\ndone "x"')
    assert res["status"] == "done"
    assert seen_during and not any(seen_during)                           # only staged while it ran
    assert list(it.skills.values()) == ['type "tom" into "Username"\nclick "Login"']


def test_an_expansion_that_needed_a_patch_is_not_stored():
    # audit: 6 of 7 logged skill reuses replayed a body that had failed
    env = FakeEnv(SHOP, "shop")
    planner = FakePlanner(expand=['type "tom" into "Username"\nclick "Frobnicate"'], patch=['click "Login"'])
    it = make(env, planner)
    res = it.run('do "log in as tom"\ndone "x"')
    assert res["status"] == "done" and res["stats"]["patches"] == 1
    assert it.skills == {}


def test_an_expansion_stopped_by_a_guard_is_not_stored():
    env = FakeEnv(SHOP, "list")
    it = make(env, FakePlanner(expand=['click "Place order"']))
    res = it.run('do "order everything"\ndone "x"')
    assert res["status"] == "stopped" and "permission" in res["message"]
    assert it.skills == {}


def test_an_expansion_that_only_reports_becomes_a_patch():
    env = FakeEnv(SHOP, "shop")
    planner = FakePlanner(expand=['report "show me the page first"'], patch=['done "gave up"'])
    it = make(env, planner)
    assert it.run('do "log in"\ndone "x"')["message"] == "gave up"
    assert "only a report" in planner.calls[1][1]["error"] and it.skills == {}


def test_an_already_done_reply_is_not_stored():
    # "done: already in the cart" is true on this page only; stored, every later run would skip the step
    env = FakeEnv(SHOP, "list")
    it = make(env, FakePlanner(expand=['done "the backpack is already in the cart"']))
    res = it.run('do "add the backpack to the cart"\ndone "x"')
    assert res["message"] == "x" and it.skills == {}


def test_do_and_pick_are_still_not_allowed_in_an_expansion():
    env = FakeEnv(SHOP, "shop")
    planner = FakePlanner(expand=['do "something else"'], patch=['done "gave up"'])
    res = make(env, planner).run('do "log in"\ndone "x"')
    assert res["message"] == "gave up" and "plain actions" in planner.calls[1][1]["error"]
    planner2 = FakePlanner(expand=['pick 2 "Login"'], patch=['done "gave up"'])
    assert make(FakeEnv(SHOP, "shop"), planner2).run('do "log in"\ndone "x"')["message"] == "gave up"


# ----------------------------------------------------------------------------- 3. reload after go back

LI = "ytd-video-renderer>a"
RESULTS = [("link", "Home", "home", "nav>a"), ("link", "Cat plays the piano badly", "v1", LI),
           ("link", "Kittens meet a puppy for the first time", "v2", LI),
           ("link", "Ten hours of a cat watching birds", "v3", LI)]
VIDEO = [("link", "Home", "home")]


class SpaEnv(FakeEnv):
    """YouTube after `go back`: the address is the results page again, but the list is not rendered
    until the page is loaded again (E31 task 16)."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.reloads = 0

    def back(self):
        super().back()
        self.pages["results"] = [RESULTS[0]]                               # only the nav link is back

    def reload(self):
        self.reloads += 1
        self.pages["results"] = [list(e) for e in RESULTS]


def spa_pages():
    return {"results": [list(e) for e in RESULTS], "v1": VIDEO, "v2": VIDEO, "v3": VIDEO}


def test_open_next_result_after_go_back_reloads_once_when_the_list_is_gone():
    env = SpaEnv(spa_pages(), "results")
    res = make(env).run('repeat 3:\n    open next result\n    go back\ndone "three"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert [a[1] for a in env.actions] == [r[1] for r in RESULTS[1:]]      # three different videos
    assert env.reloads == 2


def test_no_reload_when_the_previous_statement_was_not_go_back():
    env = SpaEnv({"results": [RESULTS[0]]}, "results")
    planner = FakePlanner(patch=['done "no results"'])
    res = make(env, planner).run('open next result\ndone "x"')
    assert res["message"] == "no results" and env.reloads == 0


def test_reload_is_tried_once_then_the_line_fails():
    class StillEmpty(SpaEnv):
        def reload(self):
            self.reloads += 1                                              # list never comes back

    env = StillEmpty(spa_pages(), "results")
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('repeat 2:\n    open next result\n    go back\ndone "x"')
    assert res["message"] == "gave up" and env.reloads == 1
    assert "no result list" in planner.calls[0][1]["error"]


def test_envs_without_reload_fail_as_before():
    env = FakeEnv(spa_pages(), "results")
    env.back = lambda: (FakeEnv.back(env), env.pages.__setitem__("results", [RESULTS[0]]))
    planner = FakePlanner(patch=['done "gave up"'])
    res = make(env, planner).run('repeat 2:\n    open next result\n    go back\ndone "x"')
    assert res["message"] == "gave up" and len(env.actions) == 1


# ----------------------------------------------------------------------------- 4. TYPE / SELECT field check

class SureRT(FakeRT):
    """Laya's failure mode (audit x12): a confident pick of the WRONG field when the asked one is absent."""

    def __init__(self, label, model="laya"):
        self.label, self.model = label, model

    def decide(self, page, command, elements):
        r = super().decide(page, command, elements)
        el = next(e for e in elements if e.label == self.label)
        r.update(element=el, status="act", confidence=0.97, model=self.model, ranking=[(el, 0.97)])
        return r


FORM = {"f": [("input", "Search This Site", ""), ("input", "Username", ""), ("input", "q", ""),
              ("input", "Telephone:", ""), ("input", "Email", ""), ("input", "Customer name:", ""),
              ("input", "Full Name", ""), ("input", "Password", ""), ("input", "search_query", ""),
              ("select", "Please select an option Option 1 Option 2", ""),
              # labels from <label for> in bench/local/apps
              ("input", "Address", ""), ("input", "Name", ""), ("input", "Your name", ""), ("input", "PIN code", ""),
              ("input", "Mobile number", ""), ("input", "Filter cards", ""), ("select", "State", "")]}


def run_on(label, program, model="laya"):
    env = FakeEnv(FORM, "f")
    planner = FakePlanner(patch=['done "patched"'])
    it = pl.Interpreter(SureRT(label, model), env, planner, "goal", say=lambda *_: None, skills={})
    return it.run(program + '\ndone "acted"'), env, planner


@pytest.mark.parametrize("program, label", [
    ('type "Password123" into "Password"', "Search This Site"),
    ('type "9876543210" into "telephone number"', "q"),
    ('type "Lucknow" into "current address"', "Password"),
    ('search "decorators"', "Username"),
    ('search "cheap flights to goa"', "Full Name"),
    ('type "standard_user" into "username"', "Customer name:"),
    ('type "Prakash" into "full name"', "Username"),
    ('type "prakash@example.com" into "email"', "Full Name"),
    ('type "hello world" into "comments"', "Customer name:"),
    ('type "a@b.c" into "email address"', "Address"),                        # "address" alone is not enough
    ('type "tom" into "user name"', "Name"),
])
def test_a_confident_pick_of_another_field_is_refused(program, label):
    # the absent-field probes from laya_gates.jsonl that typed into a wrong field
    res, env, planner = run_on(label, program)
    assert env.actions == [] and res["message"] == "patched"
    assert "does not look like" in planner.calls[0][1]["error"]


@pytest.mark.parametrize("program, label", [
    ('type "a@b.c" into "e-mail"', "Email"),                                  # synonyms
    ('type "tom" into "user name"', "Username"),
    ('type "tom" into "Login"', "Username"),
    ('type "pw" into "pass"', "Password"),
    ('search "cats"', "q"),
    ('search "cats"', "search_query"),
    ('search "cats"', "Search This Site"),
    ('type "9876543210" into "phone"', "Telephone:"),                          # a 4+ letter part
    ('type "Prakash Chaurasia" into "customer name"', "Customer name:"),
    ('select "Option 2" from "dropdown"', "Please select an option Option 1 Option 2"),  # option is listed
    ('type "x" into "the field"', "Username"),                                 # nothing to check
    ('type "12 MG Road" into "street address"', "Address"),                   # label = the field's own words
    ('type "Prakash" into "full name"', "Your name"),
    ('type "226001" into "pincode"', "PIN code"),
    ('type "9876543210" into "phone number"', "Mobile number"),
    ('search "login bug"', "Filter cards"),
    ('select "Uttar Pradesh" from "dropdown"', "State"),                        # <label for>, no options in it
])
def test_a_pick_that_fits_the_field_acts(program, label):
    res, env, _ = run_on(label, program)
    assert res["message"] == "acted" and env.actions[0][1] == label


PAROL, IMYA = "\u043f\u0430\u0440\u043e\u043b\u044c", "\u0418\u043c\u044f"     # Russian "password", "name"


@pytest.mark.parametrize("field, label, fits", [
    # review of E36: right fields that were refused (each refusal is a patch call)
    ("pincode", "Enter delivery PIN code", True),        # bench shop #pin: its placeholder is its label
    ("delivery pincode", "PIN code", True),
    ("phone number", "Contact number", True),
    ("pin code", "Code", True),
    ("description", "Describe your issue", True),        # the same stem
    (PAROL, PAROL.capitalize(), True),                   # non-ASCII words are words too
    # ... and wrong ones that must stay refused
    ("username", "Login password", False),               # a synonym, but the label names another field
    ("phone", "Contact email", False),
    ("contact email", "Mobile number", False),
    ("contact number", "Card number", False),
    (PAROL, IMYA, False),                                # was "nothing to check" (no ASCII word in the field)
    ("pin code", "Enter coupon code", False),            # a shared weak word next to another field's word
    ("phone number", "Card number", False),
    ("phone number", "Order number", False),
    ("email address", "Address", False),
    ("user name", "Name", False),
    ("password", PAROL.capitalize(), False),             # nothing to compare: refused, the patch shows the list
    ("password", "", False),
    ("comments", "Commercial invoice", False),           # a common start shorter than a stem
])
def test_field_fits_review_cases(field, label, fits):
    assert pl.field_fits(field, label) is fits


def test_a_vague_select_is_left_to_the_browser():
    # "dropdown" names no field; picking another dropdown is caught when its options lack the value
    # (Runtime.act: select_option fails -> StepFailed), so the word check does not guess
    assert pl.field_fits("dropdown", "Please select an option Option 1 Option 2", "SELECT", "Drop Down Item 3")


def test_exact_label_decisions_are_not_checked_again():
    res, env, _ = run_on("Username", 'type "tom" into "Your account"', model="exact")
    assert res["message"] == "acted"


# the TYPE / SELECT lines of the 16 practice tasks (compare_modes_e34_exact_memory.json) must still act
@pytest.mark.parametrize("op, field, label, value", [
    ("TYPE", "Username", "Username", "tomsmith"), ("TYPE", "Password", "Password", "x"),
    ("TYPE", "password", "password", "admin"), ("TYPE", "Full Name", "Full Name", "Prakash"),
    ("TYPE", "name@example.com", "name@example.com", "prakash@example.com"),
    ("TYPE", "Current Address", "Current Address", "Lucknow"), ("TYPE", "comments", "comments", "hello world"),
    ("SELECT", "Please select an option", "Please select an option Option 1 Option 2", "Option 2"),
    ("SELECT", "Drop Down", "Drop Down Item 1 Drop Down Item 2 Drop Down Item 3", "Drop Down Item 3"),
    ("SELECT", "Drop Down Item 1", "Drop Down Item 1 Drop Down Item 2 Drop Down Item 3", "Drop Down Item 3"),
    ("TYPE", "search", "Search This Site", "decorators"), ("TYPE", "search", "Search", "cat videos"),
])
def test_practice_task_fields_still_fit(op, field, label, value):
    assert pl.field_fits(field, label, op, value)
