r"""Where does Laya's time go on CPU, and what makes it faster? (RESEARCH E29, E36)

    set DOMPILOT_THREADS=2
    .venv\Scripts\python tests\laya_speed.py                          # arms A, int8, short; 6 rounds
    .venv\Scripts\python tests\laya_speed.py --arms A,noov --set absent --rounds 3
    .venv\Scripts\python tests\laya_speed.py --make-fixture data\laya_val.jsonl

Fixed requests, no browser (tests/fixtures/laya_speed_requests.json, made by --make-fixture from DOMPilot's
Mind2Web val set: 41 candidates -> shortlist 30, step commands that go to the model - not the exact-label path):
  main    3 CLICK, 1 TYPE, 1 SELECT
  absent  a CLICK whose words match no candidate (what the no-overlap skip is for)
Arms (each a switch the runtime reads; the logit cache is off while measuring):
  A      the default: fp32, the full request with the rules text
  int8   DOMPILOT_INT8=1: dynamic int8 for the encoder's Linear layers (a twin that shares A's other weights)
  short  DOMPILOT_LAYA_SHORT=1: the request without the rules text
  noov   DOMPILOT_NOOVERLAP=0: the no-overlap skip off (only differs on `absent`)
This laptop's speed drifts +-10-15% from run to run, so only interleaved numbers count: every round runs every
arm once, each round starting from the next arm, after one warm-up round. Prints per arm the median and range
over rounds of ms per decision, the median of the per-round ratios to A, tokens per decision, and how many picks
(element + status) and outcomes (status, + the element when it acts) equal A's.
"""
import argparse
import copy
import itertools
import json
import os
import statistics
import sys
import time
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import Element  # noqa: E402
from runtime import Runtime, op_of, words  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "laya_speed_requests.json"
ENV = {"A": {}, "int8": {}, "short": {"DOMPILOT_LAYA_SHORT": "1"}, "noov": {"DOMPILOT_NOOVERLAP": "0"}}
ABSENT_COMMANDS = ["click Wishlist", "open shopping cart", "open order history", "click Gift cards"]


# ------------------------------------------------------------------------------------------------- helpers
def schedule(arms, rounds):
    """Round r runs every arm once, starting from arm r % len(arms): drift hits every arm alike."""
    return [arms[r % len(arms):] + arms[:r % len(arms)] for r in range(rounds)]


def spread(xs):
    return statistics.median(xs), min(xs), max(xs)


def agreement(picks, ref):
    """(same, total): requests where an arm picked the same element with the same status as the reference."""
    return sum(a == b for a, b in zip(picks, ref)), len(ref)


def outcome(pick):
    """What the interpreter does with a pick: the element matters only when it acts (a defer hands back)."""
    index, status = pick
    return (index if status == "act" else None), status


def load_requests(path=FIXTURE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def elements_of(req):
    return [Element(index=i, role=role, label=label, selector="") for i, (role, label) in enumerate(req["items"])]


def int8_twin(model):
    """A second model for the int8 arm: shares every fp32 tensor with `model` (only the int8 copies of the
    encoder's Linear weights are new), so both arms fit in RAM side by side."""
    from laya_model import quantize_encoder
    memo = {id(t): t for t in itertools.chain(model.parameters(), model.buffers())}
    memo[id(model._tok)] = model._tok
    twin = copy.deepcopy(model, memo)
    twin._cache = OrderedDict()
    return quantize_encoder(twin)


# ------------------------------------------------------------------------------------------------- fixture
def make_fixture(src: Path, out: Path = FIXTURE):
    """The first step-command rows (file order, distinct tasks) that reach the model: 3 CLICK, 1 TYPE, 1 SELECT,
    plus one CLICK page with a command that shares no word with any of its labels."""
    want, main, used = {"CLICK": 3, "TYPE": 1, "SELECT": 1}, [], set()
    rows = [json.loads(line) for line in open(src, encoding="utf-8")]

    def req(row, command):
        return {"command": command, "items": row["items"], "url": row["url"], "title": row["title"],
                "text": row["text"][:600], "history": row["history"], "source": f'{row["task_id"]} step {row["step"]}'}

    for row in rows:
        cmd, op = " ".join(row["goal"].split()), row["op"]
        if row["kind"] != "step" or want.get(op, 0) == 0 or row["task_id"] in used or op_of(cmd) != op:
            continue
        els = [Element(index=i, role=r, label=lab, selector="") for i, (r, lab) in enumerate(row["items"])]
        asked = words(cmd.split(" ", 1)[1]) if " " in cmd else set()
        if Runtime.exact_match(cmd, els) is not None or (op == "CLICK" and not any(asked & words(e.label) for e in els)):
            continue                                       # exact path / no-overlap skip: no model call to time
        if op != "CLICK" and not any(e.role == {"TYPE": "input", "SELECT": "select"}[op] for e in els):
            continue
        main.append(req(row, cmd))
        want[op] -= 1
        used.add(row["task_id"])
    absent = []
    for r in main:
        if op_of(r["command"]) != "CLICK" or absent:
            continue
        labels = [lab for _, lab in r["items"]]
        cmd = next((c for c in ABSENT_COMMANDS if not any(words(c.split(" ", 1)[1]) & words(lab) for lab in labels)), None)
        if cmd:
            absent.append({**r, "command": cmd})
    data = {"source": f"{src.name} (DOMPilot's Mind2Web val set), tests/laya_speed.py --make-fixture", "main": main, "absent": absent}
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(main)} main + {len(absent)} absent requests -> {out}")


