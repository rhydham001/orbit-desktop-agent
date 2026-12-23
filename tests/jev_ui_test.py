"""Exercise the real Orbit UI and local HTTP routes with no TypeSafe network calls."""

import secrets
import threading
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import jev
import jev_credentials
import orbit


def check():
    with orbit.ThreadingHTTPServer(("127.0.0.1", 0), orbit.Handler) as server:
        server.address = "127.0.0.1:" + str(server.server_port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with (
            patch.object(jev, "request", return_value=("open calculator", 0.99)) as call,
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch(channel="msedge", headless=True, args=["--disable-gpu"])
            page = browser.new_page()
            page.set_default_timeout(12000)
            page.goto("http://" + server.address + "/#" + orbit.token)
            page.click("#jevToggle")
            page.select_option("#provider", "Jev")
            page.check("#jevRemember")
            page.fill("#jevKey", "test-credential")
            page.click("#jevSave")
            page.get_by_text("Test passed.", exact=False).wait_for()
            assert page.input_value("#jevKey") == ""
            assert "test-credential" not in page.content()
            assert "On" in page.inner_text("#jevToggle")
            assert jev_credentials.load() == "test-credential"
            orbit.routing_key = ""
            orbit.restore_routing()
            assert orbit.routing_key == "test-credential"
            page.click("#jevSave")
            page.get_by_text("Jev is off.", exact=False).wait_for()
            assert "Off" in page.inner_text("#jevToggle")
            call.assert_called_once_with("test-credential", "Please launch the Windows calculator")
            assert not orbit.routing_key and not jev_credentials.load()
            with patch.object(
                orbit.openrouter, "request", return_value=("open calculator", None)
            ) as route:
                page.select_option("#provider", "OpenRouter")
                page.check("#jevRemember")
                page.fill("#jevKey", "sk-or-test-placeholder")
                page.click("#jevSave")
                page.get_by_text("Test passed. OpenRouter", exact=False).wait_for()
                route.assert_called_once()
                assert not jev_credentials.load()
                orbit.restore_routing()
                assert orbit.provider == "OpenRouter" and orbit.routing_saved
                assert "OpenRouter" in page.inner_text("#jevToggle")
                page.click("#jevSave")
                page.get_by_text("OpenRouter is off.", exact=False).wait_for()
                assert not jev_credentials.load(orbit.openrouter.TARGET)
            browser.close()
            print("OpenRouter and Jev setup, test, credential clearing and disable passed")
        server.shutdown()


if __name__ == "__main__":
    with (
        patch.object(orbit.openrouter, "TARGET", "Orbit.Test/" + secrets.token_hex(16)),
        patch.object(jev_credentials, "TARGET", "Orbit.Test/" + secrets.token_hex(16)),
    ):
        try:
            check()
        finally:
            jev_credentials.forget()
            jev_credentials.forget(orbit.openrouter.TARGET)
