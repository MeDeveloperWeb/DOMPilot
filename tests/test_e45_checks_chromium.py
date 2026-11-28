r"""
RESEARCH E45 (integration review of E41, group I1): check / uncheck lines on offline pages in real headless Chromium -
the real collector, PlaywrightEnv (observe, nearest) and Runtime.act clicks; a word-overlap fake decides (no Laya).
- finding 2: `check "Select row" near "Bob"` in a table whose checkbox column comes first ticked CAROL's box (page
  order, a tie broken toward the copy after the anchor); in a name / e-mail / box table page order says Alice's box
- finding 11: `uncheck "Select all"` on an indeterminate header box clicked once (Chrome: -> checked) and said done
  with every row selected; `check` on a Gmail-style header (a click on mixed clears the rows) left nothing selected
- finding 12: a hidden checkbox whose label is mostly a link: the click at the label's centre opened the link and the
  line passed ("done", the box never ticked)
- re-review (test_rr*): the text search found "iPhone 15" inside "iPhone 15 Pro" and "Sam" inside "Samantha" (as an
  element anchor and as page text) - the wrong card / row was taken as "same row/card"; a card whose image link and
  title link share the name was stored as a plain `click "Add to cart"` that asked the planner on every replay
    .venv\Scripts\python -m pytest tests\test_e45_checks_chromium.py -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
sys.path.insert(0, str(ROOT / "tests"))
import plan_lang as pl                                                    # noqa: E402
from plan_run import PlaywrightEnv                                        # noqa: E402
from runtime import Runtime                                               # noqa: E402
from test_plan_lang import FakePlanner                                    # noqa: E402
from test_plan_lang_e41 import WordRT                                     # noqa: E402

ROW_FIRST = """<html><head><title>Users</title></head><body><h1>Users</h1><table><tbody>
<tr><td><input type="checkbox" aria-label="Select row" data-user="alice"></td><td><a href="/u/alice">Alice</a></td></tr>
<tr><td><input type="checkbox" aria-label="Select row" data-user="bob"></td><td><a href="/u/bob">Bob</a></td></tr>
<tr><td><input type="checkbox" aria-label="Select row" data-user="carol"></td><td><a href="/u/carol">Carol</a></td></tr>
</tbody></table><button type="button">Delete selected</button></body></html>"""

WITH_EMAIL = """<html><head><title>Users</title></head><body><h1>Users</h1><table><tbody>
<tr><td><a href="/u/alice">Alice</a></td><td><a href="mailto:alice@x.test">alice@x.test</a></td>
    <td><input type="checkbox" aria-label="Select row" data-user="alice"></td></tr>
<tr><td><a href="/u/bob">Bob</a></td><td><a href="mailto:bob@x.test">bob@x.test</a></td>
    <td><input type="checkbox" aria-label="Select row" data-user="bob"></td></tr>
<tr><td><a href="/u/carol">Carol</a></td><td><a href="mailto:carol@x.test">carol@x.test</a></td>
    <td><input type="checkbox" aria-label="Select row" data-user="carol"></td></tr>
</tbody></table></body></html>"""

# a header box that is indeterminate while some rows are ticked; gmail=1: a click on it while mixed clears the rows
SELECT_ALL = """<html><head><title>Inbox</title></head><body><table><thead><tr>
<th><input type="checkbox" id="all" aria-label="Select all"></th><th>Subject</th></tr></thead><tbody>
<tr><td><input type="checkbox" class="row" aria-label="Select row" checked></td><td>Invoice</td></tr>
<tr><td><input type="checkbox" class="row" aria-label="Select row"></td><td>Meeting</td></tr>
<tr><td><input type="checkbox" class="row" aria-label="Select row"></td><td>Newsletter</td></tr>
</tbody></table><script>
const GMAIL = location.search.includes('gmail=1');
const all = document.getElementById('all'), rows = [...document.querySelectorAll('.row')];
let mixed = false;
const sync = () => { const n = rows.filter((r) => r.checked).length;
  all.checked = n === rows.length; all.indeterminate = mixed = n > 0 && n < rows.length; };
