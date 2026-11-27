"""E31: what does plan_run's first snapshot (1 s after load) contain vs. 10 s later?"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import extract
from runtime import UA
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2"])
    for trial in range(2):
        page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
        for t in (1, 4, 10):
            page.wait_for_timeout(1000 if t == 1 else (3000 if t == 4 else 6000))
            els = extract(page)
            fr = [e.label for e in els if e.frame]
            print(f"trial {trial} t={t:2}s: {len(els)} elements, from frames {len(fr)}:", fr[:8], flush=True)
        page.close()
    b.close()
