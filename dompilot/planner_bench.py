r"""
E12: DOMPilot on REAL planner commands (not our templates), offline on Mind2Web val steps.

    .venv\Scripts\python dompilot\planner_bench.py --steps 120

For each sampled val step: the planner (claude -p, same prompt as planner.py) sees the goal,
the steps done so far (gold history) and the page's top-50 candidate elements, and writes the
next command (+ the element number it means). Then DOMPilot reads that command over the same
candidates. Scored with the official rules (element = any acceptable element; "OP value" F1).

Measures (paired, same steps):
  planner_elem_ok   planner's own element choice is right   (slow "System 2" grounding)
  agree             DOMPilot picked the element the planner meant
  dp_elem_ok/dp_step_ok   DOMPilot right on the planner's command
  syn_step_ok       DOMPilot right on our synthetic command (from official_val_top50_step.jsonl)
  sl_keeps_planner  word-overlap shortlist (whole page, k=50) keeps the planner's element
Writes checkpoints/run4/checkpoints/planner_bench.jsonl (resumable: done steps are skipped).
"""

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import clean, describe, index_html                       # noqa: E402
from official_eval import RANKS, action_f1, action_string, iter_split, run_model  # noqa: E402
from data_prep import make_instruction                                   # noqa: E402
from planner import SYSTEM, ask_planner                                  # noqa: E402
from predict import load                                                 # noqa: E402
from shortlist import shortlist                                          # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CKPT = ROOT / "checkpoints" / "run4" / "checkpoints" / "best.pt"
OUT = CKPT.parent / "planner_bench.jsonl"
SYN = CKPT.parent / "official_val_top50_step.jsonl"


def page_lines(items):
    width = max(len(r) for r, _ in items)
    return [f'[{i}] {r.ljust(width)} "{l}"' for i, (r, l) in enumerate(items)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=120)
    ap.add_argument("--planner-model", default="haiku")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    syn = {json.loads(l)["sample_id"]: json.loads(l) for l in open(SYN, encoding="utf-8")}
    ranks = json.loads(RANKS.read_text(encoding="utf-8"))
    # sample steps the synthetic run could score (right element labelled and in the top 50)
    pool = sorted(s for s, r in syn.items() if "pred_idx" in r)
    picked = set(random.Random(0).sample(pool, min(args.steps, len(pool))))
    done = {json.loads(l)["sample_id"] for l in open(OUT, encoding="utf-8")} if OUT.exists() else set()
    print(f"{len(picked)} steps sampled, {len(picked & done)} already done", flush=True)

    model, collate, _ = load(CKPT)
    with open(OUT, "a", encoding="utf-8") as f:
        for task in iter_split("val"):
            for step_no, st in enumerate(task["actions"]):
                sid = f"{task['annotation_id']}_{st['action_uid']}"
                if sid not in picked or sid in done:
                    continue
                sr = ranks.get(sid, {})
                by_id = index_html(st["cleaned_html"])
                doc_pos = {b: i for i, b in enumerate(by_id)}
                pos_ids = {c["backend_node_id"] for c in st["pos_candidates"]}
                every = sorted(st["pos_candidates"] + st["neg_candidates"],
                               key=lambda c: doc_pos.get(c["backend_node_id"], 10**9))
                whole, whole_ids = [], []
                for c in every:
                    d = describe(c, by_id)
                    if d:
                        whole.append(d)
                        whole_ids.append(c["backend_node_id"])
                top = [i for i, b in enumerate(whole_ids) if sr.get(b, 10**9) < 50]   # page order
                items, ids = [whole[i] for i in top], [whole_ids[i] for i in top]
                lines = page_lines(items)

                goal = clean(task["confirmed_task"])
                history = task["action_reprs"][:step_no]
                shown = "\n".join(f'[{i}] {r} "{l}"' for i, (r, l) in enumerate(items))
                prompt = (f"Goal: {goal}\n\nPage: {task['website']} (part of the page: {len(items)} "
                          f"most relevant interactive elements)\nElements:\n{shown}\n\nSteps done so far:\n"
                          + ("\n".join(f"{i}. {h}" for i, h in enumerate(history, 1)) or "none"))
                plan, secs = ask_planner(prompt, args.planner_model)
                command = plan.get("command", "").strip()
                p_el = plan.get("element")
                rec = {"sample_id": sid, "task_id": task["annotation_id"], "command": command,
                       "planner_done": bool(plan.get("done")), "planner_element": p_el,
                       "planner_s": round(secs, 1), "gold": action_string(st["operation"]["op"], st["operation"]["value"]),
                       "syn_step_ok": syn[sid]["step_ok"], "syn_elem_ok": syn[sid]["elem_ok"]}
                rec["planner_elem_ok"] = int(p_el is not None and 0 <= p_el < len(ids) and ids[p_el] in pos_ids)
                if command and not plan.get("done"):
                    instr = make_instruction(command, history)
                    action, order, _, _ = run_model(model, collate, instr, lines)
                    t = action["target"]
                    pred = action_string(action["op"], action["value"])
                    f1 = action_f1(pred, rec["gold"])
                    rec.update(dp_pred=pred, dp_label=items[t][1][:60], dp_conf=action["confidence"],
                               dp_elem_ok=int(ids[t] in pos_ids), dp_f1=round(f1, 3),
                               dp_step_ok=int(ids[t] in pos_ids and f1 == 1.0),
                               agree=int(p_el is not None and p_el == t))
                    # does the free whole-page shortlist keep the element the planner meant?
                    if p_el is not None and 0 <= p_el < len(ids):
                        keep = shortlist(command, page_lines(whole), 50)
                        rec["sl_keeps_planner"] = int(whole_ids.index(ids[p_el]) in keep)
                else:
                    rec.update(dp_elem_ok=0, dp_step_ok=0, dp_f1=0.0, agree=0)
                f.write(json.dumps(rec) + "\n")
                f.flush()
                print(f"  {rec['planner_s']:4.1f}s  plan ok {rec['planner_elem_ok']} | DOMPilot ok {rec['dp_step_ok']} "
                      f"agree {rec['agree']} | {command[:70]}", flush=True)

    recs = [json.loads(l) for l in open(OUT, encoding="utf-8")]
    n = len(recs)
    mean = lambda k: sum(r.get(k, 0) for r in recs) / n
    print(f"\n{n} steps | planner element right {mean('planner_elem_ok'):.3f} | DOMPilot on planner commands: "
          f"element {mean('dp_elem_ok'):.3f}, step {mean('dp_step_ok'):.3f}, agrees with planner {mean('agree'):.3f} | "
          f"DOMPilot on synthetic commands (same steps): step {mean('syn_step_ok'):.3f}")
    kept = [r["sl_keeps_planner"] for r in recs if "sl_keeps_planner" in r]
    if kept:
        print(f"shortlist keeps the planner's element: {sum(kept) / len(kept):.3f} ({len(kept)} steps)")


if __name__ == "__main__":
    main()
