r"""
E16: can DOMPilot tell "a matching element is on the page" from "it isn't"? (plan language `if found`)

    .venv\Scripts\python dompilot\absence_study.py            (CPU, ~30 min; val only)

For each val step (step command, MindAct top-50 candidates):
  present : candidates as they are                       -> the command's element IS there
  absent  : same candidates minus the right element(s) and anything with the same label
For both, three signals:
  conf   calibrated confidence of the best element + its exact duplicates (what plan_lang uses)
  logit  raw cross-encoder score of the best element (an absolute relevance score; softmax
         always sums to 1 and cannot say "nothing")
  words  share of the command's words found in the best-overlapping label (no model)
Reports AUROC per signal and, for each, the threshold with <= 5% false "found" on absent steps
(and how many present steps it still finds). Results: checkpoints/run4/absence_study.json
"""

import hashlib
import json
import math
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import describe, index_html, make_instruction, make_step_command   # noqa: E402
from official_eval import RANKS, iter_split, run_model                   # noqa: E402
from predict import is_virtual, load                                     # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CKPT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "checkpoints" / "run4" / "checkpoints" / "best.pt"
CAL = json.loads((CKPT.parent / "calibration_valfit.json").read_text(encoding="utf-8"))
VIRTUAL = is_virtual(CKPT)     # v1.5: + the learned "none" answer as a signal
STOP = {"the", "a", "an", "to", "of", "in", "on", "for", "and", "into", "click", "open", "type", "select",
        "from", "press", "tap", "go", "check", "field", "box", "button", "link", "page"}


def calibrated(p):
    p = min(max(p, 1e-6), 1 - 1e-6)
    return 1 / (1 + math.exp(-(CAL["platt_a"] * math.log(p / (1 - p)) + CAL["platt_b"])))


def signals(model, collate, instruction, items, command):
    if VIRTUAL:
        items = items + [("done", "the goal is already complete"), ("none", "nothing on this page matches")]
    width = max(len(r) for r, _ in items)
    lines = [f'[{i}] {r.ljust(width)} "{l}"' for i, (r, l) in enumerate(items)]
    action, order, _, raw = run_model(model, collate, instruction, lines)
    lg = raw["elem_logits"]
    m = max(lg)
    probs = [math.exp(x - m) for x in lg]
    tot = sum(probs)
    probs = [p / tot for p in probs]
    op = raw["op_logits"]
    p_op = 1 / sum(math.exp(x - max(op)) for x in op)
    real = [i for i, (r, _) in enumerate(items) if r not in ("done", "none") or not VIRTUAL]
    top = next(i for i in order if i in real)
    mass = sum(p for (r, l), p in zip(items, probs) if (r, l.lower()) == (items[top][0], items[top][1].lower()))
    q = {w for w in re.findall(r"[a-z0-9]+", command.lower()) if w not in STOP}
    words = max((len(q & set(re.findall(r"[a-z0-9]+", l.lower()))) / len(q) for _, l in items), default=0) if q else 0
    out = {"conf": calibrated(min(1.0, mass) * p_op), "logit": max(lg[i] for i in real), "words": words}
    if VIRTUAL:                               # "present" score = 1 - p(none)
        out["not_none"] = 1 - probs[next(i for i, (r, _) in enumerate(items) if r == "none")]
    return out


def auroc(pos, neg):
    """P(score of a present step > score of an absent step), ties count half."""
    pairs = sorted([(s, 1) for s in pos] + [(s, 0) for s in neg])
    rank_sum, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j + 1) / 2
        rank_sum += avg_rank * sum(1 for k in range(i, j) if pairs[k][1] == 1)
        i = j
    n1, n0 = len(pos), len(neg)
    return (rank_sum - n1 * (n1 + 1) / 2) / (n1 * n0)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    model, collate, _ = load(CKPT)
    ranks = json.loads(RANKS.read_text(encoding="utf-8"))
    rows = []
    for task in iter_split("val"):
        for step_no, st in enumerate(task["actions"]):
            if not st["pos_candidates"]:
                continue
            sid = f"{task['annotation_id']}_{st['action_uid']}"
            sr = ranks.get(sid, {})
            pos_ids = {c["backend_node_id"] for c in st["pos_candidates"]}
            cands = [c for c in st["pos_candidates"] + st["neg_candidates"] if sr.get(c["backend_node_id"], 10**9) < 50]
            by_id = index_html(st["cleaned_html"])
            items, is_pos = [], []
            for c in sorted(cands, key=lambda c: sr.get(c["backend_node_id"], 10**9)):
                d = describe(c, by_id)
                if d:
                    items.append(d)
                    is_pos.append(c["backend_node_id"] in pos_ids)
            if not any(is_pos):
                continue
            target = items[is_pos.index(True)]
            pos_labels = {l.lower() for (r, l), p in zip(items, is_pos) if p}
            absent = [it for it, p in zip(items, is_pos) if not p and it[1].lower() not in pos_labels]
            if len(absent) < 5:
                continue
            rng = random.Random(int(hashlib.md5(sid.encode()).hexdigest()[:8], 16))
            command = make_step_command(task["action_reprs"][step_no], st["operation"]["op"],
                                        st["operation"]["value"], target, rng)
            instruction = make_instruction(command, task["action_reprs"][:step_no])
            rows.append({"sample_id": sid, "command": command,
                         "present": signals(model, collate, instruction, items, command),
                         "absent": signals(model, collate, instruction, absent, command)})
            if len(rows) % 100 == 0:
                print(f"  {len(rows)} steps", flush=True)

    out = {"steps": len(rows)}
    print(f"\n{len(rows)} val steps, each scored present and absent")
    for sig in ("conf", "logit", "words") + (("not_none",) if VIRTUAL else ()):
        pos = [r["present"][sig] for r in rows]
        neg = [r["absent"][sig] for r in rows]
        thr = sorted(neg)[int(0.95 * (len(neg) - 1))]          # <= 5% of absent steps above it
        recall = sum(s > thr for s in pos) / len(pos)
        out[sig] = {"auroc": auroc(pos, neg), "threshold_5pct_false_found": thr, "found_rate_present": recall,
                    "false_found_at_tau": (sum(s >= CAL["thresholds"]["0.05"][0] for s in neg) / len(neg)) if sig == "conf" else None}
        print(f"  {sig:5}: AUROC {out[sig]['auroc']:.3f} | threshold for <= 5% false 'found': {thr:.3f} "
              f"-> finds {recall:.1%} of present")
    print(f"  conf at the act threshold {CAL['thresholds']['0.05'][0]:.3f}: false 'found' on absent steps "
          f"{out['conf']['false_found_at_tau']:.1%}")
    (CKPT.parent.parent / "absence_study.json").write_text(json.dumps({"summary": out, "rows": rows}), encoding="utf-8")


if __name__ == "__main__":
    main()
