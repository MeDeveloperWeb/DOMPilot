r"""
Unit tests for the plan language (parser + interpreter), with fake browser / DOMPilot / LLM.
    .venv\Scripts\python -m pytest tests -q
"""

import math
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
import plan_lang as pl                                                     # noqa: E402
from extractor import Element                                             # noqa: E402


# ----------------------------------------------------------------------------- fakes

class FakeEnv:
    """Pages = url -> list of (role, label, href). `on_click` maps (url, label) -> new url,
    `flip` maps a label to what it becomes after a click (Add to cart -> Remove)."""

    def __init__(self, pages, start, on_click=None, flip=None):
        self.pages = {u: [list(e) for e in els] for u, els in pages.items()}
        self.url, self.title = start, start
        self.on_click, self.flip = on_click or {}, flip or {}
        self.actions, self.history = [], []

    def observe(self):
        return [Element(index=i, role=row[0], label=row[1], selector="", href=row[2],
                        path=row[3] if len(row) > 3 else "")
                for i, row in enumerate(self.pages[self.url])]

    def act(self, result, press_enter=False):
        el = result["element"]
        self.actions.append((result["op"], el.label, result["value"], press_enter))
        row = self.pages[self.url][el.index]
        if result["op"] == "CLICK":
            if row[1] in self.flip:
                row[1] = self.flip[row[1]]
            target = self.on_click.get((self.url, el.label)) or (el.href if el.href else None)
            if target:
                self.history.append(self.url)
                self.url = self.title = target

    def back(self):
        self.url = self.title = self.history.pop()


class FakeRT:
    """Scores elements by word overlap with the command; confident = clear winner.
    Raw score = 3 per shared word (stands in for the cross-encoder logit)."""
    tau = 0.6
    act_logit = 0.0
    found_logit = 2.0

    def calibrated(self, p):
        return p

    def decide(self, page, command, elements):
        q = set(re.findall(r"[a-z0-9]+", command.lower())) - {"click", "open", "type", "into", "the", "select", "from", "search", "box"}
        scores = [len(q & set(re.findall(r"[a-z0-9]+", e.label.lower()))) * 3.0 for e in elements]
        top = max(scores)
        ex = [math.exp(s - top) for s in scores]
        probs = [x / sum(ex) for x in ex]
        order = sorted(range(len(elements)), key=lambda i: (-probs[i], i))
        best = order[0]
        conf = probs[best]
        r = {"element": elements[best], "op": "CLICK", "value": "", "confidence": conf, "model_ms": 1,
             "ranking": [(elements[i], probs[i]) for i in order], "p_op": 1.0, "top": [], "top_logit": top}
        r["status"] = "act" if conf >= self.tau else "defer"
        r["reason"] = "not sure enough"
        return r


class FakePlanner:
    def __init__(self, **replies):
        self.replies = {k: list(v) for k, v in replies.items()}
        self.calls = []

    def _next(self, kind, **kw):
        self.calls.append((kind, kw))
        return self.replies[kind].pop(0)

    def write(self, **kw): return self._next("write", **kw)
    def patch(self, **kw): return self._next("patch", **kw)
    def report(self, **kw): return self._next("report", **kw)
    def expand(self, **kw): return self._next("expand", **kw)


def make(env, planner=None, **kw):
    return pl.Interpreter(FakeRT(), env, planner or FakePlanner(), "test goal", say=lambda *_: None,
                          skills={}, **kw)


SHOP = {
    "shop": [("input", "Username", ""), ("input", "Password", ""), ("button", "Login", "")],
    "list": [("link", "Backpack", ""), ("button", "Add to cart", ""), ("link", "Bike Light", ""),
             ("button", "Add to cart", ""), ("link", "Jacket", ""), ("button", "Add to cart", ""),
             ("button", "Place order", "")],
}


# ----------------------------------------------------------------------------- parser

def test_parse_blocks_comments_and_roundtrip():
    prog = '''
# open three books
open "Poetry"            # category
repeat 3:
    open next "book title"
    go back
if found "Next page":
    click "Next page"
else:
    report "no next page, \\"stuck\\""
done "ok"
'''
    stmts = pl.parse(prog)
    assert [s.kind for s in stmts] == ["open", "repeat", "if_found", "done"]
    assert [s.kind for s in stmts[1].body] == ["open_next", "back"]
    assert stmts[2].orelse[0].args == ['no next page, "stuck"']
    again = pl.parse(pl.to_text(stmts))
    assert [s.kind for s in again] == [s.kind for s in stmts]


