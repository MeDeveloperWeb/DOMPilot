"""Screenshot PDF pages through Chromium's PDF viewer (no poppler on this machine).

    .venv\Scripts\python report\tools\preview.py report\main.pdf 1 12 13   -> runs/report_preview/p<N>.png
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def main():
    pdf = Path(sys.argv[1]).resolve().as_uri()
    pages = [int(a) for a in sys.argv[2:]] or [1]
    out = ROOT / "runs" / "report_preview"
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(headless=False, args=["--window-size=1100,1500"])
        for n in pages:
            pg = b.new_page(viewport={"width": 1000, "height": 1400})
            pg.goto(f"{pdf}#page={n}&zoom=page-fit&toolbar=0&navpanes=0")
            pg.wait_for_timeout(3500)
            pg.screenshot(path=str(out / f"p{n}.png"))
            pg.close()
        b.close()
    print("saved", [f"p{n}.png" for n in pages])


if __name__ == "__main__":
    main()
