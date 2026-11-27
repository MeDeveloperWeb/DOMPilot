"""E31: fresh page per trial; wait until JW is playing + user-inactive; count the collector's items
(wake disabled) before, right after a wake in the SAME call, and after a delay."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT
from runtime import UA
from playwright.sync_api import sync_playwright

NOWAKE = _JS_COLLECT.replace("  globalThis.__dompilotWake();", "  // (wake off for this probe)")
assert NOWAKE != _JS_COLLECT
STATE = "() => { const c = (document.querySelector('.jwplayer') || {}).className || ''; return [c.includes('jw-state-playing'), c.includes('jw-flag-user-inactive')]; }"
TRIAL = """async ([ms, src]) => { const collect = eval(src); const before = collect(0).length;
  globalThis.__dompilotWake(); const sync = collect(0).length;
  await new Promise(r => setTimeout(r, ms)); return [before, sync, collect(0).length]; }"""

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    for ms in [0, 50, 150, 400]:
        page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(5000)
        fr = next(f for f in page.frames if "megaplay" in f.url)
        fr.evaluate(NOWAKE, 0)                                  # defines __dompilotWake
        for _ in range(30):
            if fr.evaluate(STATE) == [True, True]:
                break
            fr.evaluate("() => { try { jwplayer().setMute(true); jwplayer().play(); } catch (e) {} }")
            page.wait_for_timeout(500)
        st = fr.evaluate(STATE)
        print(f"delay {ms:3} ms | state {st} | items before / right after wake / after delay:",
              fr.evaluate(TRIAL, [ms, NOWAKE]), flush=True)
        page.close()
    b.close()
