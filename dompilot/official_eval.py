r"""
Phase 4: score a checkpoint the way Mind2Web scores MindAct (official protocol), on CPU.

    # once: turn MindAct's ranker scores into a small file of top-50 ranks
    .venv\Scripts\python dompilot\official_eval.py --prepare-ranks

    # dev check on our own val tasks (any number of times)
    .venv\Scripts\python dompilot\official_eval.py --ckpt checkpoints/run3/checkpoints/best.pt --split val

    # official test splits: ONCE, on the frozen final model
    .venv\Scripts\python dompilot\official_eval.py --ckpt ... --split test_task

Protocol (copied from Mind2Web src/action_prediction/metric.py):
- Every step counts. A step whose right element was cleaned away, or is not among the
  top-k candidates of MindAct's DeBERTa ranker, scores 0.
- Candidates = elements the ranker put in its top k (default 50; --top-k 0 = whole page).
- Element correct = the chosen element is ANY of the step's positive elements.
- Action F1 = token-set F1 between "OP value" strings (case-sensitive, as official).
  Step success = element correct and F1 == 1. Task success = every step succeeds.
- Averaged per task first ("macro", what papers report), then over tasks; micro also shown.
- Instruction = task goal + previous actions (gold history), the "goal" kind in training.
  --kind step instead builds a step command per step (training templates, fixed seed per
  step): not an official number, but the runtime case (planner sends step commands).

Elements without a label are dropped, exactly like the live extractor does, so a step whose
only right answers are unlabelled scores 0. Test data stays on this machine (Mind2Web asks
not to redistribute it), so nothing here uploads anything.
"""

import argparse
import hashlib
import json
import pickle
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import (NUM_TRAIN_FILES, clean, describe, index_html,      # noqa: E402
                       is_val, make_instruction, make_step_command)
from model import decode                                                  # noqa: E402
from predict import is_virtual, load                                      # noqa: E402
VIRTUAL = False          # set in main(): v1.5 checkpoints get the done/none candidates too
from shortlist import has_overlap, shortlist                              # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DL_DIR = ROOT / "data" / "m2w_dl"                 # downloads (scores pkl, test.zip)
TEST_DIR = ROOT / "data" / "m2w_test"             # unzipped test splits (never uploaded)
RANKS = ROOT / "data" / "m2w_ranks_top50.json"    # {sample_id: {backend_node_id: rank}}, rank < 50
KEEP_RANK = 50


# ---------- MindAct ranks ----------

class _SafeUnpickler(pickle.Unpickler):
    """Load only plain data + numpy scalars/arrays; refuse any other code in the pickle."""
    ALLOWED = {("numpy.core.multiarray", "_reconstruct"), ("numpy._core.multiarray", "_reconstruct"),
               ("numpy.core.multiarray", "scalar"), ("numpy._core.multiarray", "scalar"),
               ("numpy", "ndarray"), ("numpy", "dtype"), ("builtins", "set"), ("builtins", "frozenset")}

    def find_class(self, module, name):
        if (module, name) in self.ALLOWED:
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"blocked global in pickle: {module}.{name}")


def prepare_ranks() -> None:
    """scores_all_data.pkl (245 MB, all splits) -> small JSON with only the top-50 ranks."""
    with open(DL_DIR / "scores_all_data.pkl", "rb") as f:
        data = _SafeUnpickler(f).load()
    ranks = data["ranks"]
    out = {sid: {str(b): int(r) for b, r in per.items() if int(r) < KEEP_RANK} for sid, per in ranks.items()}
    RANKS.write_text(json.dumps(out), encoding="utf-8")
    print(f"saved {RANKS}  ({len(out)} steps)")


# ---------- tasks ----------

def iter_split(split: str):
    """Yield (task, file) for a split: 'val' = our held-out train tasks; 'test_*' = official."""
    import ijson
    if split == "val":
        from huggingface_hub import hf_hub_download
        for n in range(NUM_TRAIN_FILES):
            path = hf_hub_download("osunlp/Mind2Web", f"data/train/train_{n}.json", repo_type="dataset")
            with open(path, "rb") as f:
                for task in ijson.items(f, "item", use_float=True):
                    if is_val(task["annotation_id"]):
                        yield task
    else:
        files = sorted((TEST_DIR / split).glob("*.json"))
        if not files:
            raise SystemExit(f"no files in {TEST_DIR / split} - unzip test.zip there first")
        for path in files:
            with open(path, "rb") as f:
                yield from ijson.items(f, "item", use_float=True)


