r"""
RESEARCH E36: the helpers of tests\laya_speed.py (interleaved A/B of Laya speed switches) - no model loaded.
    .venv\Scripts\python -m pytest tests\test_laya_speed_bench.py -q
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import laya_speed as ls  # noqa: E402
from runtime import op_of, words  # noqa: E402


def test_every_round_runs_every_arm_once_in_a_rotated_order():
    rounds = ls.schedule(["A", "int8", "short"], 6)
    assert len(rounds) == 6 and all(sorted(r) == ["A", "int8", "short"] for r in rounds)
    assert [r[0] for r in rounds] == ["A", "int8", "short", "A", "int8", "short"]   # each arm leads equally often


def test_spread_is_median_and_range():
    assert ls.spread([3.0, 1.0, 2.0, 10.0]) == (2.5, 1.0, 10.0)


def test_agreement_counts_same_element_and_status():
    ref = [(3, "act"), (1, "defer"), (0, "act")]
    assert ls.agreement([(3, "act"), (1, "act"), (0, "act")], ref) == (2, 3)


def test_outcome_ignores_the_element_of_a_defer():
    assert ls.outcome((0, "defer")) == ls.outcome((39, "defer")) == (None, "defer")
    assert ls.outcome((5, "act")) != ls.outcome((17, "act"))


def test_fixed_requests():
    reqs = ls.load_requests()
    main, absent = reqs["main"], reqs["absent"]
    assert len(main) == 5 and sorted(op_of(r["command"]) for r in main) == ["CLICK", "CLICK", "CLICK", "SELECT", "TYPE"]
    assert absent
    for r in main + absent:
        els = ls.elements_of(r)
        assert len(els) >= 30 and r["url"] and isinstance(r["history"], list)
    for r in absent:                                    # what the no-overlap skip is for
        asked = words(r["command"].split(" ", 1)[1])
        assert op_of(r["command"]) == "CLICK" and asked
        assert not any(asked & words(e.label) for e in ls.elements_of(r))
