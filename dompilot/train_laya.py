r"""
Fine-tune Laya (laya-browser v19s) on DOMPilot's data - RESEARCH H28. Runs on a Kaggle GPU.

    python train_laya.py --laya <laya-browser dir> --data <dir with laya_train/val.jsonl> --out <dir>
    python train_laya.py ... --limit 8 --epochs 1 --device cpu          (local smoke test)

Each example = two of Laya's own typed questions, in exactly the format it reads at runtime
(laya_adapter.make_page -> laya_model.build_request -> LayaBrowserModel._sequence):
  1. "operation" (CLICK / TYPE_TEXT / SELECT / DONE / BLOCKED / WAIT / SCROLL_*)  -> gold op
  2. "<op>_target" (the elements that op can act on)                             -> gold element
Loss = cross-entropy on both (raw scores; the temperature is refitted on val afterwards).
Token embeddings frozen (197M of the 322M params; saves GPU memory, the vocabulary needs no change).
Best epoch = highest val element accuracy on step commands (what the plan language sends).
"""
import argparse
import json
import math
import random
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

import torch
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent))
from laya_adapter import ROLE, filled_from, history_of, make_page         # noqa: E402
from laya_model import build_request, load_laya                           # noqa: E402

OP = {"CLICK": "CLICK", "TYPE": "TYPE_TEXT", "SELECT": "SELECT"}
KIND = {"CLICK": "click", "TYPE": "fill", "SELECT": "select"}


def questions_for(ex, model):
    """-> [(ids, markers, gold_index, name)] for the operation and target questions, or [] if unusable."""
    items, t = ex["items"], ex["target"]
    page = make_page(items, ex["url"], ex["title"], ex["text"], filled=filled_from(ex["history"]))
    kind = KIND[ex["op"]]
    if not any(a.get("node") == t and a["kind"] == kind for a in page["actions"]):
        # the gold element must offer the gold operation (a typed-into div, a clicked <select>):
        # laya-browser's own Mind2Web converter does the same
        role, label = items[t]
        extra = {"node": t, "label": label, "role": ROLE.get(role, "generic"), "id": f"{kind}:{t}", "kind": kind}
        if kind == "fill":
            extra.update(value="", current_value="")
        if kind == "select":
            extra.update(value=label, label=f"{label} → {label}", current_value="")
        at = next(i for i, a in enumerate(page["actions"]) if a.get("node") == t)
        page["actions"].insert(at, extra)
    state, qs, targets, _ = build_request(page, ex["goal"], history_of(ex["history"]), model.config.page_text_chars)
    lop = OP[ex["op"]]
    gold_key = next(k for k, a in targets[lop].items() if a["node"] == t)
    out = []
    for name, gold in (("operation", lop), (lop.lower() + "_target", gold_key)):
        keys = list(qs[name]["criteria"])
        if len(keys) > model.config.max_options:
            return []
        ids, markers = model._sequence(state, qs[name])
        g = keys.index(gold)
        if g >= len(markers):                     # gold option cut off by max_len
            return []
        out.append((ids, markers, g, name))
    return out


def batches(seqs, size, shuffle, rng):
    order = list(range(len(seqs)))
    if shuffle:
        rng.shuffle(order)
        # bucket by length inside windows of 50 batches: less padding, still random
        win = size * 50
        order = [i for w in range(0, len(order), win) for i in sorted(order[w:w + win], key=lambda j: len(seqs[j][0]))]
        chunks = [order[i:i + size] for i in range(0, len(order), size)]
        rng.shuffle(chunks)
        return chunks
    order.sort(key=lambda j: len(seqs[j][0]))
    return [order[i:i + size] for i in range(0, len(order), size)]


