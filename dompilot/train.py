r"""
DOMPilot training (Phase 3). Same script runs on laptop CPU and Kaggle GPU.

Sanity check on CPU (model must memorise a few examples -> code is correct):
    .venv\Scripts\python dompilot\train.py --limit 16 --epochs 30 --batch 4 --lr 1e-4 --eval-on-train

Real training (Kaggle GPU):
    python dompilot/train.py --data <folder with train.jsonl, val.jsonl> --out checkpoints
"""

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import torch
from torch.utils.data import DataLoader

sys.path.insert(0, str(Path(__file__).resolve().parent))   # so "import model" works from any folder
from model import (DEFAULT_ENCODER, MAX_LEN, OPS, Collator, DOMPilot, compute_loss,  # noqa: E402
                   decode, load_tokenizer, to_device)

ROOT = Path(__file__).resolve().parent.parent


def read_jsonl(path: Path, limit: int = 0) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            rows.append(json.loads(line))
            if limit and len(rows) >= limit:
                break
    return rows


def value_ok(pred: str, gold: str) -> bool:
    return pred.strip().lower() == gold.strip().lower()


@torch.no_grad()
def evaluate(model, loader, device, amp: bool) -> dict:
    """Mind2Web-style step metrics on a labelled set: overall, and per instruction kind."""
    model.eval()
    counts = {}                                             # kind -> running totals

    def add(kind, e_ok, o_ok, typed, v_ok):
        c = counts.setdefault(kind, dict(n=0, elem=0, op=0, typed=0, typed_ok=0, step=0))
        c["n"] += 1; c["elem"] += e_ok; c["op"] += o_ok
        c["typed"] += typed; c["typed_ok"] += typed and v_ok
        c["step"] += e_ok and o_ok and v_ok

    for batch_examples, batch in loader:
        batch = to_device(batch, device)
        with torch.autocast(device_type=device.type, enabled=amp):
            out = model(batch)                              # uses its OWN predicted target
        preds = decode(out, batch, [ex["instruction"] for ex in batch_examples])
        for ex, p in zip(batch_examples, preds):
            e_ok = p["target"] == ex["target"]
            o_ok = p["op"] == ex["op"]
            typed = ex["op"] in ("TYPE", "SELECT")
            v_ok = (o_ok and value_ok(p["value"], ex["value"])) if typed else True
            add("all", e_ok, o_ok, typed, v_ok)
            add(ex.get("kind", "goal"), e_ok, o_ok, typed, v_ok)
    model.train()

    def summary(c):
        return {"element_acc": c["elem"] / c["n"], "op_acc": c["op"] / c["n"],
                "value_acc": c["typed_ok"] / max(c["typed"], 1), "step_success": c["step"] / c["n"]}

    metrics = summary(counts["all"])
    metrics["examples"] = counts["all"]["n"]
    metrics["by_kind"] = {k: summary(c) for k, c in counts.items() if k != "all"}
    return metrics


