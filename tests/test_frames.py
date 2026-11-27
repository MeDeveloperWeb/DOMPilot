r"""
RESEARCH E31: the collector must read elements inside frames (video players are often another
site's iframe) and wake players whose controls show only while the mouse moves. Offline page,
real Chromium (Playwright).
    .venv\Scripts\python -m pytest tests\test_frames.py -q
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dompilot"))
from extractor import extract, locate                                     # noqa: E402

# A fake player: a <video> plus a control bar that is display:none until 30 ms after the mouse moves over
# the player, and hides again 300 ms after the last move (JW Player does this after ~2-3 s).
PLAYER = """<html><body style="margin:0">
<div id="p" style="position:relative;width:400px;height:225px">
  <video width="400" height="225" style="display:block;background:#000"></video>
  <div id="bar" style="display:none;position:absolute;bottom:0">
    <div role="button" tabindex="0" aria-label="Closed Captions"
         onclick="document.getElementById('menu').style.display='block'"><svg width="20" height="20"></svg></div>
  </div>
  <div id="menu" style="display:none;position:absolute;top:0"><button>Thai</button></div>
</div>
<script>
  let t; const p = document.getElementById('p'), bar = document.getElementById('bar');
  p.addEventListener('mousemove', () => {          // like JW Player: shows the bar a moment later
    setTimeout(() => bar.style.display = 'block', 30); clearTimeout(t);
    t = setTimeout(() => bar.style.display = 'none', 300); });
</script></body></html>"""

AD = "<html><body><button>Buy now ad</button></body></html>"

PAGE = f"""<html><body>
<a href="#home">Home</a>
<iframe id="player" width="420" height="240" srcdoc='{PLAYER.replace("'", "&#39;")}'></iframe>
<iframe id="ad" width="10" height="10" srcdoc='{AD}'></iframe>
<button>Last on top page</button>
</body></html>"""


@pytest.fixture(scope="module")
def page():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        pg = b.new_page(viewport={"width": 1000, "height": 700})
        pg.set_content(PAGE)
        pg.wait_for_timeout(300)
        yield pg
        b.close()


def test_reads_player_frame_and_wakes_controls(page):
    labels = [e.label for e in extract(page)]
    assert "Home" in labels and "Last on top page" in labels
    assert "Closed Captions" in labels                 # inside the frame, hidden until the mouse moves


def test_top_page_first_then_frames_unique_handles(page):
    els = extract(page)
    labels = [e.label for e in els]
    assert labels.index("Last on top page") < labels.index("Closed Captions")
    assert len({e.selector for e in els}) == len(els)  # one handle = one element, across frames
    assert [e.index for e in els] == list(range(len(els)))


def test_skips_tiny_frames(page):
    assert "Buy now ad" not in [e.label for e in extract(page)]


def test_click_in_frame_after_controls_hid_again(page):
    cc = next(e for e in extract(page) if e.label == "Closed Captions")
    page.wait_for_timeout(600)                         # the bar hides again (no mouse movement)
    locate(page, cc).click(timeout=3000)               # locate() wakes the player first
    page.wait_for_timeout(100)
    assert "Thai" in [e.label for e in extract(page)]
