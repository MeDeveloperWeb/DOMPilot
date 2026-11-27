"""E31 diagnostic part 2: collector output inside the player frame - idle, hovered, playing+hovered."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT
from runtime import UA
from playwright.sync_api import sync_playwright

LANGS = """() => [...document.querySelectorAll('.jw-settings-submenu-captions button, [class*=captions] button')]
             .map(b => b.getAttribute('aria-label') || b.textContent.trim())"""
STATE = "() => document.querySelector('.jwplayer') ? document.querySelector('.jwplayer').className : 'no .jwplayer'"

def dump(fr, when):
    items = fr.evaluate(_JS_COLLECT)
    print(f"\n== {when}: {len(items)} items | state: {fr.evaluate(STATE)[:160]}")
    for i, it in enumerate(items):
        print(f"   [{i}] {it['role']:7} {it['label']!r}")

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(6000)
    fr = next(f for f in page.frames if "megaplay" in f.url)
    print("caption tracks in DOM:", fr.evaluate(LANGS))
    dump(fr, "idle")
    ifr = page.locator("iframe").filter(has=page.locator("xpath=.")).first
    box = page.evaluate("""() => { const r = [...document.querySelectorAll('iframe')].sort((a,b) =>
        b.offsetWidth*b.offsetHeight - a.offsetWidth*a.offsetHeight)[0].getBoundingClientRect();
        return {x: r.x + r.width/2, y: r.y + r.height/2}; }""")
    page.mouse.move(box["x"], box["y"]); page.wait_for_timeout(800)
    dump(fr, "hovered")
    page.mouse.click(box["x"], box["y"]); page.wait_for_timeout(4000)
    dump(fr, "after click (play), mouse still")
    page.mouse.move(box["x"] + 30, box["y"] + 20); page.wait_for_timeout(600)
    dump(fr, "playing + mouse moved")
    page.wait_for_timeout(5000)
    dump(fr, "playing, mouse idle 5 s")
    b.close()
