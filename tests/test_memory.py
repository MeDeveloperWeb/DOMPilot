r"""
Site memory (dompilot/memory.py, RESEARCH E33): templates, recall, trust, page map, decisions, storage.
    .venv\Scripts\python -m pytest tests\test_memory.py -q
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
import memory as mem                                                        # noqa: E402

CART = 'type "demo" into "Username"\ntype "demo123" into "Password"\nclick "Log in"\n' \
       'click "Add to cart" near "Red Lamp"\nclick "Checkout"'


def test_host_and_path_patterns():
    assert mem.host_of("https://www.YouTube.com/watch?v=x") == "youtube.com"
    assert mem.path_pattern("https://animekai.be/watch/solo-leveling/ep-3") == "/watch/*/*"
    assert mem.path_pattern("https://shop.test/product/123") == "/product/#"
    assert mem.path_pattern("https://books.toscrape.com/") == "/"


def test_template_from_goal_values_and_fill_a_variant():
    goal = "log in as demo with password demo123, add the Red Lamp to the cart and check out"
    goal_re, prog_t, kinds = mem.make_template(goal, CART)
    assert "{" in prog_t and "Red Lamp" not in prog_t and "demo123" not in prog_t
    out = mem.fill_template("log in as admin with password s3cret, add the Blue Mug to the cart and check out",
                            goal_re, prog_t, kinds)
    assert 'type "admin" into "Username"' in out and 'type "s3cret" into "Password"' in out
    assert 'click "Add to cart" near "Blue Mug"' in out
    assert mem.fill_template("delete my account", goal_re, prog_t, kinds) is None


def test_number_slots_for_repeat_counts():
    goal = "open the first three books in the Poetry category"
    prog = 'open "Poetry"\nrepeat 3:\n    open next result\n    go back'
    goal_re, prog_t, kinds = mem.make_template(goal, prog)
    out = mem.fill_template("open the first 5 books in the Travel category", goal_re, prog_t, kinds)
    assert out == 'open "Travel"\nrepeat 5:\n    open next result\n    go back'


def test_whole_words_only():
    goal_re, prog_t, kinds = mem.make_template("show lamps", 'click "Lamp"')
    assert kinds == [] and prog_t == 'click "Lamp"'


def test_recall_exact_then_template_and_trust(tmp_path):
    m = mem.SiteMemory("https://shop.test/", folder=tmp_path)
    assert m.recall("add the Red Lamp to the cart") is None
    m.learn_program("add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"', ok=True)
    prog, item = m.recall("Add the Red Lamp to the cart.")                  # same goal, other spelling
    assert prog == 'click "Add to cart" near "Red Lamp"'
    prog, _ = m.recall("add the Green Plant to the cart")                   # a variant via the template
    assert prog == 'click "Add to cart" near "Green Plant"'
    # it fails twice when recalled -> no longer trusted
    m.learn_program("add the Green Plant to the cart", prog, ok=False, recalled=item)
    m.learn_program("add the Green Plant to the cart", prog, ok=False, recalled=item)
    assert m.recall("add the Green Plant to the cart") is None


def test_failed_runs_are_not_learned(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.learn_program("buy a lamp", 'click "Lamp"', ok=False)
    assert m.programs == []


def test_examples_by_similarity(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.learn_program("add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"', ok=True)
    m.learn_program("log in as demo", 'type "demo" into "Username"', ok=True)
    ex = m.examples("put the Blue Mug in the cart", k=1)
    assert ex and ex[0][0] == "add the Red Lamp to the cart"


def test_page_map_and_decisions_survive_save(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.observe_page("http://shop.test/shop.html?user=demo", ["Cart (0)", "Add to cart", "Checkout"])
    m.observe_page("http://shop.test/shop.html?user=x", ["Cart (1)", "Add to cart", "Checkout"])
    m.learn_decision("http://shop.test/shop.html", 'click "Checkout"', "button", "Checkout", 0, ok=True)
    m.save()
    m2 = mem.SiteMemory("shop.test", folder=tmp_path)
    assert "Checkout" in m2.site_map() and "seen 2x" in m2.site_map()
    d = m2.decision("http://shop.test/shop.html?user=y", 'click  "Checkout"')
    assert d["label"] == "Checkout" and d["role"] == "button"
    m2.learn_decision("http://shop.test/shop.html", 'click "Checkout"', "button", "Checkout", 0, ok=False)
    m2.learn_decision("http://shop.test/shop.html", 'click "Checkout"', "button", "Checkout", 0, ok=False)
    assert m2.decision("http://shop.test/shop.html", 'click "Checkout"') is None


# ----------------------------------------------------------------------------- E36: hardening

LOGIN = 'type "demo" into "Username"\ntype "demo123" into "Password"\nclick "Log in"\ndone "in"'


def _disk(tmp_path, host="shop.test"):
    return (tmp_path / f"{host}.json").read_text(encoding="utf-8")


def test_a_login_program_is_stored_only_as_a_template_with_the_password_masked(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    goal = "log in as demo with password demo123"
    m.learn_program(goal, LOGIN, ok=True, verified=True)
    m.learn_decision("http://shop.test/login", "type demo123 into Password", "input", "Password", 0, ok=True)
    m.observe_page("http://shop.test/login?user=demo&password=demo123", ["Username", "Password", "Log in"])
    m.save()
    assert "demo123" not in _disk(tmp_path).lower()
    m2 = mem.SiteMemory("shop.test", folder=tmp_path)
    prog, item = m2.recall(goal)                                  # the exact repeat comes from the template
    assert prog == LOGIN and item["goal"] == "log in as demo with password ***" and item["program"] == ""
    prog, _ = m2.recall("log in as admin with password s3cret")
    assert 'type "admin" into "Username"' in prog and 'type "s3cret" into "Password"' in prog
    assert m2.examples("log in as someone", k=1)[0][1].count("***") == 1      # shown masked to the planner


def test_a_password_that_is_not_a_slot_is_not_stored(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    prog = 'type "u1" into "Username"\ntype "hunter2" into "Password"\nclick "Login"\ndone "in"'
    m.learn_program("log in", prog, ok=True, verified=True)
    assert m.programs == []
    m.learn_program("log in", 'click "Login"\ndone "in"', ok=True)          # nothing secret: stored as usual
    m.save()
    assert "hunter2" not in _disk(tmp_path) and len(m.programs) == 1


def test_secrets_seen_in_a_run_are_scrubbed_from_pages_decisions_and_skills(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    url = "http://shop.test/login"
    # a React input can carry its typed value as its label after typing
    m.observe_page(url, ["Username", "hunter2", "Log in"])
    m.learn_decision(url, "type hunter2 into Password", "input", "hunter2", 0, ok=True)
    m.learn_decision(url, "click Log in", "button", "Log in", 0, ok=True)
    m.skills["shop.test|log in as u1"] = 'type "u1" into "Username"\ntype "hunter2" into "Password"'
    m.skills["shop.test|open the cart"] = 'click "Cart"'
    m.save()
    text = _disk(tmp_path)
    assert "hunter2" not in text
    assert '"Log in"' in m.site_map() and m.decision(url, "click Log in") is not None
    assert list(m.skills) == ["shop.test|open the cart"]


def test_a_password_typed_into_an_oddly_named_field_still_becomes_a_slot(tmp_path):
    # the program's field name is not password-like, but the element typed into was (seen by learn_decision)
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    goal = "log in as demo with password demo123"
    prog = 'type "demo" into "Username"\ntype "demo123" into "the second box"\nclick "Log in"'
    m.learn_program(goal, prog, ok=True, verified=True)
    m.learn_decision("http://shop.test/login", "type demo123 into the second box", "input", "Password", 0, ok=True)
    m.learn_decision("http://shop.test/login", "type x1 into Log into account", "input", "Password", 0, ok=True)
    m.observe_page("http://shop.test/login", ["x1", "Log in"])
    m.save()
    assert "demo123" not in _disk(tmp_path) and '"x1"' not in _disk(tmp_path)
    m2 = mem.SiteMemory("shop.test", folder=tmp_path)
    assert m2.recall(goal)[0] == prog
    assert 'type "s3cret" into "the second box"' in m2.recall("log in as bob with password s3cret")[0]


def test_old_files_with_literal_secrets_are_cleaned_on_load(tmp_path):
    import json
    old = {"host": "shop.test",
           "programs": [{"goal": "log in as demo with password demo123", "goal_norm": "log in as demo with password demo123",
                         "program": LOGIN, "goal_re": "^x$", "program_t": LOGIN, "kinds": ["text:demo123"],
                         "wins": 3, "fails": 0, "last": 1.0}],
           "pages": {}, "skills": {},
           "decisions": {"/login|type demo123 into password": {"role": "input", "label": "Password", "nth": 0,
                                                                "wins": 2, "fails": 0, "last": 1.0}}}
    (tmp_path / "shop.test.json").write_text(json.dumps(old), encoding="utf-8")
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    assert list(m.decisions) == ["/login|type|password"]
    assert m.programs[0]["wins"] == 3 and m.recall("log in as demo with password demo123")[0] == LOGIN
    m.save()
    assert "demo123" not in _disk(tmp_path)


def test_training_rows_mask_the_password_in_the_goal_too(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    ex = {"url": "http://shop.test/login", "command": "type demo123 into Password", "op": "TYPE",
          "elements": [["input", "Username"], ["input", "Password"]], "target": 1, "history": []}
    m.log_training("log in as demo with password demo123", [ex])
    assert "demo123" not in (tmp_path / "_training.jsonl").read_text(encoding="utf-8")


def test_decision_keys_have_no_typed_values(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    url = "http://shop.test/login"
    m.learn_decision(url, "type demo123 into Password", "input", "Password", 0, ok=True)
    m.learn_decision(url, "type s3cret into Password", "input", "Password", 0, ok=True)
    assert list(m.decisions) == ["/login|type|password"] and m.decisions["/login|type|password"]["wins"] == 2
    assert m.decision(url, 'type "other" into "Password"')["label"] == "Password"
    m.learn_decision(url, "select Red from Colour", "select", "Colour", 0, ok=True)
    m.learn_decision(url, "type lamps into the search box", "input", "Search", 0, ok=True)
    assert m.decision(url, "select Blue from Colour") is not None
    assert m.decision(url, "type mugs into the search box") is not None
    assert sorted(m.decisions) == ["/login|select|colour", "/login|type|password", "/login|type|the search box"]


def test_a_slot_cannot_swallow_a_second_item():
    goal_re, prog_t, kinds = mem.make_template("add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"')
    fill = lambda g: mem.fill_template(g, goal_re, prog_t, kinds)            # noqa: E731
    assert fill("add the red lamp and the blue mug to the cart") is None
    assert fill("add the red lamp, the blue mug to the cart") is None
    assert fill("add the red lamp; the blue mug to the cart") is None
    assert fill("add the big shiny red ceramic lamp to the cart") is None   # 5 words > 2 + 2
    assert fill("add the blue mug to the cart") == 'click "Add to cart" near "blue mug"'
    assert fill("add the big shiny red lamp to the cart") == 'click "Add to cart" near "big shiny red lamp"'
    # an original value with "and" may be replaced by another one with "and"
    goal_re, prog_t, kinds = mem.make_template("add the Salt and Pepper Set to the cart",
                                               'click "Add to cart" near "Salt and Pepper Set"')
    assert mem.fill_template("add the Fish and Chips Plate to the cart", goal_re, prog_t, kinds) == \
        'click "Add to cart" near "Fish and Chips Plate"'


def test_a_template_needs_two_fixed_words():
    assert mem.make_template("Red Lamp", 'click "Red Lamp"')[2] == []
    assert mem.make_template("buy Red Lamp", 'click "Red Lamp"')[2] == []
    goal_re, prog_t, kinds = mem.make_template("open the Red Lamp", 'click "Red Lamp"')
    assert kinds == ["text:Red Lamp"] and mem.fill_template("open the Blue Mug", goal_re, prog_t, kinds) == 'click "Blue Mug"'


def test_recall_does_not_fit_two_items_into_a_one_item_template(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.learn_program("add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"', ok=True, verified=True)
    assert m.recall("add the red lamp and the blue mug to the cart") is None
    assert m.recall("add the blue mug to the cart") is not None


def test_candidates_from_unchecked_runs_give_way_to_verified_items(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    cand = 'click "Basket" near "Red Lamp"'
    m.learn_program("add the Red Lamp to the cart", cand, ok=True)          # only "done": a candidate
    assert m.programs[0]["verified"] is False
    assert m.recall("add the Red Lamp to the cart")[0] == cand               # nothing verified fits: used
    m.learn_program("add the Blue Mug to the cart", 'click "Add to cart" near "Blue Mug"', ok=True, verified=True)
    prog, item = m.recall("add the Red Lamp to the cart")
    assert prog == 'click "Add to cart" near "Red Lamp"' and item["verified"]   # the verified template wins
    m.learn_program("add the Red Lamp to the cart", cand, ok=True)          # 2nd win, no fails: promoted
    assert m.recall("add the Red Lamp to the cart")[0] == cand
    c = next(i for i in m.programs if i["program"] == cand)
    c["fails"] = 1                                                           # a fail: back to candidate
    assert m.recall("add the Red Lamp to the cart")[0] != cand
    # a verified win upgrades a candidate (directly, or as the recalled item)
    m.learn_program("add the Red Lamp to the cart", cand, ok=True, recalled=c, verified=True)
    assert c["verified"] is True


def test_items_without_the_verified_field_are_candidates(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.learn_program("add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"', ok=True)
    del m.programs[0]["verified"]                                            # a file from before E36
    assert m.recall("add the Red Lamp to the cart") is not None and m.stats()["verified"] == 0


def test_risky_decisions_need_two_wins(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    url = "http://shop.test/shop.html"
    for label in ("Add to cart", "Submit", "Pay now", "Delete", "Send", "Create playlist"):
        m.learn_decision(url, f"click {label}", "button", label, 0, ok=True)
        assert m.decision(url, f"click {label}") is None, label
        m.learn_decision(url, f"click {label}", "button", label, 0, ok=True)
        assert m.decision(url, f"click {label}")["label"] == label
    m.learn_decision(url, "click Details", "button", "Details", 0, ok=True)
    assert m.decision(url, "click Details") is not None                     # not risky: 1 win is enough
    assert m.decision(url, "click Details", risky=True) is None             # the caller knows better


def test_save_merges_with_what_another_process_saved(tmp_path):
    red = 'click "Add to cart" near "Red Lamp"'
    base = mem.SiteMemory("shop.test", folder=tmp_path)
    base.learn_program("add the Red Lamp to the cart", red, ok=True)
    base.save()
    a = mem.SiteMemory("shop.test", folder=tmp_path)                        # e.g. the extension server
    b = mem.SiteMemory("shop.test", folder=tmp_path)                        # e.g. the MCP server
    url = "http://shop.test/shop.html"
    a.learn_program("add the Red Lamp to the cart", red, ok=True, recalled=a.programs[0])   # wins 2
    a.learn_program("log in as tom", 'type "tom" into "Username"', ok=True)
    a.observe_page(url, ["Cart", "Checkout"])
    a.learn_decision(url, "click Checkout", "button", "Checkout", 0, ok=True)
    a.skills["shop.test|open the cart"] = 'click "Cart"'
    a.save()
    held = b.programs[0]
    b.learn_program("add the Red Lamp to the cart", red, ok=False, recalled=held)            # fails 1
    b.learn_program("open the first two books", 'repeat 2:\n    open next result', ok=True)
    b.observe_page(url, ["Cart", "Help"])
    b.learn_decision(url, "click Help", "link", "Help", 0, ok=True)
    b.save()
    c = mem.SiteMemory("shop.test", folder=tmp_path)
    assert sorted(i["goal"] for i in c.programs) == ["add the Red Lamp to the cart", "log in as tom",
                                                     "open the first two books"]
    red = next(i for i in c.programs if i["goal"] == "add the Red Lamp to the cart")
    assert (red["wins"], red["fails"]) == (2, 1)
    assert set(c.pages["/shop.html"]["labels"]) == {"Cart", "Checkout", "Help"}
    assert c.decision(url, "click Checkout") and c.decision(url, "click Help")
    assert c.skills == {"shop.test|open the cart": 'click "Cart"'}
    assert held in b.programs and held["wins"] == 2                         # held references stay live


def test_two_processes_saving_at_once_lose_nothing(tmp_path):
    import json
    import subprocess
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import memory as mem\n"
            "for i in range(15):\n"
            "    m = mem.SiteMemory('shop.test', folder=sys.argv[2])\n"
            "    m.learn_program(f'open the {sys.argv[3]} page number {i}', 'click \"Next\"', ok=True)\n"
            "    m.save()\n")
    src = str(Path(__file__).resolve().parent.parent / "dompilot")
    procs = [subprocess.Popen([sys.executable, "-c", code, src, str(tmp_path), name]) for name in ("left", "right")]
    assert [p.wait(timeout=120) for p in procs] == [0, 0]
    data = json.loads(_disk(tmp_path))
    assert len(data["programs"]) == 30
    assert not list(tmp_path.glob("*.tmp")) and not list(tmp_path.glob("*.lock"))
