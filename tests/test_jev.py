"""Offline tests. Fake Jev, foreground window and desktop input."""

import json
import threading
import time
import unittest
from unittest.mock import Mock, patch

import jev
import orbit


def answer(label="zoom_in", probability=0.96):
    probs = dict.fromkeys(jev.CRITERIA, 0)
    probs[label] = probability
    probs["back" if label == "other" else "other"] = 1 - probability
    return {"answers": {"intent": dict(type="choice", choice=label, probabilities=probs)}}


class JevTests(unittest.TestCase):
    def setUp(self):
        with patch.object(orbit, "spawn"):
            self.session = orbit.Session()
        s = self.session
        s.status = "Watching"
        s.voice_armed = True
        s.frame = (
            orbit.clock(),
            {"active_window": {"id": "0x10", "title": "Private document"}},
            {"data": "Private image"},
        )
        s.driver = Mock()
        s.driver.act.return_value = {"status": "executed"}
        self.key = patch.object(orbit, "routing_key", "fake-key")
        self.key.start()
        self.addCleanup(self.key.stop)
        self.user = patch.object(orbit, "user")
        self.foreground = self.user.start().GetForegroundWindow
        self.foreground.return_value = 16
        self.addCleanup(self.user.stop)
        transport = patch("jev.http.client.HTTPSConnection")
        self.conn = transport.start().return_value
        self.addCleanup(transport.stop)
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = json.dumps(answer()).encode()

    def test_typed(self):
        self.session.run("Magnify the current view", compose=True)
        self.session.driver.act.assert_called_once_with(
            self.session.frame[1], {"key": {"chord": ["Ctrl", "="]}}
        )
        method, path, body, headers = self.conn.request.call_args.args
        self.assertEqual((method, path), ("POST", "/v1/systemone"))
        self.assertEqual(headers["Authorization"], "Bearer fake-key")
        self.assertEqual(json.loads(body)["state"], "Magnify the current view")
        self.assertNotIn("Private", body)
        self.assertNotIn("fake-key", str(self.session.state()))
        self.assertIn("Jev -> zoom in", self.session.events[-1][0])

    def test_voice(self):
        self.response.read.return_value = json.dumps(answer("calculator")).encode()
        with (
            patch.object(orbit, "spawn", side_effect=lambda fn, *a: fn(*a)),
            patch.object(orbit.subprocess, "Popen") as launch,
        ):
            self.assertTrue(self.session.spoken("I need the desktop calculator"))
            self.assertTrue(launch.call_args.args[0][0].endswith("calc.exe"))

    def test_local_and_private(self):
        for cmd in (
            "next tab",
            "type secret text",
            "write my draft",
            "point at save",
            "click submit",
            "cancel action",
            "confirm action",
            "read screen",
        ):
            self.session.run(cmd, compose=True)
        self.conn.request.assert_not_called()

    def test_off(self):
        orbit.routing_key = ""
        self.assertFalse(self.session.spoken("unmatched speech"))
        self.session.run("unmatched command")
        self.conn.request.assert_not_called()
        self.session.driver.act.assert_not_called()

    def test_rejection(self):
        for data in [
            answer("other"),
            answer(probability=0.89),
            answer("arbitrary"),
            {},
            answer(probability=float("nan")),
        ]:
            self.response.read.return_value = json.dumps(data).encode()
            self.session.run("uncertain request")
        for status in [401, 429, 503]:
            self.response.status = status
            self.session.run("another request")
        self.session.driver.act.assert_not_called()
        self.assertNotIn("fake-key", str(self.session.state()))

    def test_changed_focus(self):
        self.foreground.side_effect = [16, 17]
        self.session.run("magnify the current view")
        self.session.driver.act.assert_not_called()

    def test_stop_during_decision(self):
        def stop(*args):
            self.session.stop()
            return ("open calculator", 0.99)

        with (
            patch.object(jev, "request", side_effect=stop),
            patch.object(orbit.subprocess, "Popen") as launch,
        ):
            self.session.run("I need a calculator")
            launch.assert_not_called()

    def test_deadline(self):
        done = threading.Event()

        def late(*args):
            time.sleep(0.06)
            done.set()
            return ("zoom_in", 0.99)

        with patch.object(jev, "DEADLINE", 0.01), patch.object(jev, "request", side_effect=late):
            self.session.run("increase page magnification")
            self.assertIn("timed out", self.session.events[-1][1])
            self.assertTrue(done.wait(1))
            self.session.driver.act.assert_not_called()


if __name__ == "__main__":
    unittest.main()