# --------------------------------------------------------------------------------------------------- bench
def run_arm(rt, model, env, reqs):
    """One pass of one arm over the requests -> [(ms, (element index, status), tokens, path)]."""
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    rt.laya = model
    out = []
    try:
        for q in reqs:
            rt.history = list(q["history"])
            rt.page_url, rt.page_title, rt.page_text = q["url"], q["title"], q["text"]
            els = elements_of(q)
            t0 = time.perf_counter()
            r = rt.decide(None, q["command"], els)
            ms = (time.perf_counter() - t0) * 1000
            out.append((ms, (r["element"].index, r["status"]), r.get("laya_tokens_sum", 0), r.get("laya_path")))
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return out


def main():
    ap = argparse.ArgumentParser(description="interleaved A/B of Laya speed switches (RESEARCH E36)")
    ap.add_argument("--arms", default="A,int8,short")
    ap.add_argument("--rounds", type=int, default=6)
    ap.add_argument("--set", default="main", choices=["main", "absent"])
    ap.add_argument("--make-fixture", metavar="LAYA_VAL_JSONL")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.make_fixture:
        make_fixture(Path(args.make_fixture))
        return
    arms = args.arms.split(",")
    reqs = load_requests()[args.set]
    os.environ.setdefault("DOMPILOT_THREADS", "2")         # the laptop shuts down when every core runs flat out
    os.environ.pop("DOMPILOT_INT8", None)                  # arm A must be fp32
    import torch
    t0 = time.perf_counter()
    rt = Runtime()
    base = rt.laya
    print(f"model loaded in {time.perf_counter() - t0:.1f} s, torch threads {torch.get_num_threads()}", flush=True)
    models = {a: base for a in arms}
    if "int8" in arms:
        models["int8"] = int8_twin(base)
    for m in models.values():
        m.cache_size = 0                                   # time the model, not the cache
    print(f"{len(reqs)} requests ({args.set}), {args.rounds} rounds + 1 warm-up, arms {arms} interleaved", flush=True)
    for a in arms:
        run_arm(rt, models[a], ENV[a], reqs)               # warm-up, not counted
    res = {a: [] for a in arms}
    for i, order in enumerate(schedule(arms, args.rounds)):
        for a in order:
            res[a].append(run_arm(rt, models[a], ENV[a], reqs))
        print(f"  round {i + 1}: " + "  ".join(f"{a} {statistics.mean(x[0] for x in res[a][-1]):.0f}" for a in arms), flush=True)
    rt.laya = base

    ref = [x[1] for x in res[arms[0]][0]]
    per_round = {a: [statistics.mean(x[0] for x in rnd) for rnd in res[a]] for a in arms}
    print(f"\n{'arm':6} {'ms/decision median [range]':28} {'x vs ' + arms[0]:>8} {'tokens':>7}  same pick  same outcome"
          f"  (as {arms[0]})  stable  paths")
    for a in arms:
        med, lo, hi = spread(per_round[a])
        ratio = statistics.median(b / x for b, x in zip(per_round[arms[0]], per_round[a]))
        picks = [x[1] for x in res[a][0]]
        same, n = agreement(picks, ref)
        same_out, _ = agreement([outcome(p) for p in picks], [outcome(p) for p in ref])
        stable = all([x[1] for x in rnd] == picks for rnd in res[a])
        tokens = statistics.mean(x[2] for x in res[a][0])
        paths = ",".join(sorted({x[3] for rnd in res[a] for x in rnd}))
        print(f"{a:6} {f'{med:.0f} [{lo:.0f}-{hi:.0f}]':28} {ratio:8.2f} {tokens:7.0f}  {f'{same}/{n}':9}  "
              f"{f'{same_out}/{n}':21}  {'yes' if stable else 'NO':6}  {paths}")
    print("\nper request, median ms:")
    for j, q in enumerate(reqs):
        cells = "  ".join(f"{a} {statistics.median(rnd[j][0] for rnd in res[a]):6.0f}" for a in arms)
        print(f"  {q['command'][:48]:48} {cells}   picks " + " ".join(f"{a}={res[a][0][j][1]}" for a in arms))


if __name__ == "__main__":
    main()
