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


# ----------------------------------------------------------------------------- E36: review fixes

# practice task 6 (quotes.toscrape, checkpoints/run4/compare_modes_e34_exact_memory.json): user name = password
TASK6_GOAL = "log in with username admin and password admin, then open the page for the tag love"
TASK6 = 'type "admin" into "Username"\ntype "admin" into "password"\nclick "Login" near "password"\nopen "love"\n' \
        'done "Opened the page for the tag love"'


def test_a_secret_that_appears_twice_in_the_goal_is_one_slot_with_no_literal_left(tmp_path):
    m = mem.SiteMemory("quotes.toscrape.com", folder=tmp_path)
    m.learn_program(TASK6_GOAL, TASK6, ok=True, verified=True)
    m.save()
    assert "admin" not in _disk(tmp_path, "quotes.toscrape.com").lower()
    m2 = mem.SiteMemory("quotes.toscrape.com", folder=tmp_path)
    prog, item = m2.recall(TASK6_GOAL)                                       # the exact repeat: 0 planner calls
    assert prog == TASK6 and item["program"] == "" and "admin" not in item["goal_re"]
    assert m2.recall(TASK6_GOAL.replace("admin", "bob"))[0] == TASK6.replace('"admin"', '"bob"')
    # the program types one value twice: two different values (or two spellings - passwords are
    # case-sensitive) do not fit it
    assert m2.recall("log in with username bob and password s3cret, then open the page for the tag love") is None
    assert m2.recall("log in with username Bob and password bob, then open the page for the tag love") is None


def test_a_repeated_secret_back_reference_is_not_counted_as_fixed_text():
    goal_re, prog_t, kinds = mem.make_template("log in as admin with password admin",
                                               'type "admin" into "Username"\ntype "admin" into "Password"')
    assert "(?P=s0)" in goal_re and kinds[0].startswith("secret:")
    assert mem._fixed_words(goal_re, len(kinds)) == mem._fixed_words(goal_re.replace("(?P=s0)", ""), len(kinds))


def test_a_slot_uses_the_first_whole_word_copy_of_its_value():
    # "lamp" inside "lamps" comes first; the whole word later in the goal is still a slot
    goal_re, prog_t, kinds = mem.make_template("compare lamps and buy the lamp now", 'click "Buy" near "lamp"')
    assert kinds == ["text:lamp"] and prog_t == 'click "Buy" near "{0}"'


def test_a_password_typed_in_a_failed_run_never_reaches_a_skill(tmp_path):
    # plan_lang stores a `do` expansion before the run ends; a failed run calls no learn_decision, so the
    # element label ("Password second box") was never seen by the memory - the page map has it
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.observe_page("http://shop.test/login", ["Username", "Password second box", "Log in"])
    m.skills["shop.test|log in"] = 'type "u1" into "Username"\ntype "hunter2" into "second box"'
    m.learn_program("log in", 'do "log in"', ok=False)
    m.save()
    assert "hunter2" not in _disk(tmp_path) and m.skills == {}


def test_note_typed_records_a_secret_whatever_the_outcome(tmp_path):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.skills["shop.test|log in"] = 'type "hunter2" into "box 2"'
    m.note_typed('type "hunter2" into "box 2"', "Password")                 # the element typed into
    m.note_typed('type "Asha" into "Name"', "Name")                         # not a secret: nothing changes
    m.save()
    assert "hunter2" not in _disk(tmp_path) and m.skills == {} and m._secrets == {"hunter2"}


