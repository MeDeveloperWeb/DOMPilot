r"""
Dev check: load the REAL unpacked extension in Chromium and run the panel's own run().

    .venv\Scripts\python dompilot\server.py                                   (another terminal)
    .venv\Scripts\python tests\real_extension_check.py <url> "<goal>" [plan|step|one]

The panel normally works on the active tab of its window. Here the panel page is opened as
a tab, so chrome.tabs.query is pointed at the target tab before clicking Run.
"""

import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import normalize_url                                     # noqa: E402


def main():
    url, goal = sys.argv[1], sys.argv[2]
    mode = sys.argv[3] if len(sys.argv) > 3 else "plan"
    sys.stdout.reconfigure(encoding="utf-8")
    from playwright.sync_api import sync_playwright
    ext = str(ROOT / "extension")
    with sync_playwright() as p, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        ctx = p.chromium.launch_persistent_context(
            profile, channel="chromium", headless=True,
            args=[f"--disable-extensions-except={ext}", f"--load-extension={ext}", "--disable-http2"])
        sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker")
        ext_id = sw.url.split("/")[2]
        target = ctx.pages[0] if ctx.pages else ctx.new_page()
        target.goto(normalize_url(url), wait_until="domcontentloaded")
        panel = ctx.new_page()
        panel.goto(f"chrome-extension://{ext_id}/panel.html")
        panel.wait_for_timeout(1000)
        panel.evaluate("""async (u) => {
            const [t] = (await chrome.tabs.query({})).filter(x => x.url.startsWith(u));
            chrome.tabs.query = async () => [await chrome.tabs.get(t.id)];
        }""", target.url.split("#")[0][:40])
        panel.select_option("#mode", mode)
        panel.fill("#goal", goal)
        panel.click("#run")
        t0 = time.time()
        while time.time() - t0 < 400:                     # Stop is disabled again when run() ends
            if time.time() - t0 > 3 and panel.is_disabled("#stop"):
                break
            panel.wait_for_timeout(1000)
        print(panel.inner_text("#log"))
        print("final url of the target tab:", target.url)
        target.screenshot(path=str(ROOT / "checkpoints" / "run4" / "real_extension_check.png"))
        ctx.close()


if __name__ == "__main__":
    main()
