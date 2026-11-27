r"""
Compare two benchmark result files run for run (same task id, phase and goal): RESEARCH-ready statistics.

    .venv\Scripts\python bench\report.py e33_local_v2 e37_local
    .venv\Scripts\python bench\report.py e37_local            (one tag: the learning curve only)

Verified success: exact McNemar test on the discordant pairs. LLM calls: sign test on the pairs that differ
(+ means fewer calls in the second tag). Time: median per phase. Learning curve per tag: cold -> warm -> variant.
"""

import json
import statistics
import sys
from math import comb
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"


def load(tag):
    return json.loads((RESULTS / f"{tag}.json").read_text(encoding="utf-8"))


def binom_two_sided(k, n):
    """Exact two-sided p for k successes of n at p = 0.5."""
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(0, min(k, n - k) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def curve(rows, tag):
    out = [f"### {tag}: learning curve", "",
           "| phase | runs | verified | LLM calls / run | runs with 0 calls | runs with <= 1 call | median s |",
           "|---|---|---|---|---|---|---|"]
    for ph in ("cold", "warm", "variant"):
        rs = [r for r in rows if r["phase"] == ph]
        if not rs:
            continue
        calls = [r["llm_calls"] or 0 for r in rs]
        out.append(f"| {ph} | {len(rs)} | {sum(r['verified'] for r in rs)}/{len(rs)} | {statistics.mean(calls):.2f} | "
                   f"{sum(c == 0 for c in calls)} | {sum(c <= 1 for c in calls)} | {statistics.median(r['seconds'] for r in rs):.1f} |")
    # warm vs its own cold, verified pairs only: what memory saves
    cold = {r["id"]: r for r in rows if r["phase"] == "cold"}
    pairs = [(cold[r["id"]], r) for r in rows if r["phase"] == "warm" and r["id"] in cold]
    both = [(c, w) for c, w in pairs if c["verified"] and w["verified"]]
    if both:
        out += ["", f"Warm vs cold where both verified ({len(both)} tasks): LLM calls {statistics.mean(c['llm_calls'] or 0 for c, _ in both):.2f}"
                f" -> {statistics.mean(w['llm_calls'] or 0 for _, w in both):.2f}, median time "
                f"{statistics.median(c['seconds'] for c, _ in both):.1f} -> {statistics.median(w['seconds'] for _, w in both):.1f} s."]
    return "\n".join(out)


def compare(a_rows, b_rows, a, b):
    key = lambda r: (r["id"], r["phase"], r["goal"])          # noqa: E731
    A = {key(r): r for r in a_rows}
    pairs = [(A[key(r)], r) for r in b_rows if key(r) in A]
    out = [f"### {a} vs {b} ({len(pairs)} paired runs)", ""]
    for ph in ("cold", "warm", "variant", "all"):
        ps = [(x, y) for x, y in pairs if ph == "all" or x["phase"] == ph]
        if not ps:
            continue
        only_b = sum(1 for x, y in ps if y["verified"] and not x["verified"])
        only_a = sum(1 for x, y in ps if x["verified"] and not y["verified"])
        p_ver = binom_two_sided(only_a, only_a + only_b)
        fewer = sum(1 for x, y in ps if (y["llm_calls"] or 0) < (x["llm_calls"] or 0))
        more = sum(1 for x, y in ps if (y["llm_calls"] or 0) > (x["llm_calls"] or 0))
        p_calls = binom_two_sided(fewer, fewer + more)
        out.append(f"- **{ph}** (n={len(ps)}): verified {sum(x['verified'] for x, _ in ps)} -> {sum(y['verified'] for _, y in ps)} "
                   f"(only {b}: {only_b}, only {a}: {only_a}, McNemar exact p = {p_ver:.3g}); LLM calls/run "
                   f"{statistics.mean(x['llm_calls'] or 0 for x, _ in ps):.2f} -> {statistics.mean(y['llm_calls'] or 0 for _, y in ps):.2f} "
                   f"(fewer in {fewer}, more in {more}, sign test p = {p_calls:.3g}); median s "
                   f"{statistics.median(x['seconds'] for x, _ in ps):.1f} -> {statistics.median(y['seconds'] for _, y in ps):.1f}")
    still = sorted({x["id"] for x, y in pairs if not y["verified"]})
    out += ["", f"Still failing in {b} ({len(still)} tasks with >= 1 failed run): " + ", ".join(still)]
    return "\n".join(out)


def main():
    tags = sys.argv[1:]
    sys.stdout.reconfigure(encoding="utf-8")
    if len(tags) == 1:
        print(curve(load(tags[0]), tags[0]))
        return
    a, b = tags[:2]
    ra, rb = load(a), load(b)
    print(curve(ra, a) + "\n\n" + curve(rb, b) + "\n\n" + compare(ra, rb, a, b))


if __name__ == "__main__":
    main()
