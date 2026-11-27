r"""
Try the trained model on a live web page (CPU is fine).

    .venv\Scripts\python dompilot\predict.py https://github.com/login "type prakash into the username field"

Opens the page, extracts elements (extractor.py), runs the model once, prints
the typed action plus the top candidate elements with their probabilities.
Nothing is clicked or typed - this only shows what the model WOULD do.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_prep import make_instruction                                   # noqa: E402
from extractor import extract, normalize_url                                         # noqa: E402
from model import Collator, DOMPilot, decode, load_tokenizer             # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CKPT = ROOT / "checkpoints" / "run4" / "checkpoints" / "best.pt"   # DOMPilot v1


def load(ckpt_path: Path, int8: bool = False):
    """int8=True: dynamic int8 quantization of every Linear layer (CPU speed; RESEARCH E20)."""
    state = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    cfg = state["config"]
    model = DOMPilot(cfg["encoder"])
    model.load_state_dict(state["model"])
    model.eval()
    if int8:
        model = torch.ao.quantization.quantize_dynamic(model, {torch.nn.Linear}, dtype=torch.qint8)
    return model, Collator(load_tokenizer(cfg["encoder"]), cfg["max_len"]), state.get("metrics")


def is_virtual(ckpt_path: Path) -> bool:
    """v1.5+ checkpoints were trained with the virtual "done"/"none" candidates in every list
    (data_prep.VIRTUAL_DONE / VIRTUAL_NONE). Marked by dompilot.json next to the checkpoint."""
    marker = Path(ckpt_path).parent / "dompilot.json"
    return marker.exists() and bool(json.loads(marker.read_text(encoding="utf-8")).get("virtual"))


def element_lines(elements) -> list[str]:
    """Same text format as the training data (data_prep.build_example)."""
    width = max((len(e.role) for e in elements), default=4)
    return [f'[{i}] {e.role.ljust(width)} "{e.label}"' for i, e in enumerate(elements)]


@torch.no_grad()
def predict(model, collate, instruction: str, lines: list[str], top: int = 3):
    example = {"instruction": instruction, "elements": lines}
    batch = collate([example])
    out = model(batch)
    action = decode(out, batch, [instruction])[0]
    probs = out["elem_logits"][0].float().softmax(-1)
    best = probs.topk(min(top, len(lines)))
    ranking = [(int(i), float(p)) for p, i in zip(best.values, best.indices)]
    return action, ranking


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot: predict one action on a live page")
    ap.add_argument("url")
    ap.add_argument("instruction", help='e.g. "type Delhi into the origin field"')
    ap.add_argument("--ckpt", default=str(DEFAULT_CKPT))
    ap.add_argument("--top", type=int, default=3)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    from playwright.sync_api import sync_playwright

    t0 = time.perf_counter()
    model, collate, metrics = load(Path(args.ckpt))
    t_load = time.perf_counter() - t0

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-http2"])
        page = browser.new_page(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        )
        page.goto(normalize_url(args.url), wait_until="domcontentloaded")
        page.wait_for_timeout(1500)
        t1 = time.perf_counter()
        elements = extract(page)
        t_extract = time.perf_counter() - t1
        browser.close()

    if not elements:
        raise SystemExit("no interactive elements found on the page")

    instruction = make_instruction(args.instruction, [])      # same format as training
    lines = element_lines(elements)
    t2 = time.perf_counter()
    action, ranking = predict(model, collate, instruction, lines, args.top)
    t_model = time.perf_counter() - t2

    print(f"page: {args.url}  ({len(elements)} elements)")
    print(f"instruction: {args.instruction}")
    print("\nACTION:", json.dumps(action))
    print("target element:", lines[action["target"]])
    print(f"\ntop {len(ranking)} elements:")
    for i, p in ranking:
        print(f"  {p:6.1%}  {lines[i]}")
    print(f"\ntiming: model {t_model * 1000:.0f} ms | extract {t_extract * 1000:.0f} ms | "
          f"model load {t_load:.1f} s (once)")
    if metrics:
        print(f"checkpoint val step_success: {metrics['step_success']:.3f}")


if __name__ == "__main__":
    main()