def collate(seqs, idx, pad_id, device):
    L = max(len(seqs[i][0]) for i in idx)
    K = max(len(seqs[i][1]) for i in idx)
    ids = torch.full((len(idx), L), pad_id, dtype=torch.long)
    att = torch.zeros((len(idx), L), dtype=torch.long)
    mpos = torch.zeros((len(idx), K), dtype=torch.long)
    mmask = torch.zeros((len(idx), K), dtype=torch.bool)
    gold = torch.tensor([seqs[i][2] for i in idx])
    for r, i in enumerate(idx):
        s, m = seqs[i][0], seqs[i][1]
        ids[r, :len(s)] = torch.tensor(s)
        att[r, :len(s)] = 1
        mpos[r, :len(m)] = torch.tensor(m)
        mmask[r, :len(m)] = True
    qtype = torch.zeros(len(idx), dtype=torch.long)          # every question is a "choice"
    return [x.to(device) for x in (ids, att, mpos, mmask, qtype, gold)]


@torch.no_grad()
def evaluate(model, seqs, meta, device, amp, batch):
    """Per kind: element accuracy (target question, op given = plan language), op accuracy, both right."""
    model.eval()
    pad = model.tokenizer.pad_token_id
    right, logits_gold = {}, []
    for idx in batches(seqs, batch, False, None):
        ids, att, mpos, mmask, qt, gold = collate(seqs, idx, pad, device)
        with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=amp):
            lg = model(ids, att, mpos, mmask, qt).float()
        pred = lg.argmax(-1)
        for r, i in enumerate(idx):
            right[i] = int(pred[r] == gold[r])
            k = int(mmask[r].sum())
            logits_gold.append((lg[r, :k].cpu(), int(gold[r])))
    by = defaultdict(lambda: defaultdict(list))
    for i, (ex_no, name) in enumerate(meta):
        by[ex_no][name] = right[i]
    res = defaultdict(lambda: defaultdict(list))
    for ex_no, d in by.items():
        kind = EX_KIND[ex_no]
        ok_t = d.get("target", 0)
        ok_op = d.get("operation", 0)
        res[kind]["element"].append(ok_t)
        res[kind]["op"].append(ok_op)
        res[kind]["both"].append(ok_t and ok_op)
    model.train()
    return {k: {m: round(sum(v) / len(v), 4) for m, v in d.items()} | {"n": len(d["element"])} for k, d in res.items()}, logits_gold


def fit_temperature(logits_gold):
    best = (1e9, 1.0)
    for t in [x / 20 for x in range(10, 161)]:
        nll = sum(-F.log_softmax(lg / t, -1)[g].item() for lg, g in logits_gold) / len(logits_gold)
        best = min(best, (nll, t))
    return best[1], best[0]


EX_KIND = {}


