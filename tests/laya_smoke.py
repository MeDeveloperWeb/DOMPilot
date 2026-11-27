"""Smoke test: laya-browser loads on CPU and picks sensible elements on a toy page (RESEARCH H27).

    .venv\\Scripts\\python tests\\laya_smoke.py
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from laya_model import load_laya  # noqa: E402

t = time.time()
m = load_laya(ROOT / "checkpoints" / "laya-browser")
print(f"loaded in {time.time() - t:.1f} s, {sum(p.numel() for p in m.parameters()) / 1e6:.0f}M params")
page = {"url": "https://books.toscrape.com/", "title": "All products | Books to Scrape",
        "text": "Books to Scrape We love being scraped! Home All products Travel Mystery",
        "actions": [{"id": "e1", "kind": "click", "node": 1, "label": "Travel", "role": "link"},
                    {"id": "e2", "kind": "click", "node": 2, "label": "Mystery", "role": "link"},
                    {"id": "e3", "kind": "click", "node": 3, "label": "Add to basket", "role": "button"},
                    {"id": "e4", "kind": "fill", "node": 4, "label": "Search", "role": "textbox"}]}
for goal in ["open the Travel category", "type poetry into the search box", "add the book to the basket"]:
    for _ in range(2):                                   # 2nd run = warm timing
        t = time.time()
        d = m.decide(page, goal=goal, history=[])
    print(f"{goal!r:40} -> {d['operation']:9} {d['action'] and d['action']['label']!r:16} "
          f"conf {d['confidence']:.2f}  {time.time() - t:.2f} s")