# ---------- scoring ----------

def action_f1(pred: str, label: str) -> float:
    """Official Mind2Web calculate_f1: token-set F1, case-sensitive."""
    p, l = set(pred.strip().split()), set(label.strip().split())
    if not p and not l:
        return 1.0
    if not p or not l:
        return 0.0
    tp = len(p & l)
    if tp == 0:
        return 0.0
    precision, recall = tp / len(p), tp / len(l)
    return 2 * precision * recall / (precision + recall)


def action_string(op: str, value: str) -> str:
    return op if op == "CLICK" else f"{op} {value}".strip()


CHUNK = 64   # whole pages have ~580 elements: score them 64 at a time to keep RAM low


@torch.no_grad()
def run_model(model, collate, instruction: str, lines: list[str]):
    if len(lines) <= CHUNK:
        batch = collate([{"instruction": instruction, "elements": lines}])
        out = model(batch)
        action = decode(out, batch, [instruction])[0]
        elem_logits = out["elem_logits"][0].float()
    else:
        # Each (instruction, element) pair is encoded on its own, so scoring in chunks gives
        # the same element scores; then op + value come from the winning pair alone.
        parts = []
        for s in range(0, len(lines), CHUNK):
            b = collate([{"instruction": instruction, "elements": lines[s:s + CHUNK]}])
            parts.append(model(b)["elem_logits"][0].float())
        elem_logits = torch.cat(parts)
        t = int(elem_logits.argmax())
        batch = collate([{"instruction": instruction, "elements": [lines[t]]}])
        out = model(batch)
        action = decode(out, batch, [instruction])[0]
        action["target"] = t
        action["confidence"] = round(float(elem_logits.softmax(-1)[t])
                                     * float(out["op_logits"][0].float().softmax(-1).max()), 4)
    probs = elem_logits.softmax(-1)
    order = probs.argsort(descending=True).tolist()
    raw = {"elem_logits": [round(x, 3) for x in elem_logits.tolist()],   # for calibrate.py
           "op_logits": [round(x, 3) for x in out["op_logits"][0].float().tolist()]}
    return action, order, float(probs[action["target"]]), raw