def build(rows, model, offset):
    seqs, meta, skipped = [], [], 0
    for n, ex in enumerate(rows):
        qs = questions_for(ex, model)
        if not qs:
            skipped += 1
            continue
        EX_KIND[offset + n] = ex["kind"]
        for ids, markers, g, name in qs:
            seqs.append((ids, markers, g))
            meta.append((offset + n, "operation" if name == "operation" else "target"))
    return seqs, meta, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--laya", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--batch", type=int, default=4, help="sequences per micro-batch")
    ap.add_argument("--accum", type=int, default=4, help="micro-batches per optimizer step")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--format", choices=("short", "full"), default="short",
                    help="E50: full = the input base Laya reads at runtime (rules text, 1200 chars of page text)")
    args = ap.parse_args()
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    device = torch.device(args.device if torch.cuda.is_available() or args.device == "cpu" else "cpu")
    amp = device.type == "cuda"
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    model = load_laya(args.laya).to(device)
    # RESEARCH E29: short input = no rules text, 300 chars of page text (~40% fewer tokens on CPU).
    # E50: E49 trained short and did not beat base Laya on unseen steps -> option to keep the full input.
    if args.format == "short":
        model.config.short_format, model.config.page_text_chars = True, 300
    model.encoder.embeddings.tok_embeddings.weight.requires_grad_(False)
    if amp:
        model.encoder.gradient_checkpointing_enable()
    load = lambda f: [json.loads(l) for l in open(Path(args.data) / f, encoding="utf-8")]
    train_rows, val_rows = load("laya_train.jsonl"), load("laya_val.jsonl")
    if args.limit:
        train_rows, val_rows = train_rows[:args.limit], val_rows[:args.limit]
    t0 = time.time()
    tr, tr_meta, tr_skip = build(train_rows, model, 0)
    va, va_meta, va_skip = build(val_rows, model, 10**7)
    lens = sorted(len(s[0]) for s in tr)
    print(f"train {len(train_rows)} examples -> {len(tr)} questions (skipped {tr_skip}) | val {len(val_rows)} -> "
          f"{len(va)} (skipped {va_skip}) | tokens median {lens[len(lens) // 2]} max {lens[-1]} | {time.time() - t0:.0f}s", flush=True)

    params = [p for p in model.parameters() if p.requires_grad]
    print(f"trainable {sum(p.numel() for p in params) / 1e6:.0f}M of {sum(p.numel() for p in model.parameters()) / 1e6:.0f}M")
    opt = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.01)
    steps = args.epochs * math.ceil(len(tr) / (args.batch * args.accum))
    warm = max(1, steps // 20)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / warm) * max(0.0, (steps - s) / max(1, steps - warm)))
    scaler = torch.amp.GradScaler("cuda", enabled=amp)

    res, _ = evaluate(model, va, va_meta, device, amp, args.batch * 2)
    print(f"epoch 0 (laya-browser as downloaded): {json.dumps(res)}", flush=True)
    history = [{"epoch": 0, **res}]
    best = -1.0
    pad = model.tokenizer.pad_token_id
    model.train()
    for ep in range(1, args.epochs + 1):
        t0, tot, n = time.time(), 0.0, 0
        bs = batches(tr, args.batch, True, rng)
        for b, idx in enumerate(bs):
            ids, att, mpos, mmask, qt, gold = collate(tr, idx, pad, device)
            with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=amp):
                lg = model(ids, att, mpos, mmask, qt)
            loss = F.cross_entropy(lg.float(), gold) / args.accum
            scaler.scale(loss).backward()
            tot, n = tot + loss.item() * args.accum, n + 1
            if (b + 1) % args.accum == 0 or b + 1 == len(bs):
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(params, 1.0)
                scaler.step(opt)
                scaler.update()
                opt.zero_grad(set_to_none=True)
                sched.step()
            if (b + 1) % 200 == 0:
                print(f"  epoch {ep} batch {b + 1}/{len(bs)} loss {tot / n:.4f} | {time.time() - t0:.0f}s", flush=True)
        res, lg_gold = evaluate(model, va, va_meta, device, amp, args.batch * 2)
        score = res.get("step", res.get("goal", {})).get("element", 0.0)
        print(f"epoch {ep}: train loss {tot / max(1, n):.4f} | {time.time() - t0:.0f}s | val {json.dumps(res)}", flush=True)
        history.append({"epoch": ep, "train_loss": round(tot / max(1, n), 4), **res})
        if score > best:
            best = score
            temp, nll = fit_temperature(lg_gold)
            save(model, args.laya, out, temp, args.format)
            print(f"  saved (val step-command element {score:.4f}); temperature {temp:.2f} (val NLL {nll:.4f})", flush=True)
        (out / "train_log.json").write_text(json.dumps(history, indent=2), encoding="utf-8")


def save(model, laya_dir, out, temperature, fmt="short"):
    from safetensors.torch import save_file
    state = {k: v.detach().to("cpu", torch.float16).contiguous() for k, v in model.state_dict().items()}
    save_file(state, str(out / "model.safetensors"))
    cfg = json.loads((Path(laya_dir) / "config.json").read_text(encoding="utf-8"))
    cfg["temperature"] = [temperature, 1.0, 1.0]
    if fmt == "short":
        cfg["short_format"], cfg["page_text_chars"] = True, 300
    else:
        cfg["short_format"] = False                     # page_text_chars stays the base config's (1200)
    cfg["dompilot_finetune"] = "train_laya.py (RESEARCH H28)"
    (out / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    for sub in ("tokenizer", "encoder"):
        if (Path(laya_dir) / sub).exists() and not (out / sub).exists():
            shutil.copytree(Path(laya_dir) / sub, out / sub)


if __name__ == "__main__":
    main()
