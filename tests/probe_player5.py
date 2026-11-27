"""E31 check: with the new frame-aware extractor, does the EXTENSION's own actInPage (script-made
click, copied from panel.js) open JW Player's captions menu and switch to Thai?"""
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract
from runtime import UA
from playwright.sync_api import sync_playwright

ACT = re.search(r"function actInPage\(.*?\n}\n", (ROOT / "extension" / "panel.js").read_text(encoding="utf-8"), re.S).group(0)

def act_like_panel(page, el):
    fr = next(f for f in page.frames if f.url == el.frame) if el.frame else page.main_frame
    local = el.selector                                    # extension: frame-local index; here the stamp
    idx = re.search(r'"(\d+)"', local).group(1)
    return fr.evaluate(f"([i]) => {{ {ACT}; return actInPage(i, 'CLICK', '', false); }}", [idx])

sys.stdout.reconfigure(encoding="utf-8")
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2", "--autoplay-policy=no-user-gesture-required"])
    page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(6000)
    els = extract(page)
    print(f"{len(els)} elements, {sum(1 for e in els if e.frame)} from frames:",
          [e.label for e in els if e.frame][:12])
    cc = next(e for e in els if e.label == "Closed Captions")
    page.wait_for_timeout(5000)                            # controls hide again meanwhile
    print("click CC ->", act_like_panel(page, cc)); page.wait_for_timeout(700)
    els = extract(page)
    print("now in frames:", [e.label for e in els if e.frame])
    thai = next((e for e in els if e.label == "Thai"), None)
    if thai:
        print("click Thai ->", act_like_panel(page, thai)); page.wait_for_timeout(700)
        fr = next(f for f in page.frames if f.url == thai.frame)
        print("JW current captions:", fr.evaluate("""() => { try { const j = jwplayer();
            return j.getCaptionsList()[j.getCurrentCaptions()].label; } catch (e) { return 'n/a ' + e; } }"""))
    b.close()
