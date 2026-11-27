"""E31: which caption tracks does each episode's player offer? (JW Player API in the player frame)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from runtime import UA
from playwright.sync_api import sync_playwright

TRACKS = "() => { try { return jwplayer().getCaptionsList().map(c => c.label); } catch (e) { return null; } }"
sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2"])
    for url in sys.argv[1:]:
        page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(7000)
        found = [t for f in page.frames[1:] for t in [f.evaluate(TRACKS) if not f.is_detached() else None] if t]
        print(url.split("/watch/")[1], "->", found, flush=True)
        page.close()
    b.close()