@pytest.mark.parametrize("bad", [
    'click Sign in',                       # no quotes
    'import os',                           # not our language
    'else:\n    click "x"',                # else without if
    'repeat 0:\n    click "x"',            # out of range
    'repeat 21:\n    click "x"',
    'repeat 2:',                           # missing block
    'click "a"\n    click "b"',            # stray indentation
    'exec "rm -rf /"',
])
def test_parse_rejects(bad):
    with pytest.raises(pl.PlanError):
        pl.parse(bad)


# ----------------------------------------------------------------------------- interpreter

def test_simple_program_runs_and_finishes():
    env = FakeEnv(SHOP, "shop", on_click={("shop", "Login"): "list"})
    res = make(env).run('type "tom" into "Username"\ntype "pw" into "Password"\nclick "Login"\ndone "in"')
    assert res["status"] == "done" and res["message"] == "in"
    assert env.actions == [("TYPE", "Username", "tom", False), ("TYPE", "Password", "pw", False),
                           ("CLICK", "Login", "", False)]
    assert res["stats"]["llm_calls"] == 0 and res["stats"]["fast"] == 3


def test_click_next_walks_identical_buttons_even_as_they_change():
    env = FakeEnv(SHOP, "list", flip={"Add to cart": "Remove"})
    res = make(env).run('repeat 3:\n    click next "Add to cart"\ndone "3 added"')
    assert res["status"] == "done"
    labels = [row[1] for row in env.pages["list"]]
    assert labels.count("Remove") == 3                    # three different products, none twice


def test_open_next_walks_the_list_of_the_named_item():
    li = "ol>li>article>h3>a"
    pages = {"results": [("link", "Home", "home", "nav>a"), ("link", "Pancakes", "r1", li),
                         ("link", "Poha", "r2", li), ("link", "Upma", "r3", li)],
             "r1": [("link", "Home", "")], "r2": [("link", "Home", "")], "r3": [("link", "Home", "")]}
    env = FakeEnv(pages, "results")
    # the LLM names one item; "next" walks the items of the same list, in page order
    res = make(env).run('repeat 3:\n    open next "Poha"\n    go back\ndone "three"')
    assert res["status"] == "done"
    assert [a[1] for a in env.actions] == ["Pancakes", "Poha", "Upma"]


def test_open_next_with_a_vague_description_asks_the_llm():
    li = "ol>li>article>h3>a"
    pages = {"results": [("link", "Books", "b", "aside>a"), ("link", "Pancakes", "r1", li),
                         ("link", "Poha", "r2", li)],
             "r1": [("link", "Home", "")]}
    env = FakeEnv(pages, "results")
    planner = FakePlanner(patch=['open next "Pancakes"'])
    res = make(env, planner).run('open next "recipe title"\ndone "x"')
    assert res["status"] == "done" and env.actions[0][1] == "Pancakes" and len(planner.calls) == 1


def test_click_next_by_structure_never_reclicks_a_flipped_button():
    card = "div.item>button"
    shop = {"list": [("link", "Backpack", "p1", "div.item>a"), ("button", "Add to cart", "", card),
                     ("link", "Bike Light", "p2", "div.item>a"), ("button", "Add to cart", "", card),
                     ("link", "Jacket", "p3", "div.item>a"), ("button", "Add to cart", "", card)]}
    env = FakeEnv(shop, "list", flip={"Add to cart": "Remove"})
    it = make(env)
    res = it.run('repeat 3:\n    click next "Add to cart"\ndone "x"')
    assert res["status"] == "done"
    assert [row[1] for row in env.pages["list"]].count("Remove") == 3
    n = len(env.actions)
    # nothing left to add: must not click a "Remove"; it becomes a question for the LLM
    planner = FakePlanner(patch=['done "all added"'])
    res2 = make(env, planner).run('click next "Add to cart"\ndone "x"')
    assert len(env.actions) == n and res2["message"] == "all added" and len(planner.calls) == 1


def test_exception_patch_with_pick_inherits_op_and_value():
    env = FakeEnv(SHOP, "shop")
    planner = FakePlanner(patch=['pick 1 "the password field"'])
    res = make(env, planner).run('type "pw" into "secret thing"\ndone "x"')
    assert res["status"] == "done"
    assert env.actions == [("TYPE", "Password", "pw", False)]
    assert res["stats"]["slow"] == 1 and res["stats"]["patches"] == 1
    assert planner.calls[0][1]["failing"] == 'type "pw" into "secret thing"'


