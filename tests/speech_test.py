"""Feed a synthetic WAV into the same stream reader used for real microphones."""

import time
import wave
from unittest.mock import patch

from driver import ROOT
from voice import Microphone


class Stream:
    def __init__(self, **kw):
        self.wav = wave.open(str(ROOT / "tests" / "sample.wav"), "rb")
        assert self.wav.getnchannels() == 1 and self.wav.getsampwidth() == 2
        assert self.wav.getframerate() == kw["samplerate"]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.wav.close()

    def read(self, n):
        time.sleep(0.01)
        return self.wav.readframes(n).ljust(2 * n, b"\0"), False


def check():
    mic = Microphone()
    with wave.open(str(ROOT / "tests" / "sample.wav"), "rb") as wav:
        rate = wav.getframerate()
    with (
        patch("sounddevice.RawInputStream", Stream),
        patch("sounddevice.query_devices", return_value={"default_samplerate": rate}),
    ):
        mic.start(None, None)
        start = time.monotonic()
        peak = 0
        while time.monotonic() - start < 20 and not mic.drafts and not mic.error:
            peak = max(peak, mic.state()["level"])
            time.sleep(0.015)
        mic.stop(True)
        for i in range(100):
            if mic.status == "Off":
                break
            time.sleep(0.02)
        print(mic.state(), peak)
        assert peak and mic.drafts[0][1] == "hello world this is a test"
        assert mic.status == "Off"


if __name__ == "__main__":
    check()