def score_step(task, step_no, ranks, top_k, model, collate, kind="goal", shortlist_k=0):
    step = task["actions"][step_no]
    sid = f"{task['annotation_id']}_{step['action_uid']}"
    rec = {"sample_id": sid, "task_id": task["annotation_id"], "website": task["website"],
           "step": step_no, "gold": action_string(step["operation"]["op"], step["operation"]["value"])}

    def fail(cause, **extra):
        rec.update(elem_ok=0, f1=0.0, step_ok=0, cause=cause, **extra)
        return rec

    if not step["pos_candidates"]:
        return fail("no_positive")                     # removed by Mind2Web cleaning
    step_ranks = ranks.get(sid, {})
    in_topk = (lambda c: True) if top_k == 0 else (lambda c: step_ranks.get(c["backend_node_id"], 10**9) < top_k)
    pos = [c for c in step["pos_candidates"] if in_topk(c)]
    if not pos:
        return fail("not_in_topk")                     # ranker missed it: nobody could get it
    cands = pos + [c for c in step["neg_candidates"] if in_topk(c)]
    pos_ids = {c["backend_node_id"] for c in pos}

    by_id = index_html(step["cleaned_html"])
    # Order matters only for ties (duplicate labels score the same; argmax takes the first).
    # Top-k: ranker order (stage-1 pipeline). Whole page: document order, like the live
    # extractor - never "positives first", which would quietly win every tie.
    if top_k:
        cands.sort(key=lambda c: step_ranks.get(c["backend_node_id"], 10**9))
    else:
        doc_pos = {b: i for i, b in enumerate(by_id)}
        cands.sort(key=lambda c: doc_pos.get(c["backend_node_id"], 10**9))
    items, ids = [], []
    for c in cands:
        d = describe(c, by_id)
        if d is not None:
            items.append(d)
            ids.append(c["backend_node_id"])
    if not any(i in pos_ids for i in ids):
        return fail("positive_unlabelled", n_cands=len(items))
    width = max(len(role) for role, _ in items)
    lines = [f'[{i}] {role.ljust(width)} "{label}"' for i, (role, label) in enumerate(items)]

    if kind == "goal":
        head = clean(task["confirmed_task"])
    else:   # step command, as the planner would send it (same templates as training)
        target = next(items[i] for i, b in enumerate(ids) if b in pos_ids)
        rng = random.Random(int(hashlib.md5(sid.encode()).hexdigest()[:8], 16))
        head = make_step_command(task["action_reprs"][step_no], step["operation"]["op"],
                                 step["operation"]["value"], target, rng)
        rec["instruction"] = head
    instruction = make_instruction(head, task["action_reprs"][:step_no])
    if shortlist_k and len(lines) > shortlist_k and has_overlap(head, lines):
        # runtime first pass (shortlist.py): keep the k elements sharing most words
        keep = shortlist(head, lines, shortlist_k)
        if not any(ids[i] in pos_ids for i in keep):
            return fail("not_in_shortlist", n_cands=len(lines))
        items, ids = [items[i] for i in keep], [ids[i] for i in keep]
        width = max(len(role) for role, _ in items)
        lines = [f'[{i}] {role.ljust(width)} "{label}"' for i, (role, label) in enumerate(items)]
    if VIRTUAL:                                   # v1.5: same two lines as in training
        n = len(lines)
        lines = lines + [f'[{n}] done "the goal is already complete"', f'[{n + 1}] none "nothing on this page matches"']
        ids = ids + ["virtual:done", "virtual:none"]
    t0 = time.perf_counter()
    action, order, p_elem, raw = run_model(model, collate, instruction, lines)
    ms = (time.perf_counter() - t0) * 1000
    rec.update(raw, pos_idx=[i for i, b in enumerate(ids) if b in pos_ids], pred_idx=action["target"])

    elem_ok = int(ids[action["target"]] in pos_ids)
    pred = action_string(action["op"], action["value"])
    f1 = action_f1(pred, rec["gold"])
    pos_rank = next(r for r, i in enumerate(order) if ids[i] in pos_ids)   # our rank of best positive
    rec.update(elem_ok=elem_ok, f1=round(f1, 4), step_ok=int(elem_ok and f1 == 1.0),
               pred=pred, confidence=action["confidence"], p_elem=round(p_elem, 4),
               our_pos_rank=pos_rank, n_cands=len(lines), ms=round(ms, 1),
               cause="ok" if elem_ok and f1 == 1.0 else (
                   ids[action["target"]].replace("virtual:", "said_") if ids[action["target"]].startswith("virtual:")
                   else "wrong_element" if not elem_ok else "wrong_action"))
    return rec


