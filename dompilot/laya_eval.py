r"""
H27: laya-browser vs DOMPilot v1 on the SAME Mind2Web candidates (official protocol, CPU).

    .venv\Scripts\python dompilot\laya_eval.py --splits test_task,test_website,test_domain --kinds step,goal --limit-tasks 25
    .venv\Scripts\python dompilot\laya_eval.py --planner          (E12's 120 real planner commands; val = laya saw it)

Candidates, order, step commands and scoring are exactly official_eval.score_step's (top-50 ranker
candidates, ranker order, same seeded step command), so every record pairs with v1's record of the
same sample_id (checkpoints/run4/checkpoints/official_<split>_top50[_step].jsonl) -> McNemar.

laya-browser picks the operation and the element; it never writes values ("a small LLM supplies the
value"). TYPE / SELECT values come from v1's value head run on laya's element alone (what the runtime
does when an element is chosen for it, Runtime.decide_on) -> step success = laya element + laya op + v1 value.

  elem_ok    laya's own answer (DONE / BLOCKED / WAIT / SCROLL = no element = wrong)
  elem_ok_fb laya forced to act: best p(op) * p(element | op) over element operations
Contamination: laya-browser trained on Mind2Web *train* (our val and the planner set come from it);
the official test splits were not in its training data.
"""
import argparse
import hashlib
import json
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import clean, describe, index_html, make_instruction, make_step_command   # noqa: E402
from laya_adapter import decide                                                          # noqa: E402
from laya_model import load_laya                                                         # noqa: E402
from official_eval import RANKS, action_f1, action_string, iter_split, run_model, summarise   # noqa: E402
from predict import load                                                                 # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LAYA_DIR = ROOT / "checkpoints" / "laya-browser"
V1_DIR = ROOT / "checkpoints" / "run4" / "checkpoints"
BENCH = V1_DIR / "planner_bench.jsonl"


def page_text(html_root_el) -> str:
    return " ".join(" ".join(html_root_el.itertext()).split())[:6000]


def candidates(step, step_ranks, order="ranker"):
    """official_eval.score_step's candidate list (top-50) -> items, ids, pos_ids, by_id, options."""
    in_top = lambda c: step_ranks.get(c["backend_node_id"], 10**9) < 50
    pos = [c for c in step["pos_candidates"] if in_top(c)]
    cands = pos + [c for c in step["neg_candidates"] if in_top(c)]
    by_id = index_html(step["cleaned_html"])
    if order == "ranker":
        cands.sort(key=lambda c: step_ranks.get(c["backend_node_id"], 10**9))
    else:                                              # planner_bench.py: document order
        doc = {b: i for i, b in enumerate(by_id)}
        cands.sort(key=lambda c: doc.get(c["backend_node_id"], 10**9))
    items, ids, options = [], [], {}
    for c in cands:
        d = describe(c, by_id)
        if d is not None:
            if d[0] == "select":
                el = by_id[c["backend_node_id"]]
                opts = [clean(" ".join(o.itertext())) for o in el.iter("option")]
                options[len(items)] = [o for o in opts if o][:8]
            items.append(d)
            ids.append(c["backend_node_id"])
    return items, ids, {c["backend_node_id"] for c in pos}, by_id, options


def lines_of(items):
    width = max(len(r) for r, _ in items)
    return [f'[{i}] {r.ljust(width)} "{l}"' for i, (r, l) in enumerate(items)]


