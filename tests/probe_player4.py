"""E31 diagnostic part 4: which script-made events (if any) wake JW Player?"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT
from runtime import UA
from playwright.sync_api import sync_playwright

TRY = """(variant) => {
  const v = [...document.querySelectorAll('video')][0]; const r = v.getBoundingClientRect();
  const x = r.x + r.width / 2, y = r.y + r.height / 2;
  const jw = document.querySelector('.jwplayer');
  const tgt = variant.endsWith('jw') ? jw : (document.elementFromPoint(x, y) || v);
  const o = { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y, view: window,
              pointerType: 'mouse', pointerId: 1, isPrimary: true };
  if (variant.startsWith('pointer')) for (const t of ['pointerover', 'pointerenter', 'pointermove', 'pointermove'])
      { o.clientX += 3; tgt.dispatchEvent(new PointerEvent(t, o)); }
  if (variant.startsWith('mouse')) for (const t of ['mouseover', 'mouseenter', 'mousemove', 'mousemove'])
      { o.clientX += 3; tgt.dispatchEvent(new MouseEvent(t, o)); }
  if (variant.startsWith('key')) { jw.focus(); jw.dispatchEvent(new KeyboardEvent('keydown', {key: 'Shift', bubbles: true})); }
  if (variant.startsWith('focus')) { const b = document.querySelector('.jw-icon-playback, .jw-display-icon-container [role=button]'); b && b.focus(); }
  return tgt.className.toString().slice(0, 60); }"""

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(6000)
    fr = next(f for f in page.frames if "megaplay" in f.url)
    for variant in ["pointer-target", "pointer-jw", "mouse-target", "mouse-jw", "key-jw", "focus"]:
        page.mouse.move(5, 5); page.wait_for_timeout(4500)          # let it go idle again
        idle = len(fr.evaluate(_JS_COLLECT))
        tgt = fr.evaluate(TRY, variant); page.wait_for_timeout(300)
        print(f"{variant:15} idle={idle} -> {len(fr.evaluate(_JS_COLLECT))} items  (target {tgt})")
    b.close()
