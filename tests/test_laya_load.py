r"""
RESEARCH E36: Laya's loader (meta device, weights assigned once, fp16 token table), the int8 switch, the logit
cache and the per-call instrumentation - on a tiny random Laya (tests/laya_tiny.py), no checkpoint needed.
    .venv\Scripts\python -m pytest tests\test_laya_load.py -q
"""
import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import laya_model  # noqa: E402
from laya_adapter import decide, make_page  # noqa: E402
from laya_model import build_request, load_laya  # noqa: E402
from laya_tiny import REQUESTS, make_tiny_laya, old_load_laya  # noqa: E402


@pytest.fixture(scope="module")
def tiny(tmp_path_factory):
    torch.set_num_threads(1)                    # a tiny model gains nothing from threads; keep the laptop cool
    return make_tiny_laya(tmp_path_factory.mktemp("laya_tiny"))


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in ("DOMPILOT_INT8", "DOMPILOT_LAYA_CACHE", "DOMPILOT_LAYA_SHORT"):
        monkeypatch.delenv(k, raising=False)


def _request(model, i):
    q = REQUESTS[i]
    page = make_page(q["items"], q["url"], q["title"], q["text"])
    state, questions, _, _ = build_request(page, q["goal"], [], model.config.page_text_chars)
    return state, questions


def _forwards(model):
    calls = []
    model.register_forward_hook(lambda *_: calls.append(1))
    return calls


def test_new_loader_gives_the_old_loaders_logits_bit_for_bit(tiny):
    old, new = old_load_laya(tiny), load_laya(tiny)
    new.cache_size = 0
    for i in range(3):
        a, b = old.predict(*_request(old, i)), new.predict(*_request(new, i))
        assert a.keys() == b.keys()
        for q in a:
            assert a[q]["logits"] == b[q]["logits"], (i, q)               # exact float equality
            assert a[q]["probabilities"] == b[q]["probabilities"]
        q = REQUESTS[i]
        ra = decide(old, q["items"], q["goal"], q["history"], q["url"], q["title"], q["text"])
        rb = decide(new, q["items"], q["goal"], q["history"], q["url"], q["title"], q["text"])
        assert (ra["op"], ra["target"], ra["elem_logit"], ra["elem_p"]) == (rb["op"], rb["target"], rb["elem_logit"], rb["elem_p"])


def test_loader_leaves_no_meta_tensor_and_rebuilds_the_rotary_buffers(tiny):
    old, new = old_load_laya(tiny), load_laya(tiny)
    tensors = dict(new.named_parameters()) | dict(new.named_buffers())
    assert not [n for n, t in tensors.items() if t.is_meta]
    ref = dict(old.named_buffers())
    assert set(dict(new.named_buffers())) == set(ref)
    for n, t in new.named_buffers():
        assert torch.equal(t, ref[n]), n                                  # rotary inv_freq, temperature
    assert not new.training and not new.head.layers[0].training


def test_token_table_stays_fp16_but_lookups_are_fp32(tiny):
    m = load_laya(tiny)
    emb = m.encoder.embeddings.tok_embeddings
    assert emb.weight.dtype == torch.float16
    assert emb(torch.tensor([[1, 2, 3]])).dtype == torch.float32
    assert sum(p.numel() for p in m.parameters()) == sum(p.numel() for p in old_load_laya(tiny).parameters())


def test_int8_is_off_by_default_and_quantizes_only_the_encoder(tiny, monkeypatch):
    m = load_laya(tiny)
    assert m.int8 is False and isinstance(m.encoder.layers[0].mlp.Wi, torch.nn.Linear)
    monkeypatch.setenv("DOMPILOT_INT8", "1")
    q = load_laya(tiny)
    assert q.int8 is True
    assert not isinstance(q.encoder.layers[0].mlp.Wi, torch.nn.Linear)  # dynamic int8 Linear
    assert isinstance(q.head.layers[0].linear1, torch.nn.Linear)        # E29: the head's fast path needs fp32
    assert isinstance(q.scorer[1], torch.nn.Linear)
    r = REQUESTS[0]
    out = decide(q, r["items"], r["goal"], url=r["url"], text=r["text"])
    assert out["op"] in ("CLICK", "TYPE", "SELECT", "DONE", "BLOCKED", "WAIT", "SCROLL_DOWN", "SCROLL_UP")


