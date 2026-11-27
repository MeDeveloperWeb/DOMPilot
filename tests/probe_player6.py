"""E31: how long after the script-made mouse events do JW Player's controls appear?"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT
from runtime import UA
from playwright.sync_api import sync_playwright

TIMED = """async (ms) => { globalThis.__dompilotWake();
  if (ms < 0) await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  else if (ms > 0) await new Promise(r => setTimeout(r, ms));
  return [...document.querySelectorAll('[aria-label="Closed Captions"]')].some(e => e.getBoundingClientRect().width > 1); }"""

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(6000)
    fr = next(f for f in page.frames if "megaplay" in f.url)
    fr.evaluate(_JS_COLLECT, 0)                     # defines __dompilotWake in the frame
    for ms in [0, -1, 20, 50, 100, 200, 0, 50, 100]:
        page.wait_for_timeout(5000)                 # idle again
        print(f"wait {'2 rAF' if ms < 0 else str(ms) + ' ms':7} -> CC visible: {fr.evaluate(TIMED, ms)}")
    b.close()
