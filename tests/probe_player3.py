"""E31 diagnostic part 3: do SCRIPT-MADE mouse events wake JW Player (the extension cannot move the
real mouse)? And what does clicking "Closed Captions" reveal?"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT
from runtime import UA
from playwright.sync_api import sync_playwright

WAKE = """() => { let n = 0;
  for (const v of document.querySelectorAll('video')) {
    const r = v.getBoundingClientRect(); if (r.width < 200 || r.height < 100) continue;
    const x = r.x + r.width / 2, y = r.y + r.height / 2;
    const t = document.elementFromPoint(x, y) || v;
    for (const type of ['pointerover', 'pointerenter', 'mouseover', 'pointermove', 'mousemove'])
      t.dispatchEvent(new (type.startsWith('pointer') ? PointerEvent : MouseEvent)(type,
        { bubbles: true, cancelable: true, clientX: x + n, clientY: y, view: window }));
    n++; }
  return n; }"""

def labels(fr):
    return [it["label"] for it in fr.evaluate(_JS_COLLECT)]

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(6000)
    fr = next(f for f in page.frames if "megaplay" in f.url)
    print("idle:", labels(fr))
    print("wake ->", fr.evaluate(WAKE), "videos;", "same call+collect:",
          len(fr.evaluate("() => { (" + WAKE + ")(); return 1; }") and labels(fr)))
    print("after synthetic wake:", labels(fr))
    page.wait_for_timeout(4000)
    print("4 s later:", len(labels(fr)), "items")
    fr.evaluate(WAKE)
    cc = fr.locator('[aria-label="Closed Captions"]').first
    print("CC visible:", cc.is_visible())
    cc.click(timeout=5000)
    page.wait_for_timeout(800)
    print("after CC click:", labels(fr))
    b.close()