def main() -> None:
    ap = argparse.ArgumentParser(description="Train DOMPilot")
    ap.add_argument("--data", default=str(ROOT / "data"), help="folder with train.jsonl and val.jsonl")
    ap.add_argument("--out", default=str(ROOT / "checkpoints"))
    ap.add_argument("--encoder", default=DEFAULT_ENCODER)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch", type=int, default=8, help="examples per batch (each = ~41 pairs)")
    ap.add_argument("--lr", type=float, default=5e-5, help="encoder + element head (pretrained)")
    ap.add_argument("--head-lr", type=float, default=1e-3, help="op + value heads (start random)")
    ap.add_argument("--max-len", type=int, default=MAX_LEN)
    ap.add_argument("--limit", type=int, default=0, help="use only the first N train examples")
    ap.add_argument("--val-limit", type=int, default=0, help="use only the first N val examples")
    ap.add_argument("--eval-on-train", action="store_true", help="evaluate on the train subset (overfit test)")
    ap.add_argument("--log-every", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    amp = device.type == "cuda"                          # fp16 mixed precision on GPU only
    print(f"device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if amp else ""))

    data = Path(args.data)
    train = read_jsonl(data / "train.jsonl", args.limit)
    val = train if args.eval_on_train else read_jsonl(data / "val.jsonl", args.val_limit)
    print(f"train: {len(train)} examples | eval: {len(val)} examples"
          + (" (same as train)" if args.eval_on_train else ""))

    tokenizer = load_tokenizer(args.encoder)
    collate = Collator(tokenizer, args.max_len)
    pair = lambda exs: (exs, collate(exs))              # keep raw examples next to tensors
    train_loader = DataLoader(train, batch_size=args.batch, shuffle=True, collate_fn=pair)
    val_loader = DataLoader(val, batch_size=args.batch, shuffle=False, collate_fn=pair)

    model = DOMPilot(args.encoder).to(device)
    # The encoder is pretrained -> small steps. The heads start random -> bigger steps,
    # otherwise they barely move while the encoder is being gently adjusted.
    head_params = [p for n, p in model.named_parameters() if n.startswith(("op_head", "value_head"))]
    head_ids = {id(p) for p in head_params}
    base_params = [p for p in model.parameters() if id(p) not in head_ids]
    optimizer = torch.optim.AdamW([{"params": base_params, "lr": args.lr},
                                   {"params": head_params, "lr": args.head_lr}], weight_decay=0.01)
    total_steps = args.epochs * len(train_loader)
    warmup = max(1, int(0.1 * total_steps))
    # learning rate: ramp up for 10% of steps, then decay linearly to 0
    schedule = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda s: min((s + 1) / warmup, max(0.0, (total_steps - s) / max(1, total_steps - warmup))))
    scaler = torch.amp.GradScaler("cuda", enabled=amp)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    config = {"encoder": args.encoder, "max_len": args.max_len, "ops": OPS}
    best = -1.0
    step = 0
    print(f"{args.epochs} epochs x {len(train_loader)} batches = {total_steps} steps")

    for epoch in range(1, args.epochs + 1):
        t0 = time.time()
        running = {"loss": 0.0, "elem": 0.0, "op": 0.0, "span": 0.0}
        for _, batch in train_loader:
            batch = to_device(batch, device)
            with torch.autocast(device_type=device.type, enabled=amp):
                out = model(batch, use_rows=batch["gold_rows"])    # teacher forcing
                losses = compute_loss(out, batch)
            optimizer.zero_grad()
            scaler.scale(losses["loss"]).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            schedule.step()
            step += 1

            running["loss"] += losses["loss"].item()
            for k in ("elem", "op", "span"):
                running[k] += losses[k]
            if step % args.log_every == 0:
                avg = {k: v / args.log_every for k, v in running.items()}
                print(f"  step {step}/{total_steps}  loss {avg['loss']:.3f}  "
                      f"(elem {avg['elem']:.3f}  op {avg['op']:.3f}  span {avg['span']:.3f})  "
                      f"lr {schedule.get_last_lr()[0]:.1e}/{schedule.get_last_lr()[1]:.1e}", flush=True)
                running = dict.fromkeys(running, 0.0)

        metrics = evaluate(model, val_loader, device, amp)
        took = time.time() - t0
        fmt = lambda m: "  ".join(f"{k} {m[k]:.3f}" for k in ("element_acc", "op_acc", "value_acc", "step_success"))  # noqa: E731
        print(f"epoch {epoch}: {fmt(metrics)}  ({took / 60:.1f} min)", flush=True)
        for kind, m in sorted(metrics["by_kind"].items()):
            print(f"   {kind:>5}: {fmt(m)}", flush=True)

        state = {"model": model.state_dict(), "config": config, "epoch": epoch, "metrics": metrics}
        torch.save(state, out_dir / "last.pt")
        if metrics["step_success"] > best:
            best = metrics["step_success"]
            torch.save(state, out_dir / "best.pt")
            print(f"  saved best.pt (step_success {best:.3f})")

    with open(out_dir / "config.json", "w") as f:
        json.dump({**config, "best_step_success": best}, f, indent=2)
    print("done. checkpoints in", out_dir)


if __name__ == "__main__":
    main()