def test_pick_means_the_element_the_planner_was_shown_even_if_the_page_changed():
    # E31: pages change while the planner thinks, and the env re-reads them; "pick 1" must still be
    # the element numbered 1 in the list the planner saw (Password), not whatever is number 1 now
    env = FakeEnv(SHOP, "shop")

    class ShiftingPlanner(FakePlanner):
        def patch(self, **kw):
            env.pages["shop"].insert(0, ("link", "Cookie banner", ""))      # numbers shift by one
            return super().patch(**kw)

    res = make(env, ShiftingPlanner(patch=['pick 1 "the password field"'])).run(
        'type "pw" into "secret thing"\ndone "x"')
    assert res["status"] == "done"
    assert env.actions == [("TYPE", "Password", "pw", False)]


def test_done_inside_a_do_expansion_ends_only_the_sub_goal():
    # E32: a patch turned a line into do "...", its expansion said done "Red Lamp is listed" -> that
    # ended the WHOLE task before the cart and checkout steps; it must only end the sub-goal
    env = FakeEnv(SHOP, "shop")
    planner = FakePlanner(expand=['if found "Login":\n    done "the login button is there"'])
    res = make(env, planner).run('do "check the login button"\ntype "u1" into "Username"\ndone "all done"')
    assert res["status"] == "done" and res["message"] == "all done"
    assert env.actions == [("TYPE", "Username", "u1", False)]


def test_near_anchor_that_is_plain_text_asks_the_env():
    # E32: product names are often plain text, not elements; the env finds the text on the page
    page = [("button", "Add to cart", ""), ("button", "Add to cart", ""), ("button", "Add to cart", "")]

    class TextEnv(FakeEnv):
        clicked = None

        def nearest(self, anchor, candidates):
            self.asked = (anchor, [e.index for e in candidates])
            return candidates[1] if anchor == "Red Lamp" else None

        def act(self, result, press_enter=False):
            self.clicked = result["element"].index
            super().act(result, press_enter)

    env = TextEnv({"shop": page}, "shop")
    res = make(env).run('click "Add to cart" near "Red Lamp"\ndone "x"')
    assert res["status"] == "done" and env.asked == ("Red Lamp", [0, 1, 2]) and env.clicked == 1

    env2 = TextEnv({"shop": page}, "shop")                 # text not on the page either -> the line fails
    planner = FakePlanner(patch=['done "gave up"'])
    make(env2, planner).run('click "Add to cart" near "Teapot"\ndone "x"')
    assert env2.clicked is None and 'cannot find "Teapot"' in planner.calls[0][1]["error"]


def test_llm_help_off_stops_at_the_failed_line_and_says_why():
    # mcp_server run_program(llm_help=False): the calling agent wrote the program and fixes it itself
    env = FakeEnv(SHOP, "shop")

    class Off:
        off = True

    res = make(env, Off()).run('type "standard_user" into "Username"\nclick "Frobnicate"\ndone "x"')
    assert res["status"] == "stopped"
    assert 'click "Frobnicate"' in res["message"] and "LLM help is off" in res["message"]
    assert res["stats"]["llm_calls"] == 0
    assert env.actions == [("TYPE", "Username", "standard_user", False)]


def test_plain_patch_is_kept_for_later_loop_rounds():
    env = FakeEnv(SHOP, "list", flip={"Add to cart": "Remove"})
    planner = FakePlanner(patch=['click next "Add to cart"'])
    res = make(env, planner).run('repeat 3:\n    click next "buy button"\ndone "x"')
    assert res["status"] == "done"
    assert len(planner.calls) == 1                         # patched once, reused twice
    assert [row[1] for row in env.pages["list"]].count("Remove") == 3


def test_report_lines_run_next_then_program_continues():
    env = FakeEnv(SHOP, "shop", on_click={("shop", "Login"): "list"})
    planner = FakePlanner(report=['click next "Add to cart"'])
    res = make(env, planner).run('click "Login"\nreport "what now"\ndone "after report"')
    assert res["status"] == "done" and res["message"] == "after report"
    assert [a[1] for a in env.actions] == ["Login", "Add to cart"]


def test_do_expansion_is_remembered():
    env = FakeEnv(SHOP, "shop", on_click={("shop", "Login"): "shop"})
    planner = FakePlanner(expand=['type "tom" into "Username"\nclick "Login"'])
    it = make(env, planner)
    res = it.run('repeat 2:\n    do "log in as tom"\ndone "x"')
    assert res["status"] == "done"
    assert res["stats"]["expansions"] == 1 and res["stats"]["skill_hits"] == 1
    assert len(env.actions) == 4 and len(planner.calls) == 1


def test_action_and_llm_budgets_stop_the_run():
    env = FakeEnv(SHOP, "list", flip={"Add to cart": "Remove"})
    res = make(env, max_actions=2).run('repeat 3:\n    click next "Add to cart"\ndone "x"')
    assert res["status"] == "stopped" and "action budget" in res["message"]
    env2 = FakeEnv(SHOP, "shop")
    res2 = make(env2, FakePlanner(patch=['click "nothing here"'] * 5), max_llm=2).run('click "zzz"\ndone "x"')
    assert res2["status"] == "stopped" and "budget" in res2["message"]


