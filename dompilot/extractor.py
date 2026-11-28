"""
DOM Extractor (Phase 1).

Turns a live web page into a short numbered list of interactive elements:

    [0] link   "Home"
    [1] input  "Where from?"
    [2] input  "Where to?"
    [3] button "Search"

Usage:
    python dompilot/extractor.py https://example.com
    python dompilot/extractor.py https://example.com --screenshot out.png
"""

import argparse
import json
import sys
from dataclasses import dataclass, asdict, field
from pathlib import Path

from playwright.sync_api import sync_playwright, Page


# One element = one line in the list the model will read.
@dataclass
class Element:
    index: int
    role: str      # link | button | input | select | checkbox | radio  (textarea counts as input)
    label: str     # visible text, else placeholder, else aria-label, else name
    selector: str  # how the Execution Engine finds it again (Phase 5)
    href: str = "" # link target; two same-label links to one href are the same choice (Phase 5)
    path: str = "" # tag.class path of its last 6 ancestors; items of one list share it (Phase 8)
    frame: str = "" # URL of the frame it lives in ("" = the page itself); players are iframes (E31)
    dialog: bool = False  # inside an open dialog / modal (E37: a guessed `if found` must not skip past it)
    modal: bool = False   # inside a MODAL dialog: aria-modal, alertdialog, <dialog> by showModal() (E39: blocks the page)
    # E41 (public suite) - the shared element contract; code that reads them uses getattr(e, "chrome", False) etc.
    chrome: bool = False  # inside page chrome: a nav, banner or footer (YouTube's sidebar "Shorts" is not the channel tab)
    state: str = ""       # comma-separated, read live: "checked" / "unchecked" / "mixed", "selected", "disabled",
                          # "expanded" / "collapsed" (a ticked box looked like an unticked one)
    options: list = field(default_factory=list)   # a <select>'s option texts (max 300, each <= 80 chars); [] otherwise


# JavaScript that runs INSIDE the page. It walks the DOM, keeps only visible
# interactive elements, and returns plain data (no DOM handles cross the bridge).
_JS_COLLECT = (
    "(start) => {\n"
    + (Path(__file__).resolve().parent / "collect.js").read_text(encoding="utf-8")
    + "\nreturn globalThis.__dompilotCollect(start || 0);\n}"
)   # the collector lives in collect.js (shared with the browser extension)
_JS_WAKE = "() => globalThis.__dompilotWake ? globalThis.__dompilotWake() : 0"
# E38/E39: find a hidden hover-menu item by label and stamp the container to hover over -> {anchor, label} or null
_JS_HOVER = _JS_COLLECT.replace("(start) => {", "(text) => {", 1).replace(
    "return globalThis.__dompilotCollect(start || 0);", "return globalThis.__dompilotCollect(0, text);")


def normalize_url(url: str) -> str:
    """'youtube.com' -> 'https://youtube.com' (the browser needs the scheme; people skip it)."""
    url = url.strip()
    return url if "://" in url else "https://" + url


def extract(page: Page) -> list[Element]:
    """Read the current page and return its interactive elements, numbered: the page itself first,
    then every frame big enough to see (video players are often another site's iframe, E31)."""
    raw = [(r, "") for r in page.evaluate(_JS_COLLECT, 0)]
    for frame in page.frames[1:]:
        try:                                           # frames come and go (ads): skip the gone ones
            raw += [(r, frame.url) for r in frame.evaluate(_JS_COLLECT, len(raw))]
        except Exception:
            continue
    return [Element(index=i, role=r["role"], label=r["label"], selector=r["selector"], href=r.get("href", ""),
                    path=r.get("path", ""), frame=url, dialog=bool(r.get("dialog", False)),
                    modal=bool(r.get("modal", False)), chrome=bool(r.get("chrome", False)),
                    state=str(r.get("state") or ""), options=list(r.get("options") or []))
            for i, (r, url) in enumerate(raw)]


def locate(page: Page, el: Element):
    """Playwright locator for an extracted element, in whichever frame holds it now. Wakes that
    frame's video player first: its controls hide again a few seconds after the read (E31)."""
    frames = [page.main_frame] if not el.frame else \
        [f for f in page.frames if f.url == el.frame] + [f for f in page.frames if f.url != el.frame]
    for frame in frames:
        try:
            if frame.locator(el.selector).count():
                frame.evaluate(_JS_WAKE)
                return frame.locator(el.selector)
        except Exception:
            continue
    return page.locator(el.selector)                   # gone: let the action fail with Playwright's error


def safe_extract(page, tries: int = 4) -> list[Element]:
    """extract(), but a click may still be navigating: wait for the load and retry."""
    for attempt in range(tries):
        try:
            return extract(page)
        except Exception:
            if attempt == tries - 1:
                raise
            try:
                page.wait_for_load_state("domcontentloaded", timeout=10000)
            except Exception:
                pass
            page.wait_for_timeout(500)
    return []


def format_elements(elements: list[Element]) -> str:
    """Pretty-print as the text the model will see."""
    width = max((len(e.role) for e in elements), default=4)
    return "\n".join(f"[{e.index}] {e.role.ljust(width)} \"{e.label}\"" for e in elements)


def main() -> None:
    ap = argparse.ArgumentParser(description="DOMPilot DOM extractor")
    ap.add_argument("url")
    ap.add_argument("--screenshot", help="save a PNG of the page")
    ap.add_argument("--json", help="save elements as JSON")
    ap.add_argument("--limit", type=int, default=0, help="print only the first N elements")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")   # Windows console defaults to cp1252

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--disable-http2"])   # some sites reject headless HTTP/2
        page = browser.new_page(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        )
        page.goto(normalize_url(args.url), wait_until="domcontentloaded")
        page.wait_for_timeout(1500)   # let late JS render

        elements = extract(page)

        if args.screenshot:
            page.screenshot(path=args.screenshot)
        if args.json:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump([asdict(e) for e in elements], f, indent=2)
        browser.close()

    shown = elements[: args.limit] if args.limit else elements
    print(format_elements(shown))
    if args.limit and len(elements) > args.limit:
        print(f"... {len(elements) - args.limit} more")
    print(f"\n{len(elements)} interactive elements", file=sys.stderr)


if __name__ == "__main__":
    main()