def test_a_short_numeric_secret_does_not_delete_unrelated_memory(tmp_path, monkeypatch):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    url = "http://shop.test/shop.html"
    m.learn_decision(url, "click Item 508", "button", "Item 508", 0, ok=True)
    m.decisions["/shop.html|click|item 508"]["last"] = 1795810737.674276    # the timestamp contains "427"
    m.learn_decision(url, "click Details", "button", "Details", 0, ok=True)
    m.learn_decision("http://shop.test/pay", "type 427 into CVV", "input", "CVV", 0, ok=True)
    m.learn_decision("http://shop.test/login", "type label into Password", "input", "Password", 0, ok=True)
    m.save()
    m2 = mem.SiteMemory("shop.test", folder=tmp_path)
    assert m2.decision(url, "click Item 508") is not None and m2.decision(url, "click Details") is not None
    # ... and a program is not refused because its own timestamp holds the secret
    monkeypatch.setattr(mem.time, "time", lambda: 1795810737.674276)
    m2.learn_program("pay the bill with cvv 427", 'type "427" into "CVV"\nclick "Pay"', ok=True, verified=True)
    assert len(m2.programs) == 1 and m2.recall("pay the bill with cvv 427")[0] == 'type "427" into "CVV"\nclick "Pay"'


def test_an_exact_repeat_of_a_template_only_item_keeps_the_verified_spelling(tmp_path):
    m = mem.SiteMemory("joinly.test", folder=tmp_path)
    goal = "create an account for Asha, password pw12345, persona student, plan free"
    prog = 'type "Asha" into "Name"\ntype "pw12345" into "Password"\nclick "Student"\nclick "Free"\nclick "Sign up"'
    m.learn_program(goal, prog, ok=True, verified=True)
    assert m.programs[0]["program"] == ""                                    # template-only (a password)
    assert m.recall(goal)[0] == prog
    assert m.recall(goal.replace("Asha", "asha"))[0] == prog                 # same goal, other casing
    assert m.recall(goal.replace("pw12345", "Zz9"))[0] == prog.replace("pw12345", "Zz9")   # the secret: as given


def test_normal_fields_are_not_password_like_and_real_secret_fields_are():
    for field in ("Token name", "Passenger name", "Passport number", "Card title", "Card holder", "Coupon code",
                  "Filter cards", "Email"):
        assert not mem.is_secret_field(field), field
    for field in ("Password", "Confirm new password", "Passcode", "PIN", "CVV", "CVC", "Security code",
                  "Verification code", "6-digit code", "One-time code", "OTP", "Card number", "API key",
                  "Access token", "Token", "Client secret", "new_password", "access_token", "apiKey"):
        assert mem.is_secret_field(field), field


def test_bench_api_token_name_is_normal_learning(tmp_path):
    # bench settings-api-token: "ci-bot" typed into "Token name" is a name, not a password
    m = mem.SiteMemory("localhost:8000", folder=tmp_path)
    url = "http://localhost:8000/settings/tokens"
    goal = "create an API token named ci-bot with read only access that expires in 90 days"
    prog = 'click "Create token"\ntype "ci-bot" into "Token name"\nselect "Read only" from "Access"\n' \
           'select "90 days" from "Expires"\nclick "Create"'
    m.learn_program(goal, prog, ok=True, verified=True)
    m.learn_decision(url, "type ci-bot into Token name", "input", "Token name", 0, ok=True)
    m.observe_page(url, ["Token name", "ci-bot", "Revoke ci-bot"])
    m.save()
    prog2, item = mem.SiteMemory("localhost:8000", folder=tmp_path).recall(goal)
    assert prog2 == prog and item["goal"] == goal and item["program"] == prog
    assert '"ci-bot"' in m.site_map() and '"Revoke ci-bot"' in m.site_map()


def test_password_like_url_parameters_are_masked_in_fragments_and_training_rows(tmp_path):
    assert mem._mask_url("http://x.test/cb#access_token=AAA111&state=ok") == \
        "http://x.test/cb#access_token=***&state=ok"
    assert mem._mask_url("http://x.test/a?q=red%20lamp&page=2") == "http://x.test/a?q=red%20lamp&page=2"
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.observe_page("http://shop.test/cb#access_token=AAA111", ["Done"])
    m.save()
    assert "AAA111" not in _disk(tmp_path)
    ex = {"url": "http://shop.test/login?token=BBB222", "command": "click Done", "op": "CLICK",
          "elements": [["button", "Done"]], "target": 0, "history": []}
    m.log_training("finish", [ex])
    assert "BBB222" not in (tmp_path / "_training.jsonl").read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- fuzzy recall (E38, bench F2)

