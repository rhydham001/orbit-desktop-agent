"""Exercise the authenticated loopback service without accessing the desktop."""

import http.client
import json
import threading
import unittest
from unittest.mock import Mock, patch

import orbit
from api_contract import MAX_BYTES
from voice import Microphone


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.server = orbit.ThreadingHTTPServer(("127.0.0.1", 0), orbit.Handler)
        self.server.address = f"127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def post(self, path, body=b"{}", **headers):
        defaults = {
            "Origin": "http://" + self.server.address,
            "Content-Type": "application/json",
            "X-Orbit": orbit.token,
        }
        conn = http.client.HTTPConnection(self.server.address, timeout=4)
        try:
            conn.request("POST", path, body, defaults | headers)
            res = conn.getresponse()
            return res.status, res.read(), res.headers
        finally:
            conn.close()

    def test_loopback_contract(self):
        status, data, headers = self.post("/state")
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(data)["live"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertNotIn(orbit.token.encode(), data)
        for headers in [
            {"Origin": "https://example.org"},
            {"Host": "example.org"},
            {"X-Orbit": "wrong"},
        ]:
            self.assertEqual(self.post("/state", **headers)[0], 403)
        self.assertEqual(self.post("/missing")[0], 404)
        self.assertEqual(self.post("/start", **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.post("/state", bytes(MAX_BYTES + 1))[0], 413)

    def test_reject_invalid_before_side_effects(self):
        cases = [
            ("/start", b"null"),
            ("/start", b"{"),
            ("/start", b'{"driver":"other"}'),
            ("/start", b'{"driver":"desk","driver":"windows"}'),
            ("/run", b'{"delay":true}'),
            ("/run", b'{"text":"x","delay":1}'),
            ("/run", b'{"text":"x\\ny"}'),
            ("/run", b'{"text":"' + b"x" * 1501 + b'"}'),
            ("/mic", b'{"on":"false"}'),
            ("/mic", b'{"on":true,"device":false}'),
            ("/routing", b'{"enable":true,"key":[]}'),
            ("/routing", b'{"enable":false,"unknown":1}'),
        ]
        with patch.object(orbit, "Session") as session, patch.object(orbit.mic, "start") as start:
            for path, body in cases:
                with self.subTest(path=path, body=body[:30]):
                    self.assertEqual(self.post(path, body)[0], 400)
            session.assert_not_called()
            start.assert_not_called()
        self.assertEqual(self.post("/state")[0], 200)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        with patch.object(orbit, "spawn"):
            self.s = orbit.Session()
        self.s.status = "Watching"
        self.s.driver = Mock()

    def test_pause_invalidates_countdown_even_after_resume(self):
        def pause(_):
            self.s.epoch += 1
            return False

        with (
            patch.object(self.s.stopped, "wait", side_effect=pause),
            patch.object(orbit.subprocess, "Popen") as launch,
        ):
            self.s.run("open calculator", delay=True)
            launch.assert_not_called()
            self.assertEqual(self.s.countdown, 0)

    def test_stop_discards_pending_work_and_private_audio_state(self):
        mic = Microphone()
        mic.drafts.append((1, "private"))
        mic.partial = "private"
        self.s.pending = (orbit.clock() + 20, "type private", None, {"text": "private"})
        with patch.object(orbit, "mic", mic), patch.object(orbit.subprocess, "Popen") as launch:
            self.s.stop()
            self.s.stop()
            self.s.run("open calculator")
            self.assertFalse(mic.state()["drafts"])
            self.assertFalse(mic.partial)
            self.assertIsNone(self.s.pending)
            launch.assert_not_called()
            self.s.driver.close.assert_called_once()

    def test_provider_change_drops_pending_cloud_response(self):
        with (
            patch.object(orbit, "routing_key", "fake"),
            patch.object(orbit, "provider", "Jev"),
            patch.object(orbit, "routing_revision", 1),
        ):

            def replace_provider(*args):
                orbit.routing_revision += 1
                return "open calculator", 0.99

            with (
                patch.object(orbit.jev, "decide", side_effect=replace_provider),
                patch.object(orbit.subprocess, "Popen") as launch,
            ):
                self.s.run("I need the calculator")
                launch.assert_not_called()
                self.assertIn("Context changed", self.s.events[-1][1])
