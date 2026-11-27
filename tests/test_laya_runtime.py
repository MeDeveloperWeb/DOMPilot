r"""
RESEARCH E36: Runtime._decide_laya on a tiny random Laya (tests/laya_tiny.py) - the no-overlap skip (a CLICK
sharing no word with any candidate defers without the model, exactly as the word guard would), the laya_* cost
keys in every decide() result, and that _found / _next / _near / _act behave as before on the skip's result.
    .venv\Scripts\python -m pytest tests\test_laya_runtime.py -q
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_lang as pl  # noqa: E402
from extractor import Element  # noqa: E402
from laya_tiny import make_tiny_laya  # noqa: E402
from runtime import Runtime  # noqa: E402

LAYA_KEYS = {"laya_path", "laya_ms", "laya_questions", "laya_seqs", "laya_passes", "laya_tokens_sum",
             "laya_tokens_max", "laya_cached", "laya_short", "laya_int8"}


def page(*rows):
    return [Element(index=i, role=r, label=lab, selector=f"[x='{i}']", href=href, path=path)
            for i, (r, lab, href, path) in enumerate((list(row) + ["", ""])[:4] for row in rows)]


SHOP = page(("link", "Sauce Labs Backpack", "/p/1"), ("button", "Add to cart"), ("link", "Bike Light", "/p/2"),
            ("button", "Add to cart"), ("link", "Checkout", "/checkout"), ("input", "Search"))


@pytest.fixture(scope="module")
def tiny(tmp_path_factory):
    return make_tiny_laya(tmp_path_factory.mktemp("laya_tiny_rt"))


@pytest.fixture
def rt(tiny, monkeypatch):
    for k in ("DOMPILOT_NOOVERLAP", "DOMPILOT_LAYA_SHORT", "DOMPILOT_INT8", "DOMPILOT_LAYA_CACHE", "DOMPILOT_EXACT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DOMPILOT_THREADS", "1")
    r = Runtime(tiny)
    r.page_url, r.page_title, r.page_text = "https://shop.test/", "Shop", "Sauce Labs Backpack Bike Light"
    r.calls = []
    r.laya.register_forward_hook(lambda *_: r.calls.append(1))
    return r


# ------------------------------------------------------------------------------------------- no-overlap skip

def test_click_sharing_no_word_defers_without_the_model(rt):
    r = rt.decide(None, "click Wishlist", SHOP)
    assert rt.calls == []
    assert r["status"] == "defer" and r["mismatch"] is True and r["op"] == "CLICK"
    assert r["model_ms"] == 0 and r["top_logit"] <= -1000 and r["confidence"] == 0.0
    assert r["element"] in SHOP and [e for e, _ in r["ranking"]] == SHOP
    assert r["laya_path"] == "no-overlap" and r["laya_tokens_sum"] == 0 and r["laya_ms"] == 0
    assert "share" in r["reason"]


def test_skip_returns_the_decision_the_model_path_would(rt, monkeypatch):
    for cmd in ("click Wishlist", "open order history", "go to my account"):
        skip = rt.decide(None, cmd, SHOP)
        monkeypatch.setenv("DOMPILOT_NOOVERLAP", "0")
        model = rt.decide(None, cmd, SHOP)
        monkeypatch.delenv("DOMPILOT_NOOVERLAP")
        assert model["laya_path"] == "model" and skip["laya_path"] == "no-overlap"
        for k in ("status", "mismatch", "op", "value"):
            assert skip[k] == model[k], (cmd, k)
    assert len(rt.calls) == 3


@pytest.mark.parametrize("cmd, els", [
    ("click Add to cart", SHOP),                                               # shares words
    ("type cats into Wishlist", SHOP),                                         # not a CLICK
    ("click the", SHOP),                                                       # no asked words
    ("click Wishlist", page(("select", "Sort by"), ("select", "Country"))),    # only <select>s: Laya picks the op
    ("click Country list", page(("select", "Country"), ("button", "Go"))),     # only a select's label shares it
    ("click Buy it", page(("button", "Get it"), ("link", "Home"))),            # plan_lang._found counts "it"
])
def test_model_still_runs_when_the_outcome_is_not_certain(rt, cmd, els):
    r = rt.decide(None, cmd, els)
    assert rt.calls and r["laya_path"] == "model"


# ------------------------------------------------------------------------------------------ laya_* cost keys

def test_model_path_reports_what_laya_read(rt):
    r = rt.decide(None, "click Add to cart", SHOP)
    assert LAYA_KEYS <= r.keys()
    assert (r["laya_path"], r["laya_questions"], r["laya_seqs"], r["laya_passes"], r["laya_cached"]) == ("model", 1, 1, 1, 0)
    assert 0 < r["laya_tokens_max"] == r["laya_tokens_sum"] <= rt.laya.config.max_len
    assert r["laya_ms"] > 0 and r["laya_short"] is False and r["laya_int8"] is False


def test_same_decision_again_comes_from_the_cache(rt):
    a = rt.decide(None, "click Add to cart", SHOP)
    b = rt.decide(None, "click Add to cart", SHOP)
    assert len(rt.calls) == 1
    assert b["laya_path"] == "cache" and b["laya_cached"] == 1
    assert (a["element"], a["status"], a["confidence"], a["top_logit"]) == (b["element"], b["status"], b["confidence"], b["top_logit"])


def test_chunked_decision_counts_every_sequence(rt):
    rt.laya.config.max_options = 4
    els = page(*[("button", f"Add item {i}") for i in range(10)])           # 3 chunks of <= 4, then a final round
    r = rt.decide(None, "click Add item", els)
    assert (r["laya_passes"], r["laya_seqs"]) == (2, 4)
    assert r["laya_tokens_sum"] > r["laya_tokens_max"]


def test_exact_path_is_tagged(rt):
    r = rt.decide(None, "click Checkout", SHOP)
    assert rt.calls == [] and r["laya_path"] == "exact" and LAYA_KEYS <= r.keys()


def test_short_format_switch(rt, monkeypatch):
    full = rt.decide(None, "click Add to cart", SHOP)
    monkeypatch.setenv("DOMPILOT_LAYA_SHORT", "1")
    short = rt.decide(None, "click Add to cart", SHOP)
    assert full["laya_short"] is False and short["laya_short"] is True
    assert short["laya_tokens_sum"] < full["laya_tokens_sum"]
    monkeypatch.setenv("DOMPILOT_LAYA_SHORT", "0")                           # forced off even for a short fine-tune
    rt.laya.config.short_format = True
    assert rt.decide(None, "click Add to cart", SHOP)["laya_short"] is False


# ------------------------------------------------------------------------- the interpreter on the skip's result

class Env:
    def __init__(self, els):
        self.els, self.url, self.title, self.actions = els, "https://shop.test/", "Shop", []

    def observe(self):
        return self.els

    def text(self):
        return "Blue Mug $5 Add to cart Red Lamp $9 Add to cart Green Cup $3 Add to cart"

    def act(self, result, press_enter=False):
        self.actions.append((result["op"], result["element"].index))

    def nearest(self, anchor, candidates):                                    # E32: anchor found as page text
        return next((c for c in candidates if c.index == 1), None) if anchor == "Red Lamp" else None

    def back(self):
        pass


def interp(rt, env):
    return pl.Interpreter(rt, env, planner=None, goal="test", say=lambda *_: None, skills={})


@pytest.mark.parametrize("skip", ["1", "0"])
def test_found_next_and_act_fail_the_same_way(rt, monkeypatch, skip):
    monkeypatch.setenv("DOMPILOT_NOOVERLAP", skip)
    it = interp(rt, Env(SHOP))
    assert it._found("Wishlist") is False
    with pytest.raises(pl.StepFailed, match="nothing on the page matches"):
        it._next(pl.parse('click next "Wishlist"')[0])
    with pytest.raises(pl.StepFailed, match="DOMPilot is unsure"):
        it._act("click Wishlist", "CLICK", "")
    assert (rt.calls == []) == (skip == "1")


@pytest.mark.parametrize("skip", ["1", "0"])
def test_near_falls_back_to_page_text_for_a_plain_text_anchor(rt, monkeypatch, skip):
    monkeypatch.setenv("DOMPILOT_NOOVERLAP", skip)
    env = Env(page(("button", "Add to cart"), ("button", "Add to cart"), ("button", "Add to cart")))
    interp(rt, env)._near(pl.parse('click "Add to cart" near "Red Lamp"')[0])
    assert env.actions == [("CLICK", 1)]
    assert len(rt.calls) == (1 if skip == "1" else 2)                         # the anchor's decide is free