def test_irreversible_needs_permission():
    env = FakeEnv(SHOP, "list")
    res = make(env).run('click "Place order"\ndone "x"')
    assert res["status"] == "stopped" and "permission" in res["message"] and env.actions == []
    env2 = FakeEnv(SHOP, "list")
    res2 = make(env2, allow_irreversible=True).run('click "Place order"\ndone "x"')
    assert res2["status"] == "done" and env2.actions[0][1] == "Place order"


def test_if_found_branches():
    env = FakeEnv(SHOP, "list")
    res = make(env).run('if found "Jacket":\n    click "Jacket"\nelse:\n    done "no jacket"\ndone "clicked"')
    assert res["message"] == "clicked"
    env2 = FakeEnv(SHOP, "list")
    res2 = make(env2).run('if found "zebra":\n    click "zebra"\nelse:\n    done "no zebra"\ndone "x"')
    assert res2["message"] == "no zebra" and env2.actions == []


def test_llm_writes_program_and_bad_output_is_retried_once():
    env = FakeEnv(SHOP, "list")
    planner = FakePlanner(write=["this is not a program", 'click "Jacket"\ndone "ok"'])
    res = make(env, planner).run()
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 2
    planner2 = FakePlanner(write=["nope", "still nope"])
    res2 = make(FakeEnv(SHOP, "list"), planner2).run()
    assert res2["status"] == "stopped" and "invalid program" in res2["message"]


def test_click_near_picks_the_copy_next_to_the_anchor():
    shop = {"list": [("link", "Backpack", "p1"), ("button", "Add to cart", ""),
                     ("link", "Bike Light", "p2"), ("button", "Add to cart", ""),
                     ("link", "Jacket", "p3"), ("button", "Add to cart", "")]}
    env = FakeEnv(shop, "list", flip={"Add to cart": "Remove"})
    res = make(env).run('click "Add to cart" near "Bike Light"\ndone "x"')
    assert res["status"] == "done"
    assert [row[1] for row in env.pages["list"]] == ["Backpack", "Add to cart", "Bike Light", "Remove",
                                                    "Jacket", "Add to cart"]


def test_click_near_with_missing_anchor_asks_the_llm():
    shop = {"list": [("link", "Backpack", "p1"), ("button", "Add to cart", ""),
                     ("link", "Jacket", "p3"), ("button", "Add to cart", "")]}
    env = FakeEnv(shop, "list")
    planner = FakePlanner(patch=['done "no bike light here"'])
    res = make(env, planner).run('click "Add to cart" near "Bike Light"\ndone "x"')
    assert res["message"] == "no bike light here" and env.actions == []


def test_parse_near():
    st = pl.parse('click "Add to cart" near "Sauce Labs Bike Light"')[0]
    assert st.kind == "click_near" and st.args == ["Add to cart", "Sauce Labs Bike Light"]


def test_digit_labels_stay_text_and_numbers_only_where_grammar_says():
    stmts = pl.parse('click "1"\nrepeat 2:\n    click "2024"\npick 7 "the 3rd item"')
    assert stmts[0].args == ["1"] and stmts[1].args == [2] and stmts[1].body[0].args == ["2024"]
    assert stmts[2].args == [7, "the 3rd item"]
    env = FakeEnv({"p": [("link", "1", "cart"), ("link", "Home", "")], "cart": [("link", "Home", "")]}, "p")
    res = make(env).run('click "1"\ndone "x"')            # crashed before (RESEARCH E19)
    assert res["status"] == "done" and env.actions[0][1] == "1"


