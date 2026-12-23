"""Local, streaming English recognition. Audio never leaves this process."""

import json
import threading
import time
from collections import deque
from pathlib import Path

MODEL = Path(__file__).with_name("vosk-model-small-en-us-0.15")
_models = {}
_model_lock = threading.Lock()
_command_dir = None


def command_model():
    """Use shorter silence rules only for commands. Keep dictation untouched."""
    import os
    import shutil
    import tempfile

    global _command_dir
    _command_dir = tempfile.TemporaryDirectory(prefix="orbit-voice-")
    root = Path(_command_dir.name)
    for source in MODEL.rglob("*"):
        dest = root / source.relative_to(MODEL)
        if source.is_dir():
            dest.mkdir(exist_ok=True, parents=True)
        elif source.name == "model.conf":
            lines = source.read_text().splitlines()
            delays = {"rule2": 0.21, "rule3": 0.30, "rule4": 0.42}
            for i, line in enumerate(lines):
                for rule, delay in delays.items():
                    if line.startswith("--endpoint." + rule + ".min-trailing-silence="):
                        lines[i] = line.split("=")[0] + "=" + str(delay)
            dest.write_text("\n".join(lines) + "\n", encoding="ascii")
        else:
            try:
                os.link(source, dest)
            except OSError:
                shutil.copyfile(source, dest)
    return root


def recognizer(rate, commands=False):
    import vosk

    with _model_lock:
        if commands not in _models:
            vosk.SetLogLevel(-1)
            _models[commands] = vosk.Model(str(command_model() if commands else MODEL))
    rec = vosk.KaldiRecognizer(_models[commands], rate)
    if commands:
        rec.SetWords(True)
    return rec


def warmup():
    try:
        recognizer(16000, True)
    except Exception:
        pass  # Retry on mic start so any error is reported in the UI.


def devices():
    import sounddevice as sd

    return [
        [i, d["name"]]
        for i, d in enumerate(sd.query_devices())
        if d["max_input_channels"] and sd.query_hostapis(d["hostapi"])["name"] == "MME" and i != 0
    ]


class Microphone:
    def __init__(self):
        self.current = None
        self.status = "Off"
        self.partial = self.error = ""
        self.level = 0
        self.counter = 0
        self.drafts = deque(maxlen=30)
        self.seen = time.monotonic()
        self.guard = threading.RLock()

    def state(self):
        self.seen = time.monotonic()
        return dict(
            mic=self.status,
            partial=self.partial,
            level=self.level,
            micError=self.error,
            drafts=list(self.drafts.copy()),
        )

    def stop(self, flush=False):
        with self.guard:
            if self.current and flush:
                self.status = "Finishing"
                self.current.set()
            else:
                self.current = None
                self.status = "Off"
                self.partial = ""
                self.level = 0

    def clear(self):
        with self.guard:
            self.stop()
            self.drafts.clear()
            self.error = ""

    def start(self, device, command):
        with self.guard:
            if self.current:
                return
            self.current = stop = threading.Event()
            self.status = "Starting"
            self.error = ""
            self.seen = time.monotonic()
            threading.Thread(target=self.listen, args=(device, command, stop), daemon=True).start()

    def listen(self, device, command, stop):
        try:
            import sounddevice as sd

            rate = int(sd.query_devices(device, "input")["default_samplerate"])
            rec = recognizer(rate, command is not None)
            frames = 0
            block = round(rate / 50) if command else rate // 15
            partial_at = 0
            if self.current is not stop:
                return
            with sd.RawInputStream(
                device=device, samplerate=rate, channels=1, dtype="int16", latency="low"
            ) as stream:
                with self.guard:
                    if self.current is not stop:
                        return
                    self.status = "Listening"
                last = time.monotonic()
                while self.current is stop and not stop.is_set():
                    if (
                        time.monotonic() - self.seen > 10
                        or __import__("ctypes").windll.user32.GetAsyncKeyState(119) & 0x8000
                    ):
                        self.stop()
                        return
                    audio, overflow = stream.read(block)
                    frames += block
                    captured = time.monotonic() - getattr(stream, "read_available", 0) / rate
                    if self.current is not stop:
                        return
                    if overflow:
                        rec = recognizer(rate, command is not None)
                        frames = partial_at = 0
                        self.partial = ""
                        self.error = "Audio dropped. Please repeat."
                        continue
                    if self.current is not stop:
                        return
                    samples = memoryview(audio).cast("h")
                    self.level = min(100, max(map(abs, samples)) // 65)
                    if self.level > 1:
                        last = time.monotonic()
                    self.error = (
                        "No sound detected. Try another microphone or check mute."
                        if time.monotonic() - last > 5
                        else ""
                    )
                    if rec.AcceptWaveform(bytes(audio)):
                        result = json.loads(rec.Result())
                        words = result.get("result", [])
                        ended = None
                        if words:
                            lag = frames / rate - words[-1]["end"]
                            if 0 <= lag < 10:
                                ended = captured - lag
                        self.deliver(result["text"], command, stop, ended)
                    elif frames >= partial_at:
                        partial = json.loads(rec.PartialResult())["partial"]
                        with self.guard:
                            if self.current is not stop:
                                return
                            self.partial = partial
                        partial_at = frames + rate // 12
                if stop.is_set():
                    self.deliver(json.loads(rec.FinalResult())["text"], None, stop)
        except Exception as ex:
            if self.current is stop:
                self.error = (
                    "Microphone unavailable. Check Windows microphone permissions and input device. "
                    + str(ex)[:120]
                )
        finally:
            with self.guard:
                if self.current is stop:
                    self.stop()

    def deliver(self, text, command, stop, ended=None):
        with self.guard:
            if self.current is not stop:
                return
            self.partial = ""
            if not text:
                return
            if command and not stop.is_set() and command(text, ended):
                return
            self.counter += 1
            self.drafts.append((self.counter, text))
