"""Check Tab and Unicode typing against two temporary fields. Run on an idle desktop."""

import sys
import threading
import time
import tkinter as tk
from ctypes.wintypes import POINT

from orbit import Session, user


def run_command(*args, **kwargs):
    worker = threading.Thread(target=s.run, args=args, kwargs=kwargs, daemon=True)
    worker.start()
    end = time.monotonic() + 10
    while worker.is_alive():
        root.update()
        s.seen = time.monotonic()
        assert time.monotonic() < end
        time.sleep(0.01)


root = tk.Tk()
root.title("Orbit input test")
a, b = tk.Entry(root), tk.Entry(root)
a.pack()
b.pack()
root.geometry("420x120+300+300")
root.update()
root.attributes("-topmost", True)
a.focus_force()
root.update()
target = user.GetParent(a.winfo_toplevel().winfo_id())
user.SetForegroundWindow(target)
root.update()
hwnd = user.GetForegroundWindow()
assert root.focus_get() == a
s = Session()
try:
    start = time.monotonic()
    while time.monotonic() - start < 7:
        root.update()
        s.seen = time.monotonic()
        if s.frame and user.GetForegroundWindow() != target:
            x, y = a.winfo_rootx() + 12, a.winfo_rooty() + 8
            if user.WindowFromPoint(POINT(x, y)) == a.winfo_id():
                # Test setup only. Activate our own temporary field before exercising
                # the production foreground-only driver.
                if user.SetCursorPos(x, y) and user.WindowFromPoint(POINT(x, y)) == a.winfo_id():
                    user.mouse_event(6, 0, 0, 0, 0)
                    root.update()
                    hwnd = target
                    time.sleep(0.15)
                    continue
        if s.frame and (s.frame[1].get("active_window") or {}).get("title") == "Orbit input test":
            break
        time.sleep(0.02)
    else:
        raise RuntimeError(
            (
                s.error,
                s.status,
                s.number,
                hex(hwnd),
                hex(user.GetForegroundWindow()),
                s.frame and s.frame[1]["active_window"]["id"],
            )
        )
    root.update()
    assert user.GetForegroundWindow() == hwnd == target, (hwnd, target, user.GetForegroundWindow())
    if "--voice" in sys.argv:
        import statistics
        import wave
        from unittest.mock import patch

        import sounddevice as sd

        from driver import ROOT
        from voice import Microphone

        with wave.open(str(ROOT / "benchmarks" / "4.wav"), "rb") as wav:
            rate = wav.getframerate()
            raw = wav.readframes(wav.getnframes())
        end = max(i for i, x in enumerate(memoryview(raw).cast("h")) if abs(x) > 300) + 1
        unit = raw[: 2 * end] + bytes(4 * rate)
        audio = unit * 5
        mic = Microphone()

        class Replay:
            pos = 0

            def __enter__(self):
                self.start = time.monotonic()
                return self

            def __exit__(self, *args):
                pass

            def read(self, n):
                chunk = audio[self.pos : self.pos + 2 * n]
                self.pos += 2 * n
                time.sleep(max(0, self.start + self.pos / (rate * 2) - time.monotonic()))
                if self.pos >= len(audio):
                    mic.stop()
                return chunk.ljust(n * 2, b"\0"), False

        stream = Replay()
        s.voice_armed = True

        def route(text, ended):
            if text != "press tab" or user.GetForegroundWindow() != target:
                return False
            return s.spoken(text, ended)

        measured = []

        def changed(event):
            if not hasattr(stream, "start"):
                return
            elapsed = time.monotonic() - stream.start
            index = int(elapsed / (len(unit) / (2 * rate)))
            delay = round((elapsed - index * len(unit) / (2 * rate) - end / rate) * 1000)
            measured.append(delay)
            print("Speech to visible focus change", delay, "ms")

        a.bind("<FocusIn>", changed)
        b.bind("<FocusIn>", changed)
        original_act = s.driver.act

        def guarded(frame, action):
            if frame["active_window"]["id"] != hex(target) or action != {"key": {"chord": ["Tab"]}}:
                raise ValueError("Outside test window")
            return original_act(frame, action)

        s.driver.act = guarded
        with (
            patch.object(sd, "RawInputStream", return_value=stream),
            patch.object(sd, "query_devices", return_value={"default_samplerate": rate}),
        ):
            mic.start(None, route)
            until = time.monotonic() + 35
            while mic.status != "Off":
                root.update()
                mic.state()
                s.seen = time.monotonic()
                if time.monotonic() > until or user.GetForegroundWindow() != target or not s.live:
                    mic.stop()
                    raise AssertionError("Test lost focus or expired")
                time.sleep(0.005)
        assert len(measured) == 5 and root.focus_get() == b, (measured, list(s.events), mic.error)
        print(
            "Median",
            statistics.median(measured),
            "max",
            max(measured),
            "frames",
            s.number,
            "OCR",
            bool(s.ocr),
        )
        print("Dashboard", s.voice_times)
    else:
        run_command("press tab")
        for _ in range(20):
            root.update()
            if root.focus_get() == b:
                break
            time.sleep(0.025)
        assert root.focus_get() == b
    print("Focus moved to second field")
    if "--voice" in sys.argv:
        sys.exit(0)
    phrase = "Hello Orbit 42!"
    run_command("type " + phrase, compose=True)
    assert s.pending, list(s.events)
    run_command("confirm action")
    for _ in range(30):
        root.update()
        if b.get() == phrase:
            break
        time.sleep(0.025)
    print(list(s.events))
    assert b.get() == phrase, repr(b.get())
    print("Text verified")
finally:
    s.stop()
    root.destroy()
