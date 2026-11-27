"""Where does Laya's time go on CPU, and what makes it faster? (RESEARCH E29)

    .venv\\Scripts\\python tests\\laya_speed.py

One practice page (books.toscrape.com, ~70 elements -> shortlist 50), the same commands, 3 timed runs each:
  A  as the runtime does now (op given -> 1 question; 1,200 chars of page text)
  B  page text cut to 300 chars
  D  B + shortlist 25 instead of 50
  C  B + dynamic int8 weights for the encoder's Linear layers (torch.ao quantize_dynamic)
Prints median ms per decision, sequence length, and whether the pick stays the same as A.
"""
import statistics
import sys
import time
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract  # noqa: E402
from live_eval import UA  # noqa: E402
from runtime import Runtime  # noqa: E402

COMMANDS = ["open Travel", "open Poetry", "click next", "open A Light in the Attic", "type poetry into the search box"]


def bench(rt, els, text, label, ref=None):
    rt.page_url, rt.page_title, rt.page_text = "https://books.toscrape.com/", "All products | Books to Scrape", text
    times, picks = [], []
    for c in COMMANDS:
        for i in range(3):
            t0 = time.perf_counter()
            r = rt.decide(None, c, els)
            if i:
                times.append((time.perf_counter() - t0) * 1000)
        picks.append(r["element"].label)
    same = "" if ref is None else f" | same picks as A: {sum(a == b for a, b in zip(picks, ref))}/{len(ref)}"
    print(f"{label:34} median {statistics.median(times):6.0f} ms/decision{same}", flush=True)
    return picks


def main():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(user_agent=UA)
        pg.goto("https://books.toscrape.com/", wait_until="domcontentloaded")
        els = extract(pg)
        text = " ".join(pg.inner_text("body").split())
        b.close()
    print(f"{len(els)} elements on the page, torch threads {torch.get_num_threads()}")
    rt = Runtime()
    ref = bench(rt, els, text, "A fp32, 1200 chars text")
    bench(rt, els, text[:300], "B fp32, 300 chars text", ref)
    import runtime
    runtime.SHORTLIST_K = 25
    bench(rt, els, text[:300], "D fp32, 300 chars, shortlist 25", ref)
    runtime.SHORTLIST_K = 50
    # the decision head's nn.TransformerEncoderLayer fast path breaks on quantized Linear -> encoder only
    torch.ao.quantization.quantize_dynamic(rt.laya.encoder, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
    bench(rt, els, text[:300], "C int8 encoder, 300 chars text", ref)


if __name__ == "__main__":
    main()
