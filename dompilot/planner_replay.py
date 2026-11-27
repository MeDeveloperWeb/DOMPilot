r"""
H25 check: replay E12's 120 REAL planner commands (checkpoints/run4/checkpoints/planner_bench.jsonl)
against any checkpoint, on exactly the same candidate lists. No LLM calls.

    .venv\Scripts\python dompilot\planner_replay.py checkpoints/run4/checkpoints/best.pt
    .venv\Scripts\python dompilot\planner_replay.py checkpoints/run6/checkpoints/best.pt

agree   = DOMPilot picked the element the planner said it meant
elem_ok = DOMPilot's element is one of Mind2Web's right answers
Writes <ckpt dir>/planner_replay.jsonl (per step) for paired comparisons.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import describe, index_html, make_instruction            # noqa: E402
from official_eval import RANKS, iter_split, run_model                   # noqa: E402
from predict import load                                                 # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "checkpoints" / "run4" / "checkpoints" / "planner_bench.jsonl"


def main():
    ckpt = Path(sys.argv[1])
    sys.stdout.reconfigure(encoding="utf-8")
    bench = {json.loads(l)["sample_id"]: json.loads(l) for l in open(BENCH, encoding="utf-8")}
    ranks = json.loads(RANKS.read_text(encoding="utf-8"))
    model, collate, _ = load(ckpt)
    out = []
    for task in iter_split("val"):
        for step_no, st in enumerate(task["actions"]):
            sid = f"{task['annotation_id']}_{st['action_uid']}"
            b = bench.get(sid)
            if b is None or not b["command"] or b["planner_done"]:
                continue
            sr = ranks.get(sid, {})
            by_id = index_html(st["cleaned_html"])
            doc_pos = {k: i for i, k in enumerate(by_id)}
            pos_ids = {c["backend_node_id"] for c in st["pos_candidates"]}
            every = sorted(st["pos_candidates"] + st["neg_candidates"], key=lambda c: doc_pos.get(c["backend_node_id"], 10**9))
            items, ids = [], []
            for c in every:                                # same construction as planner_bench.py
                d = describe(c, by_id)
                if d and sr.get(c["backend_node_id"], 10**9) < 50:
                    items.append(d)
                    ids.append(c["backend_node_id"])
            width = max(len(r) for r, _ in items)
            lines = [f'[{i}] {r.ljust(width)} "{l}"' for i, (r, l) in enumerate(items)]
            action, _, _, _ = run_model(model, collate, make_instruction(b["command"], task["action_reprs"][:step_no]), lines)
            t = action["target"]
            p = b["planner_element"]
            out.append({"sample_id": sid, "command": b["command"], "agree": int(p is not None and p == t),
                        "elem_ok": int(ids[t] in pos_ids), "planner_ok": b["planner_elem_ok"],
                        "pick": items[t][1][:50], "confidence": action["confidence"]})
    n = len(out)
    pr = [r for r in out if r["planner_ok"]]
    print(f"{ckpt}: {n} planner commands | agrees with planner {sum(r['agree'] for r in out) / n:.3f} | "
          f"element right {sum(r['elem_ok'] for r in out) / n:.3f} | when the planner was right: "
          f"element right {sum(r['elem_ok'] for r in pr) / len(pr):.3f} ({len(pr)} steps)")
    with open(ckpt.parent / "planner_replay.jsonl", "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
