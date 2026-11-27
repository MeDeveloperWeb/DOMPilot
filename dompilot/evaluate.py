r"""
Score a checkpoint on a JSONL file and save every wrong prediction for inspection.

    .venv\Scripts\python dompilot\evaluate.py --ckpt checkpoints/run2/checkpoints/best.pt --data data/val.jsonl --kind step

Writes <out>/errors.jsonl: one line per failed example with what the model chose vs the answer.
"""

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import decode, to_device                                       # noqa: E402
from predict import load                                                  # noqa: E402
from train import read_jsonl, value_ok                                    # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def classify(ex: dict, p: dict) -> str:
    """Name the first thing that went wrong."""
    if p["target"] != ex["target"]:
        gold = ex["elements"][ex["target"]].split(" ", 1)[1].strip()
        chosen = ex["elements"][p["target"]].split(" ", 1)[1].strip()
        g_label = gold.split('"', 1)[1] if '"' in gold else gold
        c_label = chosen.split('"', 1)[1] if '"' in chosen else chosen
        if g_label.lower() == c_label.lower():
            return "element: same label, other role"
        return "element: wrong element"
    if p["op"] != ex["op"]:
        return f"op: {ex['op']} -> {p['op']}"
    gold, pred = ex["value"].strip().lower(), p["value"].strip().lower()
    if pred and pred in gold:
        return "value: too short"
    if gold and gold in pred:
        return "value: too long"
    return "value: different"


@torch.no_grad()
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--data", default=str(ROOT / "data" / "val.jsonl"))
    ap.add_argument("--kind", default="", help="goal | step (default: all)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    rows = [e for e in read_jsonl(Path(args.data)) if not args.kind or e.get("kind") == args.kind]
    if args.limit:
        rows = rows[: args.limit]
    model, collate, _ = load(Path(args.ckpt))
    out_dir = Path(args.out or Path(args.ckpt).parent)
    errors, causes = [], Counter()
    n = ok = 0
    t0 = time.time()

    for i in range(0, len(rows), args.batch):
        chunk = rows[i: i + args.batch]
        batch = collate(chunk)
        out = model(to_device(batch, "cpu"))
        for ex, p in zip(chunk, decode(out, batch, [e["instruction"] for e in chunk])):
            n += 1
            typed = ex["op"] in ("TYPE", "SELECT")
            good = (p["target"] == ex["target"] and p["op"] == ex["op"]
                    and (not typed or value_ok(p["value"], ex["value"])))
            if good:
                ok += 1
                continue
            cause = classify(ex, p)
            causes[cause] += 1
            errors.append({"cause": cause, "kind": ex.get("kind"), "website": ex["website"],
                           "instruction": ex["instruction"],
                           "gold": {"element": ex["elements"][ex["target"]], "op": ex["op"], "value": ex["value"]},
                           "pred": {"element": ex["elements"][p["target"]], "op": p["op"], "value": p["value"],
                                    "confidence": p["confidence"]}})
        if (i // args.batch) % 20 == 0:
            print(f"  {n}/{len(rows)}  step_success {ok / n:.3f}  ({time.time() - t0:.0f}s)", flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"errors_{args.kind or 'all'}.jsonl"
    with open(out_dir / name, "w", encoding="utf-8") as f:
        for e in errors:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"\nstep_success {ok / n:.3f}  ({ok}/{n})")
    print("errors by cause:")
    for c, k in causes.most_common():
        print(f"  {k:4}  {c}")
    print("saved", out_dir / name)


if __name__ == "__main__":
    main()
