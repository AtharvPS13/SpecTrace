"""Optional browser-level check against the exact CSV records embedded in the demo."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent


def inspect(page, url):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(url)
    records = ROOT / "evaluation/results/workflow/trials.jsonl"
    expected = {
        r["task_id"]: r["final"]
        for r in map(json.loads, records.read_text().splitlines())
        if r["config"] == "proposed"
    }
    options = [o.get_attribute("value") for o in page.locator("#case option").all()]
    assert len(options) == 5 and set(options) == set(expected)
    for key in options:
        page.select_option("#case", key)
        for step in range(1, 7):
            assert page.locator("#counter").inner_text() == f"Step {step} of 6"
            assert page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth"
            )
            if step == 6:
                assert "MATCH" in page.locator("#note").inner_text()
                with page.expect_download() as pending:
                    page.click("#download")
                assert pending.value.path().read_bytes() == expected[key].encode()
            page.click("#next")
        for tab in page.locator("#tabs button").all():
            tab.click()
            assert len(page.locator("#content").inner_text()) > 80
    assert not errors, errors


def check():
    handler = partial(SimpleHTTPRequestHandler, directory=str(ROOT / "demo"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as play:
                browser = play.chromium.launch(
                    executable_path=shutil.which("chromium"), headless=True
                )
                for width, height in [(1340, 930), (390, 844)]:
                    page = browser.new_page(viewport=dict(width=width, height=height))
                    inspect(page, f"http://127.0.0.1:{server.server_port}/index.html")
                    page.close()
                    print(
                        f"{width} × {height} passed all scenarios, tabs and byte comparisons"
                    )
                browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    check()
