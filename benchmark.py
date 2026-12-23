"""Replay synthetic speech at normal speed with desktop and network effects disabled."""

import math
import statistics
import time
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import sounddevice as sd

import orbit
import voice

EXPECTED = [
    "scroll down",
    "scroll up",
    "zoom in",
    "zoom out",
    "press tab",
    "next tab",
    "go back",
    "open notepad",
    "open calculator",
    "zoom in",
    "open calculator",
    "open vs code",
    "previous tab",
    "go forward",
    "read screen",
    "press escape",
]


def load():
    samples = bytearray()
    ends = []
    for i in range(len(EXPECTED)):
        with wave.open(str(Path("benchmarks") / f"{i}.wav"), "rb") as wav:
            rate = wav.getframerate()
            assert wav.getnchannels() == 1 and wav.getsampwidth() == 2
            pcm = wav.readframes(wav.getnframes())
            end = max(j for j, x in enumerate(memoryview(pcm).cast("h")) if abs(x) > 300) + 1
            samples.extend(pcm[: 2 * end])
            ends.append(len(samples) / (2 * rate))
            samples.extend(bytes(round(rate * 1.55) * 2))
    return rate, samples, ends


def run():
    rate, samples, ends = load()
    mic = voice.Microphone()
    with patch.object(orbit, "spawn"):
        s = orbit.Session()
    s.status = "Watching"
    s.voice_armed = True
    s.driver = Mock()
    s.driver.act.return_value = {"status": "executed"}
    s.driver.close = Mock()

    class Replay:
        pos = 0

        def __init__(self, **kw):
            pass

        def __enter__(self):
            self.start = time.monotonic()
            return self

        def __exit__(self, *args):
            pass

        def read(self, n):
            chunk = samples[self.pos : self.pos + 2 * n]
            self.pos += 2 * n
            time.sleep(max(0, self.start + self.pos / (rate * 2) - time.monotonic()))
            if self.pos >= len(samples):
                mic.stop()
            return chunk.ljust(n * 2, b"\0"), False

    stream = Replay()
    results = {}

    def spoken(text, *args):
        now = time.monotonic()
        idx = max((i for i, end in enumerate(ends) if end <= stream.pos / (rate * 2)), default=0)
        frame = {"active_window": {"id": "0x10", "title": "test"}}
        s.frame = (now, frame, None)
        s.ocr = (now, frame, [[("test", 0, 0)]])
        s.driver.act.reset_mock()
        launch.reset_mock()
        accepted = s.spoken(text, *args)
        cmd = None
        if s.driver.act.called:
            chord = s.driver.act.call_args.args[1]["key"]["chord"]
            cmd = next(k for k, v in orbit.KEYS.items() if v == chord)
        elif launch.called:
            app = Path(launch.call_args.args[0][0]).name
            cmd = next(k for k, v in orbit.APPS.items() if Path(v).name == app)
        elif accepted and s.events and s.events[-1][1].split(" / ")[0] == "test":
            cmd = "read screen"
        delay = round(1000 * (time.monotonic() - stream.start - ends[idx]))
        print(
            idx,
            text,
            "=>",
            cmd,
            delay,
            "estimate",
            s.voice_times[-1]["ms"] if s.voice_times else "-",
            flush=True,
        )
        results.setdefault(idx, []).append((cmd, delay))
        return accepted

    with (
        patch.object(orbit, "routing_key", ""),
        patch.object(orbit, "user") as user,
        patch.object(orbit, "spawn", side_effect=lambda fn, *a: fn(*a)),
        patch.object(orbit.subprocess, "Popen") as launch,
        patch.object(sd, "RawInputStream", return_value=stream),
        patch.object(sd, "query_devices", return_value={"default_samplerate": rate}),
    ):
        user.GetForegroundWindow.return_value = 16
        mic.start(None, spoken)
        while mic.status != "Off":
            mic.state()
            time.sleep(0.05)
    if mic.error:
        print(mic.error)
    good = [r[0][1] for i, r in results.items() if len(r) == 1 and r[0][0] == EXPECTED[i]]
    print("correct", len(good), "of", len(ends), "under 1s", sum(0 <= x < 1000 for x in good))
    if good:
        print(
            "median", statistics.median(good), "p95", sorted(good)[math.ceil(0.95 * len(good)) - 1]
        )


if __name__ == "__main__":
    run()