def score_step(task, step_no, ranks, laya, v1, kind):
    step = task["actions"][step_no]
    sid = f"{task['annotation_id']}_{step['action_uid']}"
    rec = {"sample_id": sid, "task_id": task["annotation_id"], "website": task["website"], "step": step_no,
           "gold": action_string(step["operation"]["op"], step["operation"]["value"]), "gold_op": step["operation"]["op"]}

    def fail(cause):
        rec.update(elem_ok=0, elem_ok_fb=0, op_ok=0, f1=0.0, step_ok=0, cause=cause)
        return rec

    if not step["pos_candidates"]:
        return fail("no_positive")
    step_ranks = ranks.get(sid, {})
    if not any(step_ranks.get(c["backend_node_id"], 10**9) < 50 for c in step["pos_candidates"]):
        return fail("not_in_topk")
    items, ids, pos_ids, by_id, options = candidates(step, step_ranks)
    if not any(i in pos_ids for i in ids):
        return fail("positive_unlabelled")
    lines = lines_of(items)
    if kind == "goal":
        head = clean(task["confirmed_task"])
    else:                                              # same seeded command as official_eval
        target = next(items[i] for i, b in enumerate(ids) if b in pos_ids)
        rng = random.Random(int(hashlib.md5(sid.encode()).hexdigest()[:8], 16))
        head = make_step_command(task["action_reprs"][step_no], step["operation"]["op"],
                                 step["operation"]["value"], target, rng)
        rec["instruction"] = head
    root = next(iter(by_id.values())).getroottree().getroot() if by_id else None
    r = decide(laya, items, head, task["action_reprs"][:step_no], url=f"https://{task['website']}.com/",
               title=task["website"], text=page_text(root) if root is not None else "", options=options)

    def value_for(t, op):
        if op == "CLICK":
            return ""
        action, _, _, _ = run_model(v1[0], v1[1], make_instruction(head, task["action_reprs"][:step_no]), [lines[t]])
        return action["value"]

    t, op = r["target"], r["op"]
    elem_ok = int(t is not None and ids[t] in pos_ids)
    pred = action_string(op, value_for(t, op)) if t is not None else op
    f1 = action_f1(pred, rec["gold"]) if t is not None else 0.0
    tf = r["fallback_target"]
    order = sorted(range(len(items)), key=lambda j: -r["elem_p"][j])
    rec.update(elem_ok=elem_ok, elem_ok_fb=int(ids[tf] in pos_ids), op_pred=op, op_ok=int(op == step["operation"]["op"]),
               f1=round(f1, 4), step_ok=int(elem_ok and f1 == 1.0), pred=pred, pred_idx=t, fb_idx=tf,
               pos_idx=[i for i, b in enumerate(ids) if b in pos_ids], our_pos_rank=next(k for k, j in enumerate(order) if ids[j] in pos_ids),
               confidence=round(r["confidence"], 4), p_op=round(r["p_op"], 4), p_target=round(r["p_target"], 4),
               n_cands=len(items), ms=r["ms"],
               cause="ok" if elem_ok and f1 == 1.0 else (f"said_{op}" if t is None else "wrong_element" if not elem_ok else "wrong_action"))
    return rec


def mcnemar(a: list, b: list):
    """Exact two-sided McNemar on paired 0/1 lists -> (laya-only wins, v1-only wins, p)."""
    x = sum(1 for p, q in zip(a, b) if p and not q)
    y = sum(1 for p, q in zip(a, b) if q and not p)
    n, k = x + y, min(x, y)
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n) if n else 1.0
    return x, y, p


def compare(recs, split, kind):
    v1_file = V1_DIR / f"official_{split}_top50{'_step' if kind == 'step' else ''}.jsonl"
    if not v1_file.exists():
        return
    v1 = {json.loads(l)["sample_id"]: json.loads(l) for l in open(v1_file, encoding="utf-8")}
    pairs = [(r, v1[r["sample_id"]]) for r in recs if r["sample_id"] in v1]
    sv = summarise([q for _, q in pairs])
    print(f"  v1 on the same {len(pairs)} steps: macro element {sv['macro_element_acc']:.3f} | "
          f"step success {sv['macro_step_success']:.3f} | median {sv['median_ms']:.0f} ms")
    for key in ("elem_ok", "step_ok"):
        x, y, p = mcnemar([r[key] for r, _ in pairs], [q[key] for _, q in pairs])
        print(f"  paired {key}: laya-only right {x}, v1-only right {y}, McNemar p = {p:.3g}")