def _learned(tmp_path, goal, program):
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.learn_program(goal, program, ok=True, verified=True)
    return m


def test_paraphrase_reuses_the_template(tmp_path):
    m = _learned(tmp_path, "open the Bags category", 'click "Bags"')
    assert m.recall("show me the Clothing category")[0] == 'click "Clothing"'
    assert m.recall("view the Home & Kitchen category")[0] == 'click "Home & Kitchen"'


def test_login_paraphrase_fills_both_slots(tmp_path):
    m = _learned(tmp_path, "log in with admin@acme.test and password Admin@123",
                 'type "admin@acme.test" into "Work email"\ntype "Admin@123" into "Password"\nclick "Sign in"')
    prog, _ = m.recall("sign in as support@acme.test, password Support@123")
    assert 'type "support@acme.test" into "Work email"' in prog and 'type "Support@123" into "Password"' in prog


def test_a_different_verb_never_reuses(tmp_path):
    m = _learned(tmp_path, "add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"')
    assert m.recall("remove the Red Lamp from the cart") is None
    assert m.recall("go to Home & Kitchen") is None
    assert m.recall("add the red lamp and the blue mug to the cart") is None        # a list is not one value


def test_a_number_inside_a_value_is_the_slot(tmp_path):
    # E38 (bench ak-open-episode): "Episode 5" - only the episode number varies
    m = _learned(tmp_path, "open solo leveling episode 5",
                 'search "Solo Leveling"\nopen "Solo Leveling"\nopen "Episode 5"')
    prog, _ = m.recall("open death note episode 12")
    assert prog == 'search "death note"\nopen "death note"\nopen "Episode 12"'


# ----------------------------------------------------------------------------- E39 review fixes (fuzzy recall, slots)
SAUCE_LOGIN = 'type "standard_user" into "Username"\ntype "secret_sauce" into "Password"\nclick "Login"\ndone "logged in"'
ACME_LOGIN = 'type "admin@acme.test" into "Email"\ntype "Admin@123" into "Password"\nclick "Log in"'
ACME_SIGNUP = 'click "Create account"\ntype "admin@acme.test" into "Email"\ntype "Admin@123" into "Password"\n' \
              'click "Register"'


def test_sign_up_log_out_and_sign_out_never_reuse_a_log_in_template(tmp_path):
    # review E39 #4: "sign" = "log", and "up" / "out" / "in" were filler, so sign up replayed the log-in program
    m = _learned(tmp_path, "log in as standard_user with password secret_sauce", SAUCE_LOGIN)
    item = m.programs[0]
    for goal in ("sign up as newuser with password hunter22", "log out as bob with password x1",
                 "sign out as bob with password x1"):
        assert mem.fuzzy_fill(goal, item) is None, goal
        assert m.recall(goal) is None, goal
    m2 = _learned(tmp_path / "acme", "log in with email admin@acme.test and password Admin@123", ACME_LOGIN)
    assert m2.programs[0]["kinds"] == ["text:admin@acme.test", "secret:*"]
    assert m2.recall("sign up with email new@x.dev and password Hunter#22") is None
    assert m2.recall("log out with email a@b.c and password z") is None
    # the paraphrase the feature was built for (bench admin-login) still fits
    prog, _ = m.recall("sign in as bob with password x1")
    assert 'type "bob" into "Username"' in prog and 'type "x1" into "Password"' in prog


def test_a_sign_up_template_is_not_replayed_for_sign_in_log_in_or_log_out(tmp_path):
    # review E39 #17 / #9: the registration program came back for "sign in", "log in" and "log out"
    m = _learned(tmp_path, "sign up with admin@acme.test and password Admin@123", ACME_SIGNUP)
    for goal in ("sign in with bob@x.test and password Bob@123", "log in with bob@x.test and password Bob@123",
                 "log out with bob@x.test and password Bob@123"):
        assert m.recall(goal) is None, goal
    # with both templates stored, "sign in" gets the log-in program, not the newer sign-up one
    m.learn_program("log in with admin@acme.test and password Admin@123", ACME_LOGIN, ok=True, verified=True)
    m.programs[0]["last"] = m.programs[1]["last"] + 1                      # the sign-up item is the most recent
    prog, _ = m.recall("sign in with bob@x.test and password Bob@123")
    assert 'click "Log in"' in prog and "Register" not in prog


def test_opposite_particles_never_reuse_each_others_program(tmp_path):
    # review E39 #9 / #17: in/out, to/from, on/off carry the meaning - also for verified items
    cases = [("check in the guest Alice Smith", 'click "Check in" near "Alice Smith"', "check out the guest Bob Jones"),
             ("move the Report file to trash", 'click "Move to trash" near "Report"', "move the Report file out of trash"),
             ("move the Blue Mug to the wishlist", 'click "Move to wishlist" near "Blue Mug"',
              "move the Red Lamp from the wishlist"),
             ("log in to the Acme workspace", 'click "Log in"\nclick "Acme"', "log out of the Beta workspace"),
             ("opt in to the Weekly digest emails", 'click "opt" near "Weekly digest"',
              "opt out of the Monthly news emails"),
             ("turn on dark mode", 'click "dark mode"\nclick "Save"', "turn off dark mode"),
             ("turn dark mode on", 'click "dark mode"\nclick "Save"', "turn off dark mode")]
    for n, (goal, prog, opposite) in enumerate(cases):
        m = _learned(tmp_path / str(n), goal, prog)
        assert m.programs[0]["kinds"], goal                                   # it is a template
        assert m.recall(opposite) is None, (goal, opposite)


def test_fuzzy_recall_needs_a_strong_item(tmp_path):
    # review E39 #9: one unchecked "done" (a candidate, 1 win) must not be paraphrase-matched
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    m.learn_program("open the Bags category", 'click "Bags"', ok=True)
    assert m.recall("open the Shoes category")[0] == 'click "Shoes"'         # its own template: as before
    assert m.recall("show me the Clothing category") is None
    m.learn_program("open the Bags category", 'click "Bags"', ok=True)       # 2 wins, no fail: strong
    assert m.recall("show me the Clothing category")[0] == 'click "Clothing"'


def test_negations_and_exclusions_never_enter_a_slot(tmp_path):
    # review E39 #16 (exact and fuzzy): "do not archive" became the slot value -> the Archive button was clicked
    goal_re, prog_t, kinds = mem.make_template("archive the Budget thread", 'click "Archive" near "Budget"')
    assert kinds == ["text:Archive", "text:Budget"]
    for g in ("do not archive the Budget thread", "don't archive the Budget thread", "never archive the Budget thread"):
        assert mem.fill_template(g, goal_re, prog_t, kinds) is None, g
    assert mem.fill_template("mute the Budget thread", goal_re, prog_t, kinds) == 'click "mute" near "Budget"'
    m = _learned(tmp_path / "a", "archive the Budget thread", 'click "Archive" near "Budget"')
    for g in ("do not archive the Budget thread", "please never archive the budget thread now",
              "do not archive the Budget thread for me"):
        assert m.recall(g) is None, g
    # review E39 #10: "everything except X" / "all but X" / "no X" - the opposite item
    m = _learned(tmp_path / "b", "remove the Red Lamp from the cart", 'click "Remove" near "Red Lamp"')
    for g in ("remove everything except Red Lamp from the cart", "remove all but Red Lamp from the cart",
              "remove the items except Red Lamp from the cart", "remove anything without Red Lamp from the cart"):
        assert m.recall(g) is None, g
    assert m.recall("remove the Blue Mug from the cart")[0] == 'click "Remove" near "Blue Mug"'
    m = _learned(tmp_path / "c", "add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"')
    for g in ("add everything except Red Lamp to the cart", "add no Red Lamp to the cart"):
        assert m.recall(g) is None, g
    # an original value that has the word may be replaced by another one that has it
    assert mem._slot_fits("No Country for Old Men", "No Time to Die")
    assert not mem._slot_fits("do not archive", "Archive")
    # a word that IS the whole value is an option's label ("Never", "No", "On"), not a modifier of the action
    assert mem._slot_fits("Never", "Daily") and mem._slot_fits("No", "Impressive")
    m = _learned(tmp_path / "d", "select the Impressive radio button", 'click "Impressive"')
    assert m.recall("select the No radio button")[0] == 'click "No"'
    assert m.recall("choose the No radio button")[0] == 'click "No"'                # fuzzy
    m = _learned(tmp_path / "e", "set the Wi-Fi switch to Off", 'select "Off" from "Wi-Fi"')
    assert m.recall("change the Wi-Fi switch to On")[0] == 'select "On" from "Wi-Fi"'   # fuzzy


def test_a_failed_fuzzy_recall_leaves_the_item_trusted_for_its_own_goal(tmp_path):
    # review E39 #19: one failed paraphrase fit made a verified template untrusted, for its exact goal too
    goal = "open the Bags category"
    m = _learned(tmp_path, goal, 'click "Bags"')
    prog, item = m.recall("show me the Clothing category")                 # a fuzzy fit
    m.learn_program("show me the Clothing category", prog, ok=False, recalled=item)
    m.save()
    for mm in (m, mem.SiteMemory("shop.test", folder=tmp_path)):
        assert mm.recall(goal)[0] == 'click "Bags"'
        assert mm.recall("open the Shoes category")[0] == 'click "Shoes"'     # its regex template: still used
        assert mm.examples(goal) == [(goal, 'click "Bags"')]
        it = mm.programs[0]
        assert (it["wins"], it["fails"], it["verified"]) == (1, 0, True)
        assert mm.recall("show me the Clothing category") is None            # only its fuzzy use stopped


def test_a_fuzzy_recall_the_planner_patched_does_not_credit_the_template(tmp_path):
    # review E39 #19, the other direction: only an unpatched fuzzy replay counts for the template
    m = mem.SiteMemory("shop.test", folder=tmp_path)
    for _ in range(2):
        m.learn_program("open the Bags category", 'click "Bags"', ok=True)   # a strong candidate (2 wins)
    prog, item = m.recall("show me the Clothing category")
    m.learn_program("show me the Clothing category", 'click "Clothing"\nclick "All"', ok=True, recalled=item,
                    verified=True)
    assert (item["wins"], item["fails"], item["verified"]) == (2, 0, False)
    assert item.get("fuzzy_wins", 0) == 0
    prog, item = m.recall("view the Shoes category")
    assert prog == 'click "Shoes"'
    m.learn_program("view the Shoes category", prog, ok=True, recalled=item, verified=True)
    assert (item["wins"], item["verified"], item["fuzzy_wins"]) == (2, False, 1)
    assert any(i["goal"] == "view the Shoes category" and i["verified"] for i in m.programs)   # learned as its own


def test_fuzzy_values_keep_their_punctuation(tmp_path):
    # review E39 #21: "Secret!2024!" was typed as "Secret!2024"
    m = _learned(tmp_path, "log in with admin@acme.test and password Admin@123",
                 'type "admin@acme.test" into "Work email"\ntype "Admin@123" into "Password"\nclick "Sign in"')
    typed = lambda g: [ln for ln in m.recall(g)[0].splitlines() if "Password" in ln][0]   # noqa: E731
    assert typed("sign in with bob@acme.test and password Secret!2024!") == 'type "Secret!2024!" into "Password"'
    assert typed("sign in with bob@acme.test and password (Secret?) now") == 'type "Secret?" into "Password"'
    assert typed("sign in with bob@acme.test and password Secret!2024! now") == 'type "Secret!2024!" into "Password"'
    assert typed('sign in with bob@acme.test and password "Secret!"') == 'type "Secret!" into "Password"'
    assert typed("sign in with bob@acme.test and password Secret.") == 'type "Secret" into "Password"'
    prog, _ = m.recall("sign in as support@acme.test, password Support@123")     # separators are not values
    assert 'type "support@acme.test" into "Work email"' in prog
    # the exact template: a password at the end keeps its "!" too
    assert typed("log in with bob@acme.test and password Secret!2024!") == 'type "Secret!2024!" into "Password"'
    assert typed("log in with bob@acme.test and password Secret!2024") == 'type "Secret!2024" into "Password"'
    m2 = _learned(tmp_path / "b", "open the Bags category", 'click "Bags"')
    assert m2.recall("show me the Dr. Martens category")[0] == 'click "Dr. Martens"'


def test_quoted_values_are_escaped_and_unparsable_recalls_are_skipped(tmp_path):
    # review E39 #22: a value with a double quote gave a program that does not parse (PlanError, never demoted)
    import plan_lang
    m = _learned(tmp_path, "search for lamps", 'search "lamps"')
    for g, want in (('search for "red shoes"', '"red shoes"'), ('search for 5"x7" frames', '5"x7" frames')):
        prog, _ = m.recall(g)
        assert plan_lang.parse(prog)[0].args == [want], (g, prog)
    m2 = _learned(tmp_path / "b", "open the Bags category", 'click "Bags"')
    prog, _ = m2.recall('show me the 5"x7" Frames category')                # the fuzzy path
    assert plan_lang.parse(prog)[0].args[0] == '5"x7" Frames'
    m3 = mem.SiteMemory("shop.test", folder=tmp_path / "c")
    m3.learn_program("open the Bags category", 'click "Bags"', ok=True, verified=True)
    m3.learn_program("open the Bags category now", 'flurb "Bags"', ok=True, verified=True)   # not a statement
    assert m3.recall("open the Bags category now")[0] == 'click "Bags"'       # it fuzzy-fits the parsable item
    assert m3.recall("open the Bags category")[0] == 'click "Bags"'


# ----------------------------------------------------------------------------- E39 re-review of the G2 fixes
def test_exclusions_and_quantifiers_never_enter_a_target_or_anchor_slot(tmp_path):
    # re-review #1: words outside the first negation list still became the anchor ("everything besides Red Lamp"),
    # on the fuzzy and on the exact path, and the Remove next to the item the user wanted to keep was clicked
    m = _learned(tmp_path / "a", "remove the Red Lamp from the cart", 'click "Remove" near "Red Lamp"')
    for g in ("remove everything besides Red Lamp from the cart", "remove everything bar Red Lamp from the cart",
              "remove the items besides Red Lamp from the cart", "remove the non Red Lamp items from the cart",
              "remove the non-Red Lamp items from the cart", "remove the items bar Red Lamp from the cart",
              "remove the items save the Red Lamp from the cart", "remove the items apart from Red Lamp from the cart",
              "remove everything besides Blue Mug from the cart", "remove all Blue Mugs from the cart"):
        assert m.recall(g) is None, g
    assert m.recall("remove the Blue Mug from the cart")[0] == 'click "Remove" near "Blue Mug"'
    assert m.recall("remove the big Blue Mug from the cart")[0] == 'click "Remove" near "big Blue Mug"'   # E36 +2
    m = _learned(tmp_path / "b", "add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"')
    assert m.recall("add everything besides Red Lamp to the cart") is None
    # "bar" / "save" are names at the edge of a value, exclusions only inside it
    m = _learned(tmp_path / "c", "open the Bags category", 'open "Bags"')
    assert m.recall("open the Snack Bar category")[0] == 'open "Snack Bar"'
    assert m.recall("open the Save Big Deals category")[0] == 'open "Save Big Deals"'


def test_go_to_and_put_in_paraphrases_still_fit(tmp_path):
    # re-review #2: particles as content words made the E38 / bench F2 verb synonyms (go to, navigate to, put ... in)
    # miss - each of these was a correct 0-call replay
    m = _learned(tmp_path / "a", "open the Bags category", 'open "Bags"\ndone "Opened the Bags category"')
    for g, cat in (("go to the Clothing category", "Clothing"), ("navigate to the Clothing category", "Clothing"),
                   ("go to the Bags category", "Bags"), ("please go to the Home & Kitchen category", "Home & Kitchen")):
        assert m.recall(g)[0] == f'open "{cat}"\ndone "Opened the {cat} category"', g
    m = _learned(tmp_path / "b", "add the Red Lamp to the cart", 'click "Add to cart" near "Red Lamp"')
    for g in ("put the Blue Mug in the cart", "place the Blue Mug into the cart", "add the Blue Mug into my cart"):
        assert m.recall(g)[0] == 'click "Add to cart" near "Blue Mug"', g
    assert m.recall("put the Blue Mug out of the cart") is None
    assert m.recall("remove the Blue Mug from the cart") is None
    # the particles still carry the meaning everywhere else
    m = _learned(tmp_path / "c", "log in as standard_user with password secret_sauce", SAUCE_LOGIN)
    for g in ("sign up as bob with password x1", "log out as bob with password x1", "go out as bob with password x1"):
        assert m.recall(g) is None, g
    m = _learned(tmp_path / "d", "check in the guest Alice Smith", 'click "Check in" near "Alice Smith"')
    assert m.recall("check out the guest Bob Jones") is None


def test_an_apostrophe_inside_a_quoted_value_is_not_a_quote(tmp_path):
    # re-review #3: "'Bob's best friend'" kept its closing quote (the in-word apostrophe made the pair look unmatched)
    assert mem._clean_value("'Bob's best friend'", False, False) == "Bob's best friend"
    assert mem._clean_value("'Bob's best friend", False, False) == "Bob's best friend"
    assert mem._clean_value("Bob's best friend'", True, False) == "Bob's best friend"
    assert mem._clean_value("'Secret'", False, True) == "Secret"
    assert mem._clean_value("Levi's", False, False) == "Levi's"
    m = _learned(tmp_path, "change my bio to 'CS student at LU' and save",
                 'type "CS student at LU" into "Bio"\nclick "Save changes"')
    want = 'type "Bob\'s best friend" into "Bio"\nclick "Save changes"'
    assert m.recall("set my bio to 'Bob's best friend' and save")[0] == want                 # fuzzy
    assert m.recall("change my bio to 'Bob's best friend' and save")[0] == want              # exact


SUPPORT_GOAL = "message support through the chat widget: name Prakash Kumar, email prakash@test.dev, topic Billing, " \
               "message 'I was charged twice this month'"
SUPPORT_PROG = 'open "Chat with support"\nclick "Send us a message"\ntype "Prakash Kumar" into "Name"\n' \
               'type "prakash@test.dev" into "Email"\nselect "Billing" from "Topic"\n' \
               'type "I was charged twice this month" into "Message"\nclick "Send"\n' \
               'done "Sent a support chat message as Prakash Kumar (prakash@test.dev), topic Billing: ' \
               '\'I was charged twice this month\'."'


def test_not_and_cant_in_typed_searched_or_selected_data_are_data(tmp_path):
    # re-review #4: the negation guard is for slots that NAME an element (click / open targets, near anchors); in a
    # message, a reason or a search query "not" / "can't" / "no" is the user's text (the e37 bench support item)
    m = _learned(tmp_path / "a", SUPPORT_GOAL, SUPPORT_PROG)
    assert m.programs[0]["kinds"] == ["text:Prakash Kumar", "text:prakash@test.dev", "text:Billing",
                                      "text:I was charged twice this month"]
    for msg in ("My refund has not arrived yet", "I can't download my invoice", "No invoice was sent"):
        g = "message support through the chat widget: name Riya Singh, email riya@test.dev, topic Billing, " \
            f"message '{msg}'"
        prog, _ = m.recall(g)
        assert f'type "{msg}" into "Message"' in prog and 'type "Riya Singh" into "Name"' in prog, g
    m = _learned(tmp_path / "b", "cancel my appointment BK-2117 (mobile 9123456780), the reason is schedule conflict",
                 'click "Manage booking"\ntype "BK-2117" into "Booking reference"\n'
                 'type "9123456780" into "Mobile number"\nclick "Find booking"\nclick "Cancel appointment"\n'
                 'select "Schedule conflict" from "Reason"\nclick "Confirm cancellation"')
    for why in ("I can't come", "no longer needed"):
        prog, _ = m.recall(f"cancel my appointment BK-2140 (mobile 9988776655), the reason is {why}")
        assert f'select "{why}" from "Reason"' in prog and 'type "BK-2140" into "Booking reference"' in prog, why
    m = _learned(tmp_path / "c", "search for lamps", 'search "lamps"')
    assert m.recall("search for no sugar drinks")[0] == 'search "no sugar drinks"'
    assert m.recall("search for Not Like Us")[0] == 'search "Not Like Us"'
    assert m.recall("please search for Not Like Us now")[0] == 'search "Not Like Us"'        # fuzzy
    assert mem._slot_fits("My refund has not arrived yet", "I was charged twice this month", element=False)
    assert not mem._slot_fits("My refund has not arrived yet", "I was charged twice this month")
    # a value that is searched AND opened names an element: the guard stays
    m = _learned(tmp_path / "d", "search for Red Lamp and open it", 'search "Red Lamp"\nopen "Red Lamp"')
    assert m.recall("search for Blue Mug and open it")[0] == 'search "Blue Mug"\nopen "Blue Mug"'
    assert m.recall("search for everything except Red Lamp and open it") is None


def test_pin_code_is_not_a_secret_and_adjacent_slots_split_by_word_count(tmp_path):
    # E42 (bench shop-checkout warm): "PIN code" (postal) was masked as a password PIN, and the template split
    # "Uttar Pradesh 226001" as "Uttar" | "Pradesh 226001"
    assert not mem.is_secret_field("PIN code") and not mem.is_secret_field("Enter delivery PIN code")
    assert mem.is_secret_field("PIN") and mem.is_secret_field("Enter your PIN")
    goal = "ship to Lucknow, Uttar Pradesh 226001"
    prog = 'type "Lucknow" into "City"\nselect "Uttar Pradesh" from "State"\ntype "226001" into "PIN code"'
    m = _learned(tmp_path, goal, prog)
    assert m.recall(goal)[0] == prog
    out, _ = m.recall("ship to Pune, Tamil Nadu 600001")
    assert 'select "Tamil Nadu" from "State"' in out and 'type "600001" into "PIN code"' in out


def test_check_and_uncheck_targets_are_slots_like_click_targets():
    # re-review of E41 (P2): the planner writes check / uncheck for checkboxes now; their targets were no slot
    # positions, so a filter program never became a template (each variant cost a planner call)
    goal_re, prog_t, kinds = mem.make_template("show only Java courses for Beginner level",
                                               'check "Java"\ncheck "Beginner"\ndone "ok"')
    assert kinds == ["text:Java", "text:Beginner"]
    assert mem.fill_template("show only Python courses for Advanced level", goal_re, prog_t, kinds) == \
        'check "Python"\ncheck "Advanced"\ndone "ok"'
    goal_re, prog_t, kinds = mem.make_template("untick the Beginner level filter", 'uncheck "Beginner"')
    assert kinds == ["text:Beginner"]
    assert mem.fill_template("untick the Expert level filter", goal_re, prog_t, kinds) == 'uncheck "Expert"'
    goal_re, prog_t, kinds = mem.make_template("select the row of Karan Malhotra",
                                               'check "Select row" near "Karan Malhotra"')
    assert mem.fill_template("select the row of Neha Sharma", goal_re, prog_t, kinds) == \
        'check "Select row" near "Neha Sharma"'
