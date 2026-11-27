"""E31: isolate why panel actInPage fails on JW's Thai item: the wake before it? el.click() at the end?"""
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract, locate
from runtime import UA
from playwright.sync_api import sync_playwright

ACT = re.search(r"function actInPage\(.*?\n}\n", (ROOT / "extension" / "panel.js").read_text(encoding="utf-8"), re.S).group(0)
CUR = "() => { try { const j = jwplayer(); return j.getCaptionsList()[j.getCurrentCaptions()].label; } catch (e) { return 'n/a'; } }"
SEQ = """const r = el.getBoundingClientRect(); const o = { bubbles: true, cancelable: true, composed: true,
  view: window, button: 0, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2, pointerType: 'mouse', pointerId: 1, isPrimary: true };
  el.dispatchEvent(new PointerEvent('pointerdown', o)); el.dispatchEvent(new MouseEvent('mousedown', o));
  el.dispatchEvent(new PointerEvent('pointerup', o)); el.dispatchEvent(new MouseEvent('mouseup', o));"""
VARIANTS = {
    "panel actInPage": None,
    "seq + el.click()": "(el) => { " + SEQ + " el.click(); }",
    "seq + dispatch click": "(el) => { " + SEQ + " el.dispatchEvent(new MouseEvent('click', o)); }",
    "wake + seq + dispatch": "(el) => { globalThis.__dompilotWake(); " + SEQ + " el.dispatchEvent(new MouseEvent('click', o)); }",
    "seq only (no click)": "(el) => { " + SEQ + " }",
}

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    for name, js in VARIANTS.items():
        page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(5000)
        cc = next(e for e in extract(page) if e.label == "Closed Captions")
        locate(page, cc).evaluate("el => el.click()"); page.wait_for_timeout(600)
        thai = next(e for e in extract(page) if e.label == "Thai")
        fr = next(f for f in page.frames if f.url == thai.frame)
        if js is None:
            idx = re.search(r'"(\d+)"', thai.selector).group(1)
            fr.evaluate(f"([i]) => {{ {ACT}; return actInPage(i, 'CLICK', '', false); }}", [idx])
        else:
            fr.locator(thai.selector).evaluate(js)
        page.wait_for_timeout(800)
        print(f"{name:22} -> {fr.evaluate(CUR)}", flush=True)
        page.close()
    b.close()