def run_split(split, kind, ranks, laya, v1, limit, resume):
    tag = f"official_{split}_top50" + ("_step" if kind == "step" else "") + (f"_first{limit}" if limit else "")
    out = LAYA_DIR / f"{tag}.jsonl"
    recs, done = [], set()
    if resume and out.exists():
        old = [json.loads(l) for l in open(out, encoding="utf-8")]
        last = old[-1]["task_id"] if old else None
        done = {r["task_id"] for r in old if r["task_id"] != last}
        recs = [r for r in old if r["task_id"] in done]
    t0 = time.time()
    with open(out, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
        for n, task in enumerate(iter_split(split), 1):
            if task["annotation_id"] not in done:
                for step_no in range(len(task["actions"])):
                    rec = score_step(task, step_no, ranks, laya, v1, kind)
                    recs.append(rec)
                    f.write(json.dumps(rec) + "\n")
                f.flush()
                s = summarise(recs)
                print(f"  {split} {kind}: {n} tasks, {len(recs)} steps | macro elem {s['macro_element_acc']:.3f} "
                      f"step {s['macro_step_success']:.3f} | {time.time() - t0:.0f}s", flush=True)
            if limit and n >= limit:
                break
    s = summarise(recs)
    scored = [r for r in recs if "our_pos_rank" in r]
    s.update(split=split, kind=kind, model=str(LAYA_DIR),
             micro_element_acc_forced=sum(r["elem_ok_fb"] for r in recs) / len(recs),
             op_acc_when_scored=sum(r["op_ok"] for r in scored) / max(1, len(scored)),
             said={k: sum(1 for r in scored if r["cause"] == k) for k in {r["cause"] for r in scored} if k.startswith("said_")})
    (LAYA_DIR / f"{tag}.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    print(f"\n{split}, {kind}: {s['tasks']} tasks, {s['steps']} steps | macro element {s['macro_element_acc']:.3f} | "
          f"step success {s['macro_step_success']:.3f} | forced element (micro) {s['micro_element_acc_forced']:.3f} | "
          f"median {s['median_ms']:.0f} ms | said {s['said']}")
    compare(recs, split, kind)


def planner_mode(laya):
    """planner_replay.py for laya: E12's real planner commands, same candidate lists (document order)."""
    bench = {json.loads(l)["sample_id"]: json.loads(l) for l in open(BENCH, encoding="utf-8")}
    ranks = json.loads(RANKS.read_text(encoding="utf-8"))
    out = []
    for task in iter_split("val"):
        for step_no, st in enumerate(task["actions"]):
            sid = f"{task['annotation_id']}_{st['action_uid']}"
            b = bench.get(sid)
            if b is None or not b["command"] or b["planner_done"]:
                continue
            items, ids, pos_ids, by_id, options = candidates(st, ranks.get(sid, {}), order="document")
            root = next(iter(by_id.values())).getroottree().getroot()
            r = decide(laya, items, b["command"], task["action_reprs"][:step_no], url=f"https://{task['website']}.com/",
                       title=task["website"], text=page_text(root), options=options)
            t = r["target"] if r["target"] is not None else r["fallback_target"]
            out.append({"sample_id": sid, "command": b["command"], "agree": int(b["planner_element"] == t),
                        "elem_ok": int(ids[t] in pos_ids), "planner_ok": b["planner_elem_ok"], "op": r["op"],
                        "acted": int(r["target"] is not None), "pick": items[t][1][:50], "ms": r["ms"]})
            print(f"  {len(out)}: {b['command'][:60]!r} -> {r['op']} {items[t][1][:30]!r} agree {out[-1]['agree']}", flush=True)
    n = len(out)
    pr = [r for r in out if r["planner_ok"]]
    print(f"laya-browser: {n} planner commands | agrees with planner {sum(r['agree'] for r in out) / n:.3f} | "
          f"element right {sum(r['elem_ok'] for r in out) / n:.3f} | when the planner was right {sum(r['elem_ok'] for r in pr) / len(pr):.3f} "
          f"| acted itself {sum(r['acted'] for r in out)}/{n}")
    with open(LAYA_DIR / "planner_replay.jsonl", "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    v1 = {json.loads(l)["sample_id"]: json.loads(l) for l in open(V1_DIR / "planner_replay.jsonl", encoding="utf-8")}
    pairs = [(r, v1[r["sample_id"]]) for r in out if r["sample_id"] in v1]
    for key in ("agree", "elem_ok"):
        x, y, p = mcnemar([r[key] for r, _ in pairs], [q[key] for _, q in pairs])
        print(f"  paired vs v1 {key}: laya-only {x}, v1-only {y}, McNemar p = {p:.3g}")


def main():
    global LAYA_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits", default="test_task")
    ap.add_argument("--kinds", default="step")
    ap.add_argument("--limit-tasks", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--planner", action="store_true")
    ap.add_argument("--ckpt", default=str(LAYA_DIR), help="a Laya folder (laya-browser or a fine-tune)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    LAYA_DIR = Path(args.ckpt)
    laya = load_laya(LAYA_DIR)
    if args.planner:
        return planner_mode(laya)
    v1 = load(V1_DIR / "best.pt")[:2]
    ranks = json.loads(RANKS.read_text(encoding="utf-8"))
    for kind in args.kinds.split(","):
        for split in args.splits.split(","):
            run_split(split, kind, ranks, laya, v1, args.limit_tasks, args.resume)


if __name__ == "__main__":
    main()