def summarise(recs: list[dict]) -> dict:
    by_task = defaultdict(list)
    for r in recs:
        by_task[r["task_id"]].append(r)
    mean = lambda xs: sum(xs) / len(xs) if xs else 0.0
    macro = lambda key: mean([mean([r[key] for r in rs]) for rs in by_task.values()])
    scored = [r for r in recs if "our_pos_rank" in r]
    return {
        "steps": len(recs), "tasks": len(by_task),
        "macro_element_acc": macro("elem_ok"), "macro_action_f1": macro("f1"), "macro_step_success": macro("step_ok"),
        "micro_element_acc": mean([r["elem_ok"] for r in recs]),
        "micro_action_f1": mean([r["f1"] for r in recs]),
        "micro_step_success": mean([r["step_ok"] for r in recs]),
        "task_success": mean([all(r["step_ok"] for r in rs) for rs in by_task.values()]),
        "causes": dict(Counter(r["cause"] for r in recs)),
        # how often the right element is in OUR top-k (steps where it was a candidate at all)
        "our_recall": {k: mean([r["our_pos_rank"] < k for r in scored]) for k in (1, 5, 10)},
        "median_cands": statistics.median([r["n_cands"] for r in scored]) if scored else 0,
        "median_ms": statistics.median([r["ms"] for r in scored]) if scored else 0,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot: official Mind2Web-protocol evaluation (CPU)")
    ap.add_argument("--prepare-ranks", action="store_true")
    ap.add_argument("--ckpt")
    ap.add_argument("--split", default="val", help="val | test_task | test_website | test_domain")
    ap.add_argument("--top-k", type=int, default=50, help="MindAct candidates per step; 0 = whole page")
    ap.add_argument("--limit-tasks", type=int, default=0)
    ap.add_argument("--resume", action="store_true", help="continue a stopped run (same flags)")
    ap.add_argument("--int8", action="store_true", help="dynamic int8 quantization (RESEARCH E20)")
    ap.add_argument("--shortlist", type=int, default=0,
                    help="runtime first pass: keep K elements by word overlap (use with --top-k 0)")
    ap.add_argument("--kind", default="goal", choices=["goal", "step"],
                    help="goal = Mind2Web task goal (official); step = synthetic step command (runtime-like)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    if args.prepare_ranks:
        return prepare_ranks()
    if not args.ckpt:
        raise SystemExit("--ckpt is required")
    if args.top_k > KEEP_RANK:
        raise SystemExit(f"ranks file keeps only rank < {KEEP_RANK}")
    torch.set_num_threads(max(1, torch.get_num_threads()))

    ranks = json.loads(RANKS.read_text(encoding="utf-8")) if args.top_k else {}
    global VIRTUAL
    VIRTUAL = is_virtual(Path(args.ckpt))
    model, collate, _ = load(Path(args.ckpt), int8=args.int8)
    ckpt_dir = Path(args.ckpt).parent
    tag = f"official_{args.split}_top{args.top_k}" + ("_step" if args.kind == "step" else "") + (f"_sl{args.shortlist}" if args.shortlist else "") + ("_int8" if args.int8 else "") + (f"_first{args.limit_tasks}" if args.limit_tasks else "")
    out_jsonl = ckpt_dir / f"{tag}.jsonl"

    recs, t_start = [], time.time()
    done_tasks = set()
    if args.resume and out_jsonl.exists():
        # keep only whole tasks from the stopped run; redo a task that was cut half-way
        old = [json.loads(l) for l in open(out_jsonl, encoding="utf-8")]
        steps_seen = Counter(r["task_id"] for r in old)
        last = old[-1]["task_id"] if old else None
        done_tasks = {t for t in steps_seen if t != last}
        recs = [r for r in old if r["task_id"] in done_tasks]
        print(f"resuming: {len(done_tasks)} tasks / {len(recs)} steps already scored", flush=True)
    with open(out_jsonl, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
        for n, task in enumerate(iter_split(args.split), 1):
            if task["annotation_id"] in done_tasks:
                continue
            for step_no in range(len(task["actions"])):
                rec = score_step(task, step_no, ranks, args.top_k, model, collate, args.kind, args.shortlist)
                recs.append(rec)
                f.write(json.dumps(rec) + "\n")
            if n % 10 == 0:
                s = summarise(recs)
                print(f"  {n} tasks, {len(recs)} steps | macro step {s['macro_step_success']:.3f} "
                      f"elem {s['macro_element_acc']:.3f} | {time.time() - t_start:.0f}s", flush=True)
            if args.limit_tasks and n >= args.limit_tasks:
                break

    s = summarise(recs)
    s.update(split=args.split, top_k=args.top_k, kind=args.kind, ckpt=str(args.ckpt),
             eval_code=hashlib.md5(Path(__file__).read_bytes()).hexdigest()[:8])
    (ckpt_dir / f"{tag}.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    print(f"\n{args.split}, {args.kind}, top-{args.top_k or 'all'}:{s['tasks']} tasks, {s['steps']} steps")
    print(f"  macro  element {s['macro_element_acc']:.3f} | action F1 {s['macro_action_f1']:.3f} | "
          f"step success {s['macro_step_success']:.3f} | task success {s['task_success']:.3f}")
    print(f"  micro  element {s['micro_element_acc']:.3f} | action F1 {s['micro_action_f1']:.3f} | "
          f"step success {s['micro_step_success']:.3f}")
    print(f"  causes {s['causes']}")
    print(f"  our recall@1/5/10 (when gettable) {s['our_recall'][1]:.3f} / {s['our_recall'][5]:.3f} / "
          f"{s['our_recall'][10]:.3f} | median {s['median_cands']} candidates, {s['median_ms']:.0f} ms/step")
    print(f"saved {out_jsonl} and .json")


if __name__ == "__main__":
    main()
