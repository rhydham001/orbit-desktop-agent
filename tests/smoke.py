import os
import subprocess
import sys

from playwright.sync_api import sync_playwright

from orbit import plan

assert plan("type Hello", []) == {"text": "Hello"}
assert plan("click File", [[("File", 0.1, 0.2)]])["click"]["target"]["point"]["x"] == 0.1
for cmd in ("delete everything", "click File", "click unknown"):
    try:
        plan(cmd, [[("File", 0.1, 0.2), ("File", 0.2, 0.5)]])
    except ValueError:
        pass
    else:
        raise AssertionError(cmd)
p = subprocess.Popen(
    [sys.executable, "orbit.py"], env=dict(os.environ, ORBIT_TEST="1"), stdout=-1, text=True
)
try:
    p.stdout.readline()
    url = p.stdout.readline().strip()
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="msedge", headless=True, args=["--disable-gpu"])
        page = b.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(25000)
        page.on("pageerror", lambda e: print("ERROR", e))
        page.goto(url)
        page.wait_for_timeout(420)
        print(page.title(), page.inner_text("#coverTitle"))
        assert page.locator("#instructionInput").is_editable()
        assert page.request.post(url.split("#")[0] + "start", data="{}").status == 403
        page.click("#write")
        page.fill("#instructionInput", "Editable while offline")
        assert page.is_enabled("#micButton")
        page.click("#command")
        page.click("#write")
        assert page.input_value("#instructionInput") == "Editable while offline"
        page.click("#command")
        page.click("#shareButton")
        try:
            page.wait_for_selector("#preview")
            page.get_by_text("OCR READY", exact=True).wait_for()
            print("FPS", page.inner_text("#frameRate"))
            page.fill("#instructionInput", "read screen")
            page.press("#instructionInput", "Enter")
            page.wait_for_selector(".activity-entry")
            print(
                "read", page.inner_text("#headlineLatency"), len(page.inner_text(".activity-entry"))
            )
            assert "ms" in page.inner_text("#headlineLatency")
            page.fill("#instructionInput", "type hello")
            page.press("#instructionInput", "Enter")
            page.wait_for_selector("#no")
            page.click("#no")
            page.wait_for_selector("#no", state="hidden")
        finally:
            if page.is_enabled("#stopShareButton"):
                page.click("#stopShareButton")
            page.wait_for_selector("#cover")
            print("Stopped", page.inner_text("#coverTitle"))
        page.route(
            "**/state",
            lambda route: route.fulfill(
                json={
                    "live": True,
                    "status": "Paused",
                    "events": [],
                    "times": [],
                    "mic": "Off",
                    "drafts": [],
                }
            ),
        )
        page.get_by_text("Desktop control paused", exact=True).wait_for()
        page.click("#write")
        page.fill("#instructionInput", "Paused draft")
        assert (
            page.is_enabled("#micButton")
            and page.is_enabled("#copy")
            and page.is_disabled("#sendButton")
        )
        assert page.input_value("#instructionInput") == "Paused draft"
        print("Draft and mic controls usable while paused")
        b.close()
finally:
    p.terminate()
