"""E31: does the FIRST wake on a fresh player fail, and does a second wake right after fix it?"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT
from runtime import UA
from playwright.sync_api import sync_playwright

VIS = "() => [...document.querySelectorAll('[aria-label=\"Closed Captions\"]')].some(e => e.getBoundingClientRect().width > 1)"
DEF = _JS_COLLECT.replace("return globalThis.__dompilotCollect(start || 0);", "return 0;")   # define only

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    for trial in range(2):
        page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(6000)
        fr = next(f for f in page.frames if "megaplay" in f.url)
        fr.evaluate(DEF, 0)
        print(f"trial {trial}: idle {fr.evaluate(VIS)}", end=" | ")
        for k in range(3):
            print(f"wake{k + 1}: {fr.evaluate('() => (globalThis.__dompilotWake(), 0)')} sync={fr.evaluate(VIS)}", end=" ")
            page.wait_for_timeout(150)
            print(f"+150ms={fr.evaluate(VIS)}", end=" | ")
        print()
        page.close()
    b.close()