def test_open_next_result_walks_the_main_list_without_a_name():
    t, c = "ol>li>article>h3>a", "aside>ul>li>a"
    pages = {"cat": [("link", "Travel", "c1", c), ("link", "Poetry", "c2", c), ("link", "Mystery", "c3", c),
                     ("link", "Fiction", "c4", c),
                     ("link", "A Light in the Attic", "b1", t), ("link", "The Black Maria", "b2", t),
                     ("link", "Shakespeare's Sonnets and Other Poems", "b3", t)],
             "b1": [("link", "Home", "")], "b2": [("link", "Home", "")], "b3": [("link", "Home", "")]}
    env = FakeEnv(pages, "cat")
    res = make(env).run('repeat 2:\n    open next result\n    go back\ndone "two"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert [a[1] for a in env.actions] == ["A Light in the Attic", "The Black Maria"]


def test_open_next_result_without_a_result_list_asks_the_llm():
    env = FakeEnv({"p": [("link", "Home", "h", "nav>a"), ("link", "About", "a", "nav>a"), ("link", "Docs", "d", "nav>a")]}, "p")
    planner = FakePlanner(patch=['done "no results here"'])
    res = make(env, planner).run("open next result\ndone \"x\"")
    assert res["message"] == "no results here" and env.actions == []


class TextEnv(FakeEnv):
    def __init__(self, *a, texts=None, **k):
        super().__init__(*a, **k)
        self.texts = texts or {}

    def text(self):
        return self.texts.get(self.url, "")


def test_if_text_checks_visible_words_without_any_model():
    env = TextEnv({"form": [("button", "Submit", "")], "done": [("link", "Home", "")]}, "form",
                  on_click={("form", "Submit"): "done"}, texts={"done": "Thank you!\n  Name:   Prakash  "})
    prog = 'click "Submit"\nif text "name: prakash":\n    done "verified"\nelse:\n    report "not shown"'
    res = make(env).run(prog)
    assert res["message"] == "verified" and res["stats"]["llm_calls"] == 0


def test_if_text_else_branch_and_parse():
    env = TextEnv({"p": [("link", "Home", "")]}, "p", texts={"p": "nothing here"})
    res = make(env).run('if text "order confirmed":\n    done "yes"\nelse:\n    done "no"')
    assert res["message"] == "no"
    assert pl.parse('if text "x":\n    done "a"\nelse:\n    done "b"')[0].kind == "if_text"


def test_same_submit_twice_on_one_page_is_stopped():
    env = FakeEnv({"form": [("input", "Comments", ""), ("button", "Submit", "")]}, "form")
    res = make(env).run('click "Submit"\nclick "Submit"\ndone "x"')
    assert res["status"] == "stopped" and "second time" in res["message"]
    assert [a[1] for a in env.actions] == ["Submit"]                  # pressed once only


def test_ask_stops_and_tells_the_user():
    env = FakeEnv({"p": [("link", "Sign in", "s")]}, "p")
    res = make(env).run('if found "Sign in":\n    ask "Please sign in to YouTube, then run again"\ndone "x"')
    assert res["status"] == "ask" and "sign in" in res["message"].lower() and env.actions == []


def test_planner_loop_without_actions_is_stopped_as_stuck():
    env = FakeEnv({"p": [("link", "Home", "h")]}, "p")
    planner = FakePlanner(report=['report "show me again"'] * 10)
    res = make(env, planner, max_llm=12).run('report "look"\ndone "x"')
    assert res["status"] == "stopped" and "stuck" in res["message"] and res["stats"]["llm_calls"] == 4


def test_create_buttons_only_once_per_run_even_on_different_pages():
    pages = {"v1": [("button", "New playlist", ""), ("link", "next", "v2")],
             "v2": [("button", "New playlist", ""), ("link", "Home", "")]}
    env = FakeEnv(pages, "v1", on_click={("v1", "next"): "v2"})
    res = make(env).run('click "New playlist"\nclick "next"\nclick "New playlist"\ndone "x"')
    assert res["status"] == "stopped" and "already created" in res["message"]
    assert [a[1] for a in env.actions] == ["New playlist", "next"]


# ----------------------------------------------------------------------------- site memory (E33)

def test_effective_program_has_the_patch_and_pick_becomes_a_plain_line(tmp_path):
    import memory as mem
    env = FakeEnv(SHOP, "list")
    planner = FakePlanner(patch=['pick 3 "the second Add to cart"'])
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    it = pl.Interpreter(FakeRT(), env, planner, "add the bike light to the cart", say=lambda *_: None, memory=m)
    res = it.run('click "Basket thing"\ndone "added"')
    assert res["status"] == "done" and env.actions == [("CLICK", "Add to cart", "", False)]
    assert res["program"] == 'click "Add to cart" near "Bike Light"\ndone "added"'
    it.learn(ok=True)
    assert m.recall("add the bike light to the cart")[0] == res["program"]


def test_recalled_program_runs_without_the_planner_and_decisions_skip_the_model(tmp_path):
    import memory as mem
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    env = FakeEnv(SHOP, "shop")
    it = pl.Interpreter(FakeRT(), env, FakePlanner(write=['type "u" into "Username"\nclick "Login"\ndone "in"']),
                        "log in as u", say=lambda *_: None, memory=m)
    it.run()
    it.learn(ok=True)
    prog, item = m.recall("log in as u")

    class CountingRT(FakeRT):
        calls = 0

        def decide(self, page, command, elements):
            CountingRT.calls += 1
            return super().decide(page, command, elements)

    env2 = FakeEnv(SHOP, "shop")
    it2 = pl.Interpreter(CountingRT(), env2, FakePlanner(), "log in as u", say=lambda *_: None, memory=m)
    res = it2.run(prog)
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert res["stats"]["memory_hits"] == 2 and CountingRT.calls == 0      # both lines from verified decisions
    assert env2.actions == [("TYPE", "Username", "u", False), ("CLICK", "Login", "", False)]


def test_a_run_with_its_own_skills_dict_does_not_touch_the_skills_file(tmp_path, monkeypatch):
    monkeypatch.setattr(pl, "SKILLS_FILE", tmp_path / "skills.json")
    make(FakeEnv(SHOP, "shop")).run('done "x"')                              # make() passes skills={}
    assert not (tmp_path / "skills.json").exists()


def test_verified_runs_become_training_examples_with_secrets_masked(tmp_path):
    import json
    import memory as mem
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    prog = 'type "u1" into "Username"\ntype "hunter2" into "Password"\nclick "Login"\ndone "in"'
    it = pl.Interpreter(FakeRT(), FakeEnv(SHOP, "shop"), FakePlanner(), "log in", say=lambda *_: None, memory=m)
    it.run(prog)
    it.learn(ok=True)
    rows = [json.loads(x) for x in (tmp_path / "_training.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["elements"][r["target"]][1] for r in rows] == ["Username", "Password", "Login"]
    assert all("hunter2" not in json.dumps(r) for r in rows) and rows[0]["host"] == "shop.test"
    it2 = pl.Interpreter(FakeRT(), FakeEnv(SHOP, "shop"), FakePlanner(), "log in", say=lambda *_: None, memory=m)
    it2.run(prog)
    it2.learn(ok=False)                                                      # failed runs teach nothing
    assert len((tmp_path / "_training.jsonl").read_text(encoding="utf-8").splitlines()) == 3


# ----------------------------------------------------------------------------- bench findings (E37)

class ActEnv(FakeEnv):
    """FakeEnv whose TYPE actions can change the page (an autocomplete showing suggestions) and whose
    elements can be inside a dialog, and with optional visible text."""

    def __init__(self, *a, on_type=None, dialog=(), modal=None, text="", **kw):
        super().__init__(*a, **kw)
        self.on_type, self.dialog_labels, self._text = on_type or {}, set(dialog), text
        # E39: labels inside a MODAL dialog; None = the collector gave no modal flag (any dialog counts as on top)
        self.modal_labels = None if modal is None else set(modal)

    def observe(self):
        els = super().observe()
        for e in els:
            e.dialog = e.label in self.dialog_labels
            e.modal = None if self.modal_labels is None else e.label in self.modal_labels
        return els

    def act(self, result, press_enter=False):
        super().act(result, press_enter)
        target = self.on_type.get((self.url, result["element"].label)) if result["op"] == "TYPE" else None
        if target:
            self.url = self.title = target


def test_select_on_a_div_dropdown_opens_it_and_clicks_the_option():
    pages = {"shop": [("link", "Footwear", ""), ("input", "Sort by: Featured ▾", "")],
             "open": [("link", "Footwear", ""), ("input", "Sort by: Featured ▾", ""), ("button", "Featured", ""),
                      ("button", "Price: Low to High", ""), ("button", "Price: High to Low", "")]}
    env = ActEnv(pages, "shop", on_click={("shop", "Sort by: Featured ▾"): "open"})
    res = make(env).run('select "Price: High to Low" from "Sort by"\ndone "sorted"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert env.actions == [("CLICK", "Sort by: Featured ▾", "", False), ("CLICK", "Price: High to Low", "", False)]


def test_select_on_an_autocomplete_types_then_clicks_the_suggestion():
    pages = {"form": [("input", "Country", ""), ("button", "Continue", "")],
             "sugg": [("input", "Country", ""), ("button", "India", ""), ("button", "Indonesia", ""), ("button", "Continue", "")]}
    env = ActEnv(pages, "form", on_type={("form", "Country"): "sugg"})
    res = make(env).run('select "India" from "Country"\ndone "ok"')
    assert res["status"] == "done"
    assert env.actions == [("CLICK", "Country", "", False), ("TYPE", "Country", "India", False), ("CLICK", "India", "", False)]


LOAD_MORE = {"p1": [("button", "Load more", ""), ("button", "Other", "")],
             "p2": [("button", "Load more", ""), ("button", "Other", "")],
             "p3": [("button", "Add to cart", ""), ("button", "Other", "")]}
LOAD_PROG = ('repeat 3:\n    if found "Milton Flask":\n        click "Add to cart"\n        done "added"\n'
             '    else:\n        click "Load more"\ndone "x"')


def test_a_loop_round_patch_does_not_replace_a_line_that_worked_in_other_rounds():
    env = ActEnv(LOAD_MORE, "p1", on_click={("p1", "Load more"): "p2", ("p2", "Load more"): "p3"})
    planner = FakePlanner(patch=['click "Add to cart"\ndone "added"'])
    res = make(env, planner).run(LOAD_PROG)
    assert res["status"] == "done" and res["stats"]["patches"] == 1
    assert 'click "Load more"' in res["program"]                # the else branch keeps its line


def test_if_found_sees_a_plain_text_name_on_the_page():
    class TextEnv(ActEnv):
        def text(self):
            return "Milton Flask  Rs 899" if self.url == "p3" else "Products"
    env = TextEnv(LOAD_MORE, "p1", on_click={("p1", "Load more"): "p2", ("p2", "Load more"): "p3"})
    res = make(env).run(LOAD_PROG)
    assert res["status"] == "done" and res["message"] == "added" and res["stats"]["llm_calls"] == 0


def test_new_input_rearms_a_submit_button_on_the_same_page():
    env = ActEnv({"cart": [("input", "Coupon code", ""), ("button", "Apply", "")]}, "cart")
    res = make(env).run('type "A1" into "Coupon code"\nclick "Apply"\ntype "B2" into "Coupon code"\nclick "Apply"\n'
                        'done "applied"')
    assert res["status"] == "done" and [a[0] for a in env.actions] == ["TYPE", "CLICK", "TYPE", "CLICK"]
    env2 = ActEnv({"cart": [("input", "Coupon code", ""), ("button", "Apply", "")]}, "cart")
    res2 = make(env2).run('type "A1" into "Coupon code"\nclick "Apply"\nclick "Apply"\ndone "x"')
    assert res2["status"] == "stopped"                            # the same submit twice is still stopped


def test_if_found_no_while_a_dialog_is_open_asks_the_planner():
    pages = {"users": [("button", "Delete", ""), ("link", "Karan Malhotra", "")],
             "confirm": [("button", "Cancel", ""), ("button", "Delete user", "")]}
    env = ActEnv(pages, "users", on_click={("users", "Delete"): "confirm"}, dialog={"Cancel", "Delete user"})
    planner = FakePlanner(patch=['click "Delete user"'])
    make(env, planner, allow_irreversible=True).run('click "Delete"\nif found "Confirm":\n    click "Confirm"\n'
                                                    'done "deleted"')
    assert ("CLICK", "Delete user", "", False) in env.actions
    assert "a dialog is open" in planner.calls[0][1]["error"]


def test_a_guessed_error_check_that_misses_the_real_error_asks_the_planner():
    # E37 F7: the planner guessed "Invalid coupon"; the page says "This coupon has expired"
    class CouponEnv(ActEnv):
        def text(self):          # the message appears when Apply is pressed (E39: only text new since the last action counts)
            return ("Cart  Subtotal Rs 2,398  This coupon has expired.  Apply" if any(a[1] == "Apply" for a in self.actions)
                    else "Cart")
    env = CouponEnv({"cart": [("input", "Promo code", ""), ("button", "Apply", "")]}, "cart")
    planner = FakePlanner(patch=['type "FLAT200" into "Promo code"\nclick "Apply"'])
    res = make(env, planner).run('type "WELCOME20" into "Promo code"\nclick "Apply"\nif found "Invalid coupon":\n'
                                 '    type "FLAT200" into "Promo code"\n    click "Apply"\ndone "applied"')
    assert "This coupon has expired" in planner.calls[0][1]["error"]
    assert ("TYPE", "Promo code", "FLAT200", False) in env.actions and res["status"] == "done"


def test_a_non_error_check_that_is_absent_stays_quiet():
    class Env(ActEnv):
        def text(self):
            return "Welcome back. Something failed earlier but this is about cookies"
    env = Env({"home": [("button", "Login", "")]}, "home")
    res = make(env).run('if found "Accept cookies":\n    click "Accept cookies"\ndone "ok"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0


def test_done_after_an_action_that_shows_an_error_asks_the_planner_once():
    # E37 F8: "Create account" -> "You must accept the Terms of Service to continue"; the program said done
    class SignupEnv(ActEnv):
        def text(self):
            return ("Review  You must accept the Terms of Service to continue" if any(a[1] == "Create account" for a in self.actions)
                    else "Review your details")
    env = SignupEnv({"review": [("checkbox", "I agree to the Terms of Service", ""), ("button", "Create account", "")]}, "review")
    planner = FakePlanner(patch=['click "I agree to the Terms of Service"\nclick "Create account"\ndone "created"'])
    res = make(env, planner).run('click "Create account"\ndone "created"')
    assert "Terms of Service" in planner.calls[0][1]["error"] and len(planner.calls) == 1
    assert ("CLICK", "I agree to the Terms of Service", "", False) in env.actions and res["status"] == "done"


def test_with_a_dialog_open_its_fields_come_first():
    els = [("input", "Search by name or email", ""), ("input", "Full name", ""), ("button", "Send invite", "")]
    env = ActEnv({"users": els}, "users", dialog={"Full name", "Send invite"})
    res = make(env).run('type "Neha Bansal" into "Name"\ndone "x"')
    assert env.actions == [("TYPE", "Full name", "Neha Bansal", False)] and res["status"] == "done"


def test_a_patch_is_told_about_a_fresh_form_error():
    env = ActEnv({"profile": [("input", "Full name", ""), ("button", "Continue", "")]}, "profile")
    env.text = lambda: "Profile  This field is required: country" if env.actions else "Profile"
    planner = FakePlanner(patch=['done "gave up"', 'done "gave up"'])
    make(env, planner).run('click "Continue"\nclick "Pro plan"\ndone "x"')
    assert "This field is required" in planner.calls[0][1]["error"]


def test_a_line_retries_once_after_the_env_reveals_a_hover_menu():
    class HoverEnv(ActEnv):
        revealed = []

        def reveal(self, text):
            self.revealed.append(text)
            self.url = self.title = "open"
            return True
    pages = {"profile": [("img", "Profile picture", ""), ("button", "Save", "")],
             "open": [("img", "Profile picture", ""), ("button", "Remove photo", ""), ("button", "Save", "")]}
    env = HoverEnv(pages, "profile")
    res = make(env, allow_irreversible=True).run('click "Remove photo"\ndone "removed"')
    assert env.revealed == ["Remove photo"] and env.actions == [("CLICK", "Remove photo", "", False)]
    assert res["stats"]["llm_calls"] == 0


def test_a_rejected_press_rearms_submit_but_a_working_one_does_not():
    # E42 (bench F14): "Add items worth Rs 601 more to use FLAT200" after Apply -> raise the quantity -> the same
    # coupon again is a retry; without a new error message the same press again is still stopped (E23)
    page = [("input", "Coupon code", ""), ("button", "Apply", ""), ("button", "Increase quantity", "")]

    class CartEnv(ActEnv):
        def text(self):
            applied = sum(1 for a in self.actions if a[1] == "Apply")
            return "Cart  Add items worth Rs 601 more to use FLAT200 (minimum order Rs 1,500)" if applied else "Cart"
    env = CartEnv({"cart": page}, "cart")
    make(env).run('type "FLAT200" into "Coupon code"\nclick "Apply"\nclick "Increase quantity"\n'
                  'type "FLAT200" into "Coupon code"\nclick "Apply"\ndone "applied"')
    assert [a[1] for a in env.actions].count("Apply") == 2
    env2 = ActEnv({"cart": page}, "cart")                                    # no error after Apply: still stopped
    res2 = make(env2).run('type "FLAT200" into "Coupon code"\nclick "Apply"\ntype "FLAT200" into "Coupon code"\n'
                          'click "Apply"\ndone "x"')
    assert res2["status"] == "stopped"


def test_click_next_on_a_single_button_presses_it_again():
    # E47 (16-task regression, task 13): "repeat 5: click next "Add Element"" with ONE Add Element button
    env = ActEnv({"p": [("button", "Add Element", "", "div.example>button"), ("link", "Home", "/", "nav>a")]}, "p")
    res = make(env).run('repeat 5:\n    click next "Add Element"\ndone "added"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert [a[1] for a in env.actions] == ["Add Element"] * 5


def test_a_labelled_select_is_not_named_by_its_placeholder_option():
    # E47 (e46 admin-invite-user variant): Role's placeholder "Choose a role" made "Role" look option-named, so
    # select "Support" from "Team" (a custom dropdown) typed into Role
    opts = ["Choose a role", "Admin", "Editor", "Viewer", "Support"]
    assert not pl.field_fits("Team", "Role", "SELECT", "Support", opts)
    assert pl.field_fits("Role", "Role", "SELECT", "Support", opts)
    years = [str(y) for y in range(1900, 2031)]
    assert pl.field_fits("Year", "1900 1901 1902 1903 1904 1905 1906 1907 1908 1909 1910 1911 1912 1913 1914 1915",
                         "SELECT", "2025", years)                                   # the E41 case still fits


def test_settle_retry_window_covers_slow_pages():
    # E48 (e46 public, YouTube): the next decision came > 2 s after the Settings click on a heavy page, so the
    # wait-and-retry never ran and every menu item cost a planner call
    assert pl.SETTLE_RETRY_S >= 5.0
