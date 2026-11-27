"""E31: replay run 1's failing lines on the live page with the real Runtime (Laya)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import extract
from runtime import DEFAULT_CKPT, UA, Runtime
from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")
rt = Runtime(DEFAULT_CKPT)
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=["--disable-http2"])
    page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
    page.goto(sys.argv[1], wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(6000)
    for t in range(2):
        els = extract(page)
        print("frame elements:", [(e.index, e.label) for e in els if e.frame], flush=True)
        for cmd in ['click "Settings"', 'click "Captions"', 'click "Closed Captions"']:
            r = rt.decide(page, cmd, els)
            el = r.get("element")
            print(f"  {cmd:26} -> {r['status']:5} {el.label if el else None!r} conf {r.get('confidence', 0):.2f} | {r.get('reason', '')}", flush=True)
            print("     top:", [(e.label[:25], round(p_, 2)) for e, p_ in r.get("top", [])][:5])
        page.wait_for_timeout(8000)
    b.close()