def test_identical_requests_are_served_from_the_cache(tiny):
    m = load_laya(tiny)
    calls = _forwards(m)
    info = []
    a = m.predict(*_request(m, 0), info=info)
    a["operation"]["probabilities"].clear()                               # callers may mutate what they get
    a.pop("click_target")
    b = m.predict(*_request(m, 0), info=info)
    assert len(calls) == 1
    assert [x["cached"] for x in info] == [False, True]
    m.predict(*_request(m, 1))
    assert len(calls) == 2
    fresh = load_laya(tiny)
    fresh.cache_size = 0
    ref = fresh.predict(*_request(fresh, 0))
    assert b == ref                                                       # the cached copy was not mutated


def test_cache_is_lru_bounded_and_can_be_switched_off(tiny, monkeypatch):
    m = load_laya(tiny)
    m.cache_size = 2
    calls = _forwards(m)
    for i in (0, 1, 2, 0):                                                # 0 was evicted by 2
        m.predict(*_request(m, i))
    assert len(calls) == 4
    m.predict(*_request(m, 2))                                            # still cached
    assert len(calls) == 4 and len(m._cache) == 2
    monkeypatch.setenv("DOMPILOT_LAYA_CACHE", "0")
    off = load_laya(tiny)
    calls = _forwards(off)
    off.predict(*_request(off, 0))
    off.predict(*_request(off, 0))
    assert off.cache_size == 0 and len(calls) == 2


def test_predict_reports_sequence_lengths(tiny):
    m = load_laya(tiny)
    state, questions = _request(m, 1)
    info = []
    m.predict(state, questions, info=info)
    lens = [len(m._sequence(state, q)[0]) for q in questions.values()]
    assert info[0]["seqs"] == len(questions) == len(lens)
    assert info[0]["tokens"] == sum(lens) and info[0]["max"] == max(lens) <= m.config.max_len
    assert info[0]["ms"] > 0 and info[0]["cached"] is False


def test_chunked_questions_report_every_pass(tiny):
    m = load_laya(tiny)
    m.config.max_options = 8
    q = REQUESTS[2]                                                       # 35 click targets -> 5 chunks + final
    info = []
    state, questions = _request(m, 2)
    m._predict_chunked(state, {"click_target": questions["click_target"]}, info)
    assert len(info) == 2 and info[0]["seqs"] == 5 and info[1]["seqs"] == 1
    r = decide(m, q["items"], q["goal"], (), q["url"], q["title"], q["text"], op_hint="CLICK")
    assert (r["questions"], r["passes"], r["seqs"], r["cached"]) == (1, 2, 6, 2)    # cached: same request as above
    assert r["tokens_sum"] == info[0]["tokens"] + info[1]["tokens"] and r["tokens_max"] == info[0]["max"]


def test_short_format_switch_drops_the_rules_text(tiny):
    m = load_laya(tiny)
    q = REQUESTS[0]
    full = decide(m, q["items"], q["goal"], op_hint="CLICK")
    short = decide(m, q["items"], q["goal"], op_hint="CLICK", short=True)
    assert full["short"] is False and short["short"] is True
    assert short["tokens_sum"] < full["tokens_sum"]
    m.config.short_format = True                                          # a fine-tune trained short: default follows it
    assert decide(m, q["items"], q["goal"], op_hint="CLICK")["short"] is True


def test_cache_key_includes_the_temperature(tiny):
    m = load_laya(tiny)
    calls = _forwards(m)
    m.predict(*_request(m, 0))
    m.config.temperature = [1.0, 1.0, 1.0]
    m.predict(*_request(m, 0))
    assert len(calls) == 2


def test_cache_size_default():
    assert laya_model.CACHE_SIZE == 256