all.addEventListener('click', () => {
  const clear = GMAIL && mixed;
  rows.forEach((r) => { r.checked = clear ? false : all.checked; });
  sync();
});
rows.forEach((r) => r.addEventListener('change', sync));
sync();
</script></body></html>"""

# Bootstrap-4-like: the input is hidden, the label is one box, and most of it is the terms link
TERMS = """<html><head><title>Sign up</title></head><body><form>
<p><label style="display:inline-block"><input type="checkbox" id="agree" style="display:none"> I agree to the
<a href="/terms">Terms of Service and the Privacy Policy</a></label></p>
<button type="button">Create account</button></form></body></html>"""

# product cards whose titles contain each other: nearest() finds "iPhone 15" in the card before it too
CARD = ('<div class="card" style="width:220px;margin:12px;display:inline-block;vertical-align:top">'
        '<h3><a href="/p/{slug}">{name}</a></h3><p>Rs {price}</p>'
        '<button type="button" onclick="document.title = \'added {slug}\'">Add to cart</button></div>')
CARDS = ("<html><head><title>Phones</title></head><body><div class='grid'>"
         + "".join(CARD.format(slug=s, name=n, price=p) for s, n, p in
                   (("15pro", "iPhone 15 Pro", "1,29,900"), ("15", "iPhone 15", "79,900"), ("14", "iPhone 14", "69,900")))
         + "</div></body></html>")

# E45 re-review 1 (a): card 1's short description puts its button closer to "iPhone 15 Pro" than card 2's button is to
# "iPhone 15"; card 3 is out of stock (no copy), so the list pairing cannot decide either
DESC_CARD = ('<div class="card" style="width:260px;margin:12px;display:inline-block;vertical-align:top">'
             '<h3><a href="/p/{slug}">{name}</a></h3><p>{desc}</p>{button}</div>')
ADD = '<button type="button" onclick="document.title = \'added {slug}\'">Add to cart</button>'
PHONES_DESC = ("<html><head><title>Phones</title></head><body><div class='grid'>" + "".join(
    DESC_CARD.format(slug=s, name=n, desc=d, button=b.format(slug=s)) for s, n, d, b in (
        ("15pro", "iPhone 15 Pro", "Titanium.", ADD),
        ("15", "iPhone 15", "A16 Bionic chip, 48 MP main camera, USB-C, Dynamic Island, all-day battery life, "
                            "five colours, aluminium design, 6.1-inch Super Retina XDR display. " * 3, ADD),
        ("14", "iPhone 14", "Out of stock.", '<button type="button" disabled>Notify me</button>')))
    + "</div></body></html>")

# E45 re-review 1 (b): "Sam" is inside "Samantha" and her e-mail; the e-mail links share the name links' path
SAM_ROWS = ("<html><head><title>Users</title></head><body><table><tbody>" + "".join(
    f'<tr><td><a href="/u/{u}">{n}</a></td><td><a href="mailto:{u}@x.test">{u}@x.test</a></td>'
    f'<td><input type="checkbox" aria-label="Select row" data-user="{u}"></td></tr>'
    for u, n in (("samantha", "Samantha"), ("sam", "Sam"), ("tom", "Tom")))
    + '</tbody></table><button type="button">Delete selected</button></body></html>')

# the same table with plain-text names and e-mails (no links: the anchor is page text, the E32 path)
SAM_TEXT = ("<html><head><title>Users</title></head><body><table><tbody>" + "".join(
    f'<tr><td>{n}</td><td>{u}@x.test</td><td><input type="checkbox" aria-label="Select row" data-user="{u}"></td></tr>'
    for u, n in (("samantha", "Samantha"), ("sam", "Sam"), ("tom", "Tom")))
    + '</tbody></table><button type="button">Delete selected</button></body></html>')
# two rows show the same text "Sam J." - the page cannot say which one
SAM_TWICE = SAM_TEXT.replace("<td>Samantha</td>", "<td>Sam J.</td>").replace("<td>Sam</td>", "<td>Sam J.</td>")

# E45 re-review 5: each card's image link and title link share the name and the href
GIF = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
IMG_CARDS = ("<html><head><title>Shop</title></head><body><div class='grid'>" + "".join(
    f'<div class="card" style="width:220px;margin:12px;display:inline-block;vertical-align:top">'
    f'<a href="/p/{s}"><img alt="{n}" src="{GIF}" width="200" height="120"></a><h3><a href="/p/{s}">{n}</a></h3>'
    f'<p>Rs {p}</p><button type="button" onclick="document.title = \'added {s}\'">Add to cart</button></div>'
    for s, n, p in (("a", "Backpack", "1,999"), ("b", "Bike Light", "499"), ("c", "Jacket", "2,499")))
    + "</div></body></html>")

PAGES = {"/users": ROW_FIRST, "/users-email": WITH_EMAIL, "/inbox": SELECT_ALL, "/signup": TERMS, "/phones": CARDS,
         "/phones-desc": PHONES_DESC, "/sams": SAM_ROWS, "/shop": IMG_CARDS, "/sams-text": SAM_TEXT,
         "/sams-twice": SAM_TWICE}


def serve(route):
    path = "/" + route.request.url.split("/", 3)[3]
    body = PAGES.get(path.split("?")[0], f"<html><head><title>{path}</title></head><body><h1>{path}</h1></body></html>")
    route.fulfill(status=200, content_type="text/html", body=body)


class ActRT(WordRT):
    """Word-overlap decisions (no model) behind the runtime's exact-label shortcut (E34), the real Runtime.act for the
    clicks."""
    exact_match = staticmethod(Runtime.exact_match)

    def __init__(self):
        self.history = []
        self._rt = Runtime.__new__(Runtime)
        self._rt.history = self.history

    def decide(self, page, command, elements):
        hit = Runtime.exact_match(command, elements)
        if hit is not None:
            op, el = hit
            return {"element": el, "op": op, "value": "", "confidence": 1.0, "model_ms": 0, "model": "exact",
                    "ranking": [(el, 1.0)], "p_op": 1.0, "top": [], "top_logit": 99.0, "status": "act",
                    "reason": "exact label match", "mismatch": False}
        return super().decide(page, command, elements)

    def act(self, page, result):
        self._rt.act(page, result)


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    pg.route("http://e45.test/**", serve)
    yield pg
    pg.close()


def run(page, path, program, planner=None):
    page.goto("http://e45.test" + path)
    rt = ActRT()
    planner = planner or FakePlanner()
    it = pl.Interpreter(rt, PlaywrightEnv(page, rt), planner, "test goal", say=lambda *_: None, skills={})
    return it.run(program), planner


def ticked(page, sel="input[type=checkbox][data-user]"):
    return page.eval_on_selector_all(sel, "els => els.map((e) => e.dataset.user || e.getAttribute('aria-label'))"
                                          ".filter((_, i) => els[i].checked)")


def test_check_near_ticks_the_anchors_row_when_the_box_column_comes_first(page):
    for name in ("Alice", "Bob", "Carol"):
        res, _ = run(page, "/users", f'check "Select row" near "{name}"\ndone "selected"')
        assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
        assert ticked(page) == [name.lower()], name


def test_check_near_uses_the_rows_in_the_page_not_page_order(page):
    # name, e-mail, box: Bob's closest box in page order is Alice's (one step back); the row says Bob's own box
    res, _ = run(page, "/users-email", 'check "Select row" near "Bob"\ndone "selected"')
    assert res["status"] == "done" and ticked(page) == ["bob"]


def test_click_near_on_cards_whose_titles_contain_each_other_takes_the_anchors_card(page):
    for name, slug in (("iPhone 15", "15"), ("iPhone 15 Pro", "15pro"), ("iPhone 14", "14")):
        res, _ = run(page, "/phones", f'click "Add to cart" near "{name}"\ndone "added"')
        assert res["status"] == "done" and page.title() == f"added {slug}", name


def test_uncheck_select_all_on_an_indeterminate_box_clears_every_row(page):
    res, _ = run(page, "/inbox", 'uncheck "Select all"\ndone "cleared"')
    assert res["status"] == "done" and res["stats"]["llm_calls"] == 0
    assert page.eval_on_selector("#all", "e => [e.checked, e.indeterminate]") == [False, False]
    assert page.eval_on_selector_all(".row", "els => els.filter((e) => e.checked).length") == 0


def test_check_select_all_on_a_gmail_style_mixed_box_selects_every_row(page):
    res, _ = run(page, "/inbox?gmail=1", 'check "Select all"\ndone "all selected"')
    assert res["status"] == "done"
    assert page.eval_on_selector("#all", "e => [e.checked, e.indeterminate]") == [True, False]
    assert page.eval_on_selector_all(".row", "els => els.filter((e) => e.checked).length") == 3


def test_check_select_all_on_a_native_mixed_box_needs_one_click(page):
    res, _ = run(page, "/inbox", 'check "Select all"\ndone "all selected"')
    assert res["status"] == "done"
    assert page.eval_on_selector_all(".row", "els => els.filter((e) => e.checked).length") == 3
    assert sum(1 for line in res["log"] if "CLICK" in line) == 1


def test_a_check_whose_click_opened_the_labels_link_is_not_done(page):
    planner = FakePlanner(patch=['done "gave up"'])
    res, planner = run(page, "/signup", 'check "I agree to the Terms of Service"\ndone "terms accepted"', planner)
    assert page.url.endswith("/terms")                            # (the runtime's click: the label's centre)
    assert res["message"] == "gave up" and "opened another page" in planner.calls[0][1]["error"]


# ----------------------------------------------------------------------------- E45 re-review

def test_rr1_click_near_a_title_inside_another_cards_title_takes_its_own_card(page):
    # the text search found "iPhone 15" in card 1 too and its button was closer: 15 Pro was added, "same row/card"
    for name, slug in (("iPhone 15", "15"), ("iPhone 15 Pro", "15pro")):
        res, _ = run(page, "/phones-desc", f'click "Add to cart" near "{name}"\ndone "added"')
        assert res["status"] == "done" and page.title() == f"added {slug}", name


def test_rr1_check_near_a_name_inside_another_rows_name_ticks_its_own_row(page):
    # "Sam" in "Samantha" (and in her e-mail): Samantha's box was ticked, "same row/card"
    for name in ("Sam", "Samantha", "Tom"):
        res, _ = run(page, "/sams", f'check "Select row" near "{name}"\ndone "selected"')
        assert res["status"] == "done" and ticked(page) == [name.lower()], name


def test_rr1_check_near_a_plain_text_name_inside_another_rows_name_ticks_its_own_row(page):
    # the names are page text, not elements (the E32 text search): "Sam" was found in Samantha's row too
    for name in ("Sam", "Samantha", "Tom"):
        res, _ = run(page, "/sams-text", f'check "Select row" near "{name}"\ndone "selected"')
        assert res["status"] == "done" and ticked(page) == [name.lower()], name


def test_rr1_check_near_a_text_two_rows_show_goes_to_the_planner(page):
    res, planner = run(page, "/sams-twice", 'check "Select row" near "Sam J."\ndone "selected"',
                       FakePlanner(patch=['done "gave up"']))
    assert res["message"] == "gave up" and ticked(page) == []
    assert "pick the one you mean" in planner.calls[0][1]["error"]


def test_rr5_a_picked_card_button_is_stored_near_its_name_and_replays_without_the_planner(page):
    page.goto("http://e45.test/shop")
    env = PlaywrightEnv(page, ActRT())
    adds = [e.index for e in env.observe() if e.label == "Add to cart"]
    assert len(adds) == 3
    rt = ActRT()
    it = pl.Interpreter(rt, PlaywrightEnv(page, rt), FakePlanner(patch=[f'pick {adds[1]} "Bike Light\'s button"']),
                        "test goal", say=lambda *_: None, skills={})
    res = it.run('click "Add to cart"\ndone "added"')
    assert res["status"] == "done" and page.title() == "added b"
    prog = it.effective_program()
    assert prog.splitlines()[0] == 'click "Add to cart" near "Bike Light"'
    res2, planner = run(page, "/shop", prog)
    assert res2["status"] == "done" and page.title() == "added b" and res2["stats"]["llm_calls"] == 0
