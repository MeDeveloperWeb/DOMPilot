r"""
RESEARCH E41, re-review of group P2 (ti-hovers): `click "View profile" near "name: user2"` on an offline replica of
the-internet /hovers (3 cards, each caption + "View profile" link display:none until its card is hovered). Real
Chromium and PlaywrightEnv (collector, reveal, nearest), a word-overlap fake decider (no Laya).
The line must never open user 1's profile: before the re-review, a hover by label alone showed card 1's copy and
nearest() matched "name: user2" through card 2's hidden caption - a confident wrong click and a false done.
    .venv\Scripts\python -m pytest tests\test_e41_near_hover.py -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
sys.path.insert(0, str(ROOT / "tests"))
import plan_lang as pl                                                    # noqa: E402
from plan_run import PlaywrightEnv                                        # noqa: E402
from test_plan_lang import FakePlanner                                    # noqa: E402
from test_plan_lang_e41 import WordRT                                     # noqa: E402

IMG = ("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='160' height='160'>"
       "<rect width='160' height='160' fill='%23ccc'/></svg>")
CARD = ('<div class="figure"><img src="{img}" alt="User Avatar" width="160" height="160">'
        '<div class="figcaption"><h5>name: user{n}</h5><a href="/users/{n}">View profile</a></div></div>')
PAGE = ("<html><head><title>The Internet</title><style>.figure{{position:relative;display:inline-block;"
        "margin:0 20px 20px 0}} .figcaption{{display:none;position:absolute;bottom:0;left:0;background:#fff}}"
        ".figure:hover .figcaption{{display:block}}</style></head><body><div class='example'><h3>Hovers</h3>"
        "<p>Hover over the image for additional information</p>{cards}</div>"
        "<a href='https://github.com/tourdedave/the-internet'><img alt='Fork me on GitHub' src='x' width='100' "
        "height='100'></a><div id='page-footer'>Powered by <a href='http://elementalselenium.com/'>Elemental "
        "Selenium</a></div></body></html>")


class ClickRT(WordRT):
    def __init__(self):
        self.history = []                                 # (what a Runtime keeps; PlaywrightEnv.act may use it)

    def act(self, page, result):
        page.locator(result["element"].selector).first.click(timeout=3000)
        page.wait_for_timeout(300)


def serve(route):
    url = route.request.url
    if url.endswith("/hovers"):
        body = PAGE.format(cards="".join(CARD.format(img=IMG, n=n) for n in (1, 2, 3)))
    else:
        body = f"<html><head><title>profile</title></head><body><h1>Profile {url}</h1></body></html>"
    route.fulfill(status=200, content_type="text/html", body=body)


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
    pg.route("http://hov.test/**", serve)
    pg.goto("http://hov.test/hovers")
    yield pg
    pg.close()


def test_click_near_a_hidden_card_never_opens_another_users_profile(page):
    rt = ClickRT()
    env = PlaywrightEnv(page, rt)
    planner = FakePlanner(patch=['done "gave up"'] * 3)
    it = pl.Interpreter(rt, env, planner, "open the profile of user2", say=lambda *_: None, skills={})
    res = it.run('click "View profile" near "name: user2"\ndone "opened user2"')
    assert not page.url.endswith("/users/1") and not page.url.endswith("/users/3")
    # an env that hovers the anchor's card opens user 2; one that hovers by label alone fails honestly
    assert page.url.endswith("/users/2") or (res["message"] == "gave up" and planner.calls)


def test_nearest_does_not_match_an_anchor_through_hidden_text(page):
    # card 1 hovered (an earlier step): its copy is the only one shown; "name: user2" is in card 2's hidden caption
    page.hover(".figure >> nth=0")
    page.wait_for_timeout(200)
    env = PlaywrightEnv(page, rt=None)
    copies = [e for e in env.observe() if e.label == "View profile"]
    assert len(copies) == 1
    assert env.nearest("name: user2", copies) is None
    assert env.nearest("name: user1", copies) is copies[0]              # the shown caption still anchors
