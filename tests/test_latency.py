import threading
import unittest
from unittest.mock import Mock, patch

import orbit
from intents import resolve


class LatencyTests(unittest.TestCase):
    def test_local_phrases(self):
        for phrase, expected in [
            ("Orbit, please launch Visual Studio Code.", "open vs code"),
            ("Can you open the calculator for me?", "open calculator"),
            ("Switch to the previous tab", "previous tab"),
            ("make this page smaller", "zoom out"),
            ("read my screen", "read screen"),
        ]:
            self.assertEqual(resolve(phrase), expected)

    def test_no_prefix_trigger(self):
        for phrase in [
            "never launch calculator",
            "open calculator and close chrome",
            "please confirm action",
            "press escape twice",
            "could you click save",
            "do not zoom in",
            "type please open notepad",
        ]:
            self.assertEqual(resolve(phrase), phrase)

    def test_local_input_does_not_wait_for_capture_or_network(self):
        with patch.object(orbit, "spawn"):
            session = orbit.Session()
        session.status = "Watching"
        session.driver = Mock()
        session.driver.act.return_value = {"status": "executed"}
        now = orbit.clock()
        session.frame = (now, dict(active_window=dict(id="0x10", title="Example")), None)
        with (
            patch.object(orbit, "user") as user,
            patch.object(orbit, "routing_key", "fake"),
            patch.object(orbit.jev, "decide") as network,
        ):
            user.GetForegroundWindow.return_value = 16
            with session.lock:
                t = threading.Thread(
                    target=session.run, args=("make this page bigger", False, False, now - 0.47)
                )
                t.start()
                t.join(0.45)
                self.assertFalse(t.is_alive())
            session.driver.act.assert_called_once()
            network.assert_not_called()
            self.assertEqual(session.voice_times[-1]["route"], "Local")
            self.assertGreaterEqual(session.voice_times[-1]["ms"], 470)
            session.run("zoom in")
            self.assertEqual(len(session.voice_times), 1)
            session.driver.act.reset_mock()
            user.GetForegroundWindow.return_value = 17
            session.run("zoom out")
            session.driver.act.assert_not_called()


if __name__ == "__main__":
    unittest.main()
