r"""
Diagnostic (RESEARCH E31): where do a video player's controls live, and when are they visible?
For each frame: our collector's element count, plus every element whose text/aria/class/title
mentions subtitles/captions/CC - with display/visibility/opacity/size - before and after hovering
the player.

    .venv\Scripts\python tests\probe_player.py <url>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dompilot"))
from extractor import _JS_COLLECT                                   # noqa: E402
from runtime import UA                                              # noqa: E402
from playwright.sync_api import sync_playwright                     # noqa: E402

PROBE = r"""() => {
  const re = /subtit|caption|\bcc\b|setting|thai/i;
  const out = [];
  for (const el of document.querySelectorAll('*')) {
    const txt = [el.getAttribute('aria-label'), el.getAttribute('title'), el.getAttribute('class'),
                 el.getAttribute('data-plyr'), el.children.length ? '' : el.textContent].join(' ');
    if (!re.test(txt)) continue;
    const s = getComputedStyle(el), r = el.getBoundingClientRect();
    let hiddenBy = '';
    for (let n = el; n; n = n.parentElement) {
      const t = getComputedStyle(n);
      if (t.opacity === '0' || t.display === 'none' || t.visibility === 'hidden') {
        hiddenBy = n.tagName.toLowerCase() + '.' + String(n.className).split(' ')[0] +
                   ` (op ${t.opacity}, disp ${t.display}, vis ${t.visibility})`; break; }
    }
    out.push({tag: el.tagName.toLowerCase(), cls: String(el.className).slice(0, 50),
              aria: el.getAttribute('aria-label'), text: (el.textContent || '').trim().slice(0, 30),
              size: [Math.round(r.width), Math.round(r.height)], vis: s.visibility, op: s.opacity,
              disp: s.display, hiddenBy, onclickAttr: el.hasAttribute('onclick'),
              cursor: s.cursor});
    if (out.length >= 25) break;
  }
  return out;
}"""


def report(page, when):
    print(f"\n===== {when} =====")
    for f in page.frames:
        try:
            n = len(f.evaluate(_JS_COLLECT))
            hits = f.evaluate(PROBE)
        except Exception as e:
            print(f"frame {f.url[:90]}  -> cannot read: {type(e).__name__}")
            continue
        print(f"frame {f.url[:90]}  collector={n}  caption-ish={len(hits)}")
        for h in hits:
            print("   ", json.dumps(h, ensure_ascii=False))


def main():
    url = sys.argv[1]
    sys.stdout.reconfigure(encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, args=["--disable-http2"])
        page = b.new_page(viewport={"width": 1280, "height": 800}, user_agent=UA)
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(6000)
        print("top url:", page.url, "| frames:", len(page.frames))
        for f in page.frames:
            print("  frame:", f.url[:120])
        report(page, "before hover")
        # hover the biggest iframe / video on the top page
        box = page.evaluate("""() => { let best = null, area = 0;
            for (const el of document.querySelectorAll('iframe, video')) {
              const r = el.getBoundingClientRect();
              if (r.width * r.height > area) { area = r.width * r.height;
                best = {tag: el.tagName, x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height}; } }
            return best; }""")
        print("\nbiggest player element:", box)
        if box:
            page.mouse.move(box["x"], box["y"])
            page.wait_for_timeout(300)
            page.mouse.move(box["x"] + 20, box["y"] + 10)
            page.wait_for_timeout(800)
            report(page, "after hover")
        b.close()


if __name__ == "__main__":
    main()
