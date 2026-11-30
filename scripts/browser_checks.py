"""Hosted-CI-only real browser workflow; local browser QA is performed separately."""

import json
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".runtime/browser"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with socket.socket() as allocation:
        allocation.bind(("127.0.0.1", 0))
        port = allocation.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    checks = []
    with (OUTPUT / "server.log").open("wb") as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "serve.py",
                "--port",
                str(port),
                "--state",
                str(OUTPUT / "state"),
            ],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(
                        base + "/api/state", timeout=1
                    ) as response:
                        assert response.status == 200
                    break
                except OSError:
                    time.sleep(0.15)
            else:
                raise AssertionError("Preview failed to start")
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(
                    viewport={"width": 1440, "height": 1000},
                    record_video_dir=str(OUTPUT / "video"),
                    reduced_motion="reduce",
                )
                context.tracing.start(screenshots=True, snapshots=True, sources=True)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                try:
                    page.goto(base)
                    expect(page.locator("#review-toggle")).to_be_enabled(timeout=30000)
                    expect(page.locator("#inspection")).to_be_hidden()
                    expect(page.locator("#map-status")).to_contain_text(
                        "segments", timeout=15000
                    )
                    page.evaluate("document.fonts.ready")
                    assert page.evaluate("document.fonts.check('16px Epilogue')")
                    page.screenshot(path=str(OUTPUT / "overview.png"))
                    checks.append(
                        "Real source geometry initialized with a collapsed contextual editor"
                    )
                    page.get_by_role("button", name="Source & CRS", exact=True).click()
                    expect(page.get_by_role("dialog")).to_contain_text("EPSG:32612")
                    page.get_by_role("dialog").get_by_role(
                        "button", name="Close", exact=True
                    ).click()
                    page.locator("#review-toggle").click()
                    page.locator("#decision").select_option("propose")
                    page.locator("#nudge").click()
                    page.locator("#note").fill(
                        "Authored browser qualification: 5 m east proposal; no field correction claimed."
                    )
                    expect(page.locator("#movement")).to_contain_text(
                        "5.00 m", timeout=10000
                    )
                    page.locator("#save").click()
                    expect(page.locator("#status")).to_contain_text(
                        "revision 1 saved", timeout=10000
                    )
                    page.screenshot(path=str(OUTPUT / "proposal.png"), full_page=True)
                    checks.append(
                        "Actual coordinate inspection and revision-fenced review save"
                    )
                    page.locator("#handoff-open").click()
                    page.locator("#publish").click()
                    download_link = page.get_by_role(
                        "link", name="Download GeoPackage / DXF package", exact=True
                    )
                    expect(download_link).to_be_visible(timeout=60000)
                    expect(page.locator("#publish-status")).to_have_text(
                        "Saved revision 1 handoff completed. Download is ready."
                    )
                    with page.expect_download() as download:
                        download_link.click()
                    package = OUTPUT / "browser-handoff.zip"
                    download.value.save_as(str(package))
                    subprocess.run(
                        [
                            sys.executable,
                            "scripts/verify_handoff.py",
                            "--package",
                            str(package),
                            "--report",
                            str(OUTPUT / "handoff-verification.json"),
                        ],
                        cwd=ROOT,
                        check=True,
                        timeout=60,
                    )
                    checks.append(
                        "Native browser ZIP download independently reconciled to raw publisher source"
                    )
                    page.screenshot(path=str(OUTPUT / "handoff.png"))
                    page.get_by_role("dialog").get_by_role(
                        "button", name="Close", exact=True
                    ).click()
                    stale = context.new_page()
                    stale.goto(base)
                    expect(stale.locator("#review-toggle")).to_be_enabled(timeout=30000)
                    page.locator("#decision").select_option("keep")
                    page.locator("#note").fill(
                        "Authored revision two keeps the publisher location."
                    )
                    page.locator("#save").click()
                    expect(page.locator("#status")).to_contain_text("revision 2 saved")
                    stale.locator("#review-toggle").click()
                    stale.locator("#decision").select_option("needs_check")
                    stale.locator("#note").fill(
                        "Stale browser draft must remain after conflict."
                    )
                    stale.locator("#save").click()
                    expect(stale.locator("#status")).to_contain_text("Draft retained")
                    expect(stale.locator("#note")).to_have_value(
                        "Stale browser draft must remain after conflict."
                    )
                    expect(stale.locator("#revision")).to_have_text("Review revision 1")
                    stale.screenshot(path=str(OUTPUT / "conflict.png"), full_page=True)
                    stale.close()
                    checks.append(
                        "Actual two-tab stale save rejected without clearing the draft"
                    )
                    # Explicit authored HTTP faults: no publisher response is altered.
                    page.route(
                        "**/api/inspect",
                        lambda route: route.fulfill(
                            status=503,
                            content_type="application/json",
                            body='{"error":"Authored inspection failure"}',
                        ),
                    )
                    page.locator("#note").fill(
                        "Authored browser fault check: committed save survives inspection failure."
                    )
                    page.locator("#save").click()
                    expect(page.locator("#status")).to_contain_text(
                        "revision 3 saved, but"
                    )
                    expect(page.locator("#draft-state")).to_have_text(
                        "Saved; refresh required"
                    )
                    page.screenshot(
                        path=str(OUTPUT / "inspection-failure.png"), full_page=True
                    )
                    page.unroute("**/api/inspect")
                    page.locator("#reload").click()
                    expect(page.locator("#draft-state")).to_have_text("Saved layer")
                    page.route(
                        "**/api/state",
                        lambda route: route.fulfill(
                            status=503,
                            content_type="application/json",
                            body='{"error":"Authored reload failure"}',
                        ),
                    )
                    page.locator("#reload").click()
                    expect(page.locator("#status")).to_have_text(
                        "Authored reload failure"
                    )
                    page.wait_for_timeout(250)
                    expect(page.locator("#status")).to_have_text(
                        "Authored reload failure"
                    )
                    expect(page.locator("#revision")).to_have_text("Review revision 3")
                    page.screenshot(
                        path=str(OUTPUT / "reload-failure.png"), full_page=True
                    )
                    page.unroute("**/api/state")
                    checks.append(
                        "Authored HTTP faults preserve known committed revision and failed-reload evidence"
                    )
                    page.locator("#reload").click()
                    expect(page.locator("#status")).to_contain_text(
                        "contextual road candidates"
                    )
                    page.set_viewport_size({"width": 390, "height": 844})
                    page.locator("#review-toggle").click()
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
                    )
                    bounds = page.locator("#source-map").bounding_box()
                    assert bounds and bounds["width"] >= 320 and bounds["height"] >= 300
                    page.screenshot(path=str(OUTPUT / "mobile.png"), full_page=True)
                    page.goto(base + "/legacy/")
                    expect(page.locator("#cost")).not_to_be_empty(timeout=10000)
                    assert page.evaluate("document.fonts.check('16px Epilogue')")
                    page.screenshot(path=str(OUTPUT / "legacy.png"), full_page=True)
                    checks.append(
                        "Mobile map geometry and preserved native legacy optimizer boot"
                    )
                    assert not errors, errors
                    (OUTPUT / "checks.json").write_text(
                        json.dumps(
                            {
                                "passed": True,
                                "checks": checks,
                                "browser_errors": errors,
                                "scope": "Actual Chromium plus real local GIS process and native artifact download, executed by hosted CI.",
                            },
                            indent=2,
                        )
                        + "\n",
                        encoding="utf-8",
                    )
                except BaseException:
                    page.screenshot(path=str(OUTPUT / "failure.png"), full_page=True)
                    raise
                finally:
                    context.tracing.stop(path=str(OUTPUT / "trace.zip"))
                    context.close()
                    browser.close()
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
