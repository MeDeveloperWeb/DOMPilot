"""E31: which click makes JW Player switch captions to Thai? (a) el.click() - what panel.js does,
(b) script-made pointer/mouse down+up+click, (c) Playwright's real mouse click."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import extract, locate
from runtime import UA
from playwright.sync_api import sync_playwright

CUR = """() => { try { const j = jwplayer(); return j.getCaptionsList()[j.getCurrentCaptions()].label; }
               catch (e) { return 'n/a'; } }"""
FULL = """(el) => { const r = el.getBoundingClientRect(); const o = { bubbles: true, cancelable: true,
  composed: true, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2, view: window, button: 0,
  pointerType: 'mouse', pointerId: 1, isPrimary: true };
  el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new MouseEvent('mousedown', o));
  el.dispatchEvent(new PointerEvent('pointerup', o)); el.dispatchEvent(new MouseEvent('mouseup', o));
  el.dispatchEvent(new MouseEvent('click', o)); }"""

def find(page, label):
    return next((e for e in extract(page) if e.label == label), None)

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    for how in ["el.click", "pointer sequence", "playwright click"]:
        page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(5000)
        cc = find(page, "Closed Captions")
        locate(page, cc).evaluate("el => el.click()"); page.wait_for_timeout(600)
        thai = find(page, "Thai")
        fr = next(f for f in page.frames if f.url == thai.frame)
        before = fr.evaluate(CUR)
        loc = locate(page, thai)
        if how == "el.click":
            loc.evaluate("el => el.click()")
        elif how == "pointer sequence":
            loc.evaluate(FULL)
        else:
            loc.click(timeout=5000)
        page.wait_for_timeout(800)
        print(f"{how:17} captions {before} -> {fr.evaluate(CUR)}", flush=True)
        page.close()
    b.close()
