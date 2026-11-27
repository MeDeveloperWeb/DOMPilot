"""E31: controlled check. Force JW Player into playing + user-inactive (controls hidden), confirm
CC is hidden, then wake: visible synchronously? after 50 / 150 ms? First wake vs later wakes."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT
from runtime import UA
from playwright.sync_api import sync_playwright

VIS = "() => [...document.querySelectorAll('[aria-label=\"Closed Captions\"]')].some(e => e.getBoundingClientRect().width > 1)"
DEF = _JS_COLLECT.replace("return globalThis.__dompilotCollect(start || 0);", "return 0;")
STATE = "() => { const c = (document.querySelector('.jwplayer') || {}).className || ''; return [c.includes('jw-state-playing'), c.includes('jw-flag-user-inactive')]; }"
WAKE_THEN = """async (ms) => { const n = globalThis.__dompilotWake(); const vis = () => (%s)();
  const sync = vis(); await new Promise(r => setTimeout(r, ms)); return [n, sync, vis()]; }""" % VIS

def idle(page, fr):
    for _ in range(40):
        playing, inactive = fr.evaluate(STATE)
        if not playing:
            fr.evaluate("() => { try { jwplayer().setMute(true); jwplayer().play(); } catch (e) {} }")
        if playing and inactive and not fr.evaluate(VIS):
            return True
        page.wait_for_timeout(500)
    return False

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(5000)
    fr = next(f for f in page.frames if "megaplay" in f.url)
    fr.evaluate(DEF, 0)
    print("start state (playing, inactive), CC visible:", fr.evaluate(STATE), fr.evaluate(VIS), flush=True)
    for k, ms in enumerate([50, 50, 150, 0, 150]):
        ok = idle(page, fr)
        n, sync, later = fr.evaluate(WAKE_THEN, ms)
        print(f"state {fr.evaluate(STATE)}", flush=True)
        print(f"wake #{k + 1}: hidden before={ok}  videos={n}  visible sync={sync}  after {ms} ms={later}", flush=True)
    b.close()
