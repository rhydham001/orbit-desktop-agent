"""Foreground-only Windows driver. All input requires a current window."""

import base64
import ctypes as c
import io
import threading
from ctypes import wintypes as w

from PIL import ImageGrab

u = c.windll.user32
u.SetProcessDPIAware()
u.GetForegroundWindow.restype = w.HWND


class Keyboard(c.Structure):
    _fields_ = [
        ("vk", w.WORD),
        ("scan", w.WORD),
        ("flags", w.DWORD),
        ("time", w.DWORD),
        ("info", c.c_size_t),
    ]


class Mouse(c.Structure):
    _fields_ = [
        ("x", w.LONG),
        ("y", w.LONG),
        ("data", w.DWORD),
        ("flags", w.DWORD),
        ("time", w.DWORD),
        ("info", c.c_size_t),
    ]


class Data(c.Union):
    _fields_ = [("key", Keyboard), ("mouse", Mouse)]


class Input(c.Structure):
    _fields_ = [("kind", w.DWORD), ("data", Data)]


codes = {
    "Ctrl": 17,
    "Tab": 9,
    "Shift": 16,
    "Alt": 18,
    "Escape": 27,
    "PageDown": 34,
    "PageUp": 33,
    "Left": 37,
    "Right": 39,
    "=": 187,
    "-": 189,
}


def target():
    h = u.GetForegroundWindow()
    if not h:
        return {}
    title = c.create_unicode_buffer(1024)
    u.GetWindowTextW(w.HWND(h), title, len(title))
    return {"id": hex(h), "title": title.value}


def keys(action):
    if "text" in action:
        raw = action["text"].encode("utf-16-le")
        return [Keyboard(0, unit, flag) for unit in memoryview(raw).cast("H") for flag in (4, 6)]
    chord = [codes[k] for k in action["key"]["chord"]]
    return [Keyboard(k, 0, 0) for k in chord] + [Keyboard(k, 0, 2) for k in reversed(chord)]


class Windows:
    def __init__(self):
        self.stopped = threading.Event()

    def observe(self):
        active = target()
        image = ImageGrab.grab()
        bounds = dict(x=0, y=0, width=image.width, height=image.height)
        image.thumbnail((1440, 900))
        data = io.BytesIO()
        image.save(data, "JPEG", quality=82)
        return dict(active_window=active, bounds=bounds), dict(
            data=base64.b64encode(data.getvalue()), mimeType="image/jpeg"
        )

    def act(self, frame, action):
        def check():
            if (
                self.stopped.is_set()
                or not frame["active_window"]
                or frame["active_window"] != target()
            ):
                raise ValueError("Window changed. Nothing sent.")
            if any(u.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92, 119)):
                raise ValueError("Release modifier keys before sending.")

        if "move" in action or "click" in action:
            point = next(iter(action.values()))["target"]["point"]
            b = frame["bounds"]
            x, y = int(point["x"] * b["width"]), int(point["y"] * b["height"])
            check()
            h = u.WindowFromPoint(w.POINT(x, y))
            if u.GetAncestor(h, 2) != u.GetForegroundWindow():
                raise ValueError("Label is outside the focused window.")
            if not u.SetCursorPos(x, y):
                raise ValueError("Could not move pointer.")
            if "move" in action:
                return dict(status="Pointer moved")
            packet = [Input(0, Data(mouse=Mouse(0, 0, 0, f))) for f in (2, 4)]
        else:
            packet = [Input(1, Data(key=k)) for k in keys(action)]
        events = (Input * len(packet))(*packet)
        check()
        if u.SendInput(len(events), events, c.sizeof(Input)) != len(events):
            raise ValueError("Windows blocked input. Use a regular, non-elevated window.")
        return dict(status="executed")

    def close(self):
        self.stopped.set()
