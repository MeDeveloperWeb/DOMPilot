"""Report figure: a real page (the local benchmark shop) with DOMPilot's element numbers drawn on it, plus the
first lines of the element list DOMPilot reads. Output: report/figures/shop_elements.png + shop_elements.txt

    .venv\\Scripts\\python report\\tools\\shot_elements.py
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import extract          # noqa: E402
from runtime import UA                 # noqa: E402

OVERLAY = r"""(n) => {
  const box = document.createElement('div');
  box.id = '__dp_overlay';
  box.style.cssText = 'position:absolute;left:0;top:0;pointer-events:none;z-index:2147483647';
  document.body.appendChild(box);
  for (const el of document.querySelectorAll('[data-dompilot]')) {
    const i = +el.getAttribute('data-dompilot');
    if (i >= n) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || r.bottom < 0 || r.top > innerHeight) continue;
    const frame = document.createElement('div');
    frame.style.cssText = `position:absolute;left:${r.left + scrollX}px;top:${r.top + scrollY}px;width:${r.width}px;` +
      `height:${r.height}px;outline:2px solid #3C8D55;border-radius:3px`;
    const tag = document.createElement('div');
    tag.textContent = i;
    tag.style.cssText = `position:absolute;left:${r.left + scrollX - 2}px;top:${r.top + scrollY - 14}px;` +
      'background:#3C8D55;color:#fff;font:bold 11px/13px Arial;padding:0 3px;border-radius:2px';
    box.appendChild(frame); box.appendChild(tag);
  }
}"""


def main():
    spec = importlib.util.spec_from_file_location("serve", ROOT / "bench" / "local" / "serve.py")
    serve = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(serve)
    servers, port = serve.start(0)
    out = ROOT / "report" / "figures"
    out.mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--disable-http2"])
        pg = b.new_page(viewport={"width": 1100, "height": 640}, user_agent=UA, device_scale_factor=2)
        pg.goto(f"http://localhost:{port}/shop/", wait_until="domcontentloaded")
        pg.wait_for_timeout(1500)
        pg.evaluate("document.documentElement.style.paddingTop = '18px'")
        els = extract(pg)
        visible = [e for e in els if e.index < 40]
        pg.evaluate(OVERLAY, 40)
        pg.screenshot(path=str(out / "shop_elements.png"))
        lines = [f'[{e.index}] {e.role} "{e.label}"' for e in visible[:21]]
        (out / "shop_elements.txt").write_text("\n".join(lines) + f"\n... ({len(els)} elements in all)\n", encoding="utf-8")
        print("\n".join(lines), f"\n... {len(els)} elements")
        b.close()
    serve.stop(servers)


if __name__ == "__main__":
    main()
