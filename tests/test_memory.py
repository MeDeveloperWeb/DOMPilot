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
