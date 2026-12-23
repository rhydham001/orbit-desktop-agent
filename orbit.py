"""Orbit loopback server, desktop session and command dispatcher."""

import asyncio
import ctypes
import json
import os
import secrets
import subprocess
import threading
import time
import webbrowser
from collections import deque
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import api_contract
import jev
import jev_credentials
import openrouter
from driver import ROOT, Driver
from intents import resolve
from native import Windows
from vision import locate, read
from voice import Microphone, devices, warmup

mic = Microphone()

clock = time.monotonic
KEYS = {
    "scroll down": ["PageDown"],
    "scroll up": ["PageUp"],
    "next tab": ["Ctrl", "Tab"],
    "previous tab": ["Ctrl", "Shift", "Tab"],
    "press tab": ["Tab"],
    "press escape": ["Escape"],
    "go back": ["Alt", "Left"],
    "go forward": ["Alt", "Right"],
    "zoom in": ["Ctrl", "="],
    "zoom out": ["Ctrl", "-"],
}
APPS = {"open calculator": "calc.exe", "open notepad": "notepad.exe"}
# Keep credentials out of child process environments and browser state.
providers = {"OpenRouter": openrouter, "Jev": jev}
env_keys = {
    "OpenRouter": os.environ.pop("OPENROUTER_API_KEY", "").strip(),
    "Jev": os.environ.pop("TYPESAFE_API_KEY", "").strip(),
}
provider = "Jev"
routing_key = ""
routing_revision = 0
routing_saved = False


def target_for(name):
    return openrouter.TARGET if name == "OpenRouter" else jev_credentials.TARGET


def restore_routing():
    global routing_key, routing_saved, provider
    routing_key = ""
    routing_saved = False
    try:
        for name in providers:
            key = jev_credentials.load(target_for(name))
            if key and key.startswith("sk-or-") == (name == "OpenRouter"):
                provider, routing_key, routing_saved = name, key, True
                break
    except OSError, UnicodeError:
        print("Could not read Windows Credential Manager. Cloud routing is off.")


ALIASES = {
    "open visual studio code": "open vs code",
    "open vscode": "open vs code",
    "open v s code": "open vs code",
    "open vs code": "open vs code",
    "open claude": "open claude",
}
for name, folder in [
    ("open vs code", "Microsoft VS Code/Code.exe"),
    ("open claude", "Claude/Claude.exe"),
]:
    for base in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        if not os.environ.get(base):
            continue
        for prefix in ("Programs", ""):
            path = os.path.join(os.environ[base], prefix, folder)
            if os.path.isfile(path):
                APPS.setdefault(name, os.path.abspath(path))


def local(cmd):
    return (
        cmd in KEYS
        or cmd in APPS
        or cmd in ALIASES
        or cmd in ("confirm action", "cancel action", "read screen", "stop listening", "stop agent")
        or cmd.startswith(("click ", "point at ", "type ", "write "))
    )


user = ctypes.windll.user32
user.GetForegroundWindow.restype = ctypes.c_void_p


def spawn(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


def plan(text, lines):
    cmd = text.lower()
    if cmd in KEYS:
        return {"key": {"chord": KEYS[cmd]}}
    for prefix in ("type ", "write "):
        if cmd.startswith(prefix) and text[len(prefix) :].isprintable():
            return {"text": text[len(prefix) :]}
    for prefix in ("click ", "point at "):
        if cmd.startswith(prefix):
            target = locate(lines, text[len(prefix) :])
            if prefix == "click ":
                return {"click": dict(target=target, button="left", count=1)}
            return {"move": dict(target=target)}
    raise ValueError("Unknown command. See the command list below.")


class Session:
    def __init__(self, driver=Windows):
        self.backend = driver
        self.lock = threading.Lock()
        self.busy = threading.Lock()
        self.driver = None
        self.live = True
        self.stopped = threading.Event()
        self.frame = self.ocr = self.pending = None
        self.events = deque(maxlen=15)
        self.number = 0
        self.fps = 0
        self.timings = []
        self.voice_times = []
        self.status = "Connecting"
        self.error = ""
        self.seen = clock()
        self.countdown = 0
        self.routing = False
        self.epoch = 0
        self.voice_armed = False
        self.ocr_error = ""
        spawn(self.capture)
        spawn(self.analyze)
        spawn(self.watch)

    def log(self, cmd, msg, start=None, ended=None, route="Local"):
        if self.stopped.is_set():
            return
        now = clock()
        ms = None if start is None else round((now - start) * 1000, 1)
        if ms is not None and ended is not None and ended <= start:
            total = round((now - ended) * 1000, 1)
            self.voice_times = (self.voice_times + [dict(ms=total, route=route, dispatch=ms)])[
                -100:
            ]
            msg = f"{msg} / {route} / {total:g} ms from speech end (est.)"
        if ms is not None:
            self.timings = (self.timings + [ms])[-100:]
        self.events.append([cmd, msg, ms])

    def watch(self):
        while self.live:
            if user.GetAsyncKeyState(0x77) & 0x8000 or clock() - self.seen > 10:
                self.stop()
            time.sleep(0.04)

    def stop(self):
        if self.stopped.is_set():
            return
        self.stopped.set()
        self.live = False
        self.voice_armed = False
        self.epoch += 1
        mic.clear()
        if self.driver:
            self.driver.close()
        self.frame = self.ocr = self.pending = None
        self.events.clear()
        self.timings = []
        self.voice_times = []
        self.status = "Stopped"

    def capture(self):
        try:
            d = self.driver = self.backend()
            times = deque(maxlen=10)
            while self.live:
                with self.lock:
                    start = clock()
                    try:
                        f, img = d.observe()
                    except RuntimeError as exc:
                        if "session is currently paused" not in str(exc):
                            raise
                        self.frame = self.ocr = self.pending = None
                        self.epoch += 1
                        self.status = "Paused"
                        self.voice_armed = False
                        times.clear()
                        self.fps = 0
                        time.sleep(0.35)
                        continue
                    if not self.live:
                        break
                    if not img:
                        continue
                    self.number += 1
                    self.frame = (start, f, img)
                    times.append(clock())
                    if len(times) > 1:
                        self.fps = round((len(times) - 1) / (times[-1] - times[0]), 1)
                    self.status = "Watching"
                time.sleep(0.06)
        except Exception as e:
            if self.live:
                self.error = str(e)
                self.stop()
        finally:
            if self.driver:
                self.driver.close()

    def analyze(self):
        last = None
        while self.live:
            frame = self.frame
            if frame and frame is not last:
                last = frame
                try:
                    epoch = self.epoch
                    lines = asyncio.run(read(frame[2]))
                    if self.live and self.status == "Watching" and epoch == self.epoch:
                        self.ocr = (frame[0], frame[1], lines)
                    self.ocr_error = ""
                except Exception as e:
                    self.ocr_error = str(e)
                    time.sleep(1)
            time.sleep(0.025)

    def spoken(self, text, ended=None):
        if text == "stop listening":
            mic.stop()
            return True
        if text == "stop agent":
            self.stop()
            return True
        if not self.live or not self.voice_armed or self.status != "Watching":
            return False
        if not local(resolve(text)) and not routing_key:
            return False
        spawn(self.run, text, False, False, ended)
        return True

    def run(self, text, delay=False, compose=False, ended=None):
        if self.stopped.is_set() or not self.live:
            return
        generation = self.epoch
        if not self.busy.acquire(False):
            self.log(text, "Busy. Please repeat when ready.")
            return
        try:
            cmd = resolve(text)
            if cmd == "stop agent":
                return self.stop()
            if cmd == "stop listening":
                return mic.stop()
            pending, self.pending = self.pending, None
            if cmd == "cancel action":
                return self.log(text, "Cancelled")
            if self.status == "Paused":
                raise ValueError("Desktop paused. Your draft is safe.")
            if compose and cmd.startswith(("type ", "write ")):
                action = plan(text, [])
                self.pending = (clock() + 30, text, None, action)
                return self.log(
                    text, "Review the text, then confirm and switch to the destination field."
                )
            if cmd == "confirm action" and pending and pending[2] is None:
                delay = True
            if delay:
                for i in (4, 3, 2, 1):
                    if not self.live or self.status == "Paused" or generation != self.epoch:
                        return
                    self.countdown = i
                    if self.stopped.wait(1):
                        return
                self.countdown = 0
            start = clock()
            route = "Local"
            if delay:
                ended = None
            if not self.live or self.stopped.is_set() or generation != self.epoch:
                return
            if self.status != "Watching":
                raise ValueError("Wait for the live desktop before sending a command.")
            routed = False
            cmd = ALIASES.get(cmd, cmd)
            if not local(cmd):
                with control:
                    selected, key, revision = provider, routing_key, routing_revision
                if not key:
                    raise ValueError(
                        "Unknown command. Enable cloud routing for natural language or use the guide."
                    )
                if self.status != "Watching":
                    raise ValueError("Wait for the desktop to be live.")
                epoch, foreground = self.epoch, user.GetForegroundWindow()
                self.routing = True
                try:
                    resolved, probability = providers[selected].decide(key, text)
                finally:
                    self.routing = False
                if not self.live:
                    return
                if (
                    revision != routing_revision
                    or epoch != self.epoch
                    or self.status != "Watching"
                    or foreground != user.GetForegroundWindow()
                ):
                    raise ValueError("Context changed during cloud routing. Nothing ran.")
                route = selected
                routed = True
                cmd = resolved
                score = "" if probability is None else f", {probability:.0%}"
                text = f"{text} [{selected} -> {cmd}{score}]"
            if cmd in ALIASES and cmd not in APPS:
                raise ValueError("Application not found in standard Windows install folders.")
            if cmd in APPS:
                if self.stopped.is_set() or generation != self.epoch:
                    return
                if routed and revision != routing_revision:
                    raise ValueError("Cloud decision expired. Nothing ran.")
                subprocess.Popen([os.path.join(os.environ["SystemRoot"], "System32", APPS[cmd])])
                return self.log(text, "Launch requested", start, ended, route)
            confirmed = cmd == "confirm action"
            if confirmed:
                if not pending or clock() > pending[0]:
                    raise ValueError("No current action to confirm.")
                _, text, expected, original = pending
                cmd = resolve(text)
            if cmd == "read screen":
                snapshot = self.ocr
                if not snapshot or clock() - snapshot[0] > 3:
                    raise ValueError(self.ocr_error or "Waiting for fresh screen text.")
                lines = snapshot[2]
                return self.log(
                    text,
                    " / ".join(" ".join(w[0] for w in line) for line in lines)[:1200]
                    or "No text found.",
                    start,
                    ended,
                    route,
                )
            # Windows validates input independently. DeskDive must serialize MCP calls.
            with nullcontext() if self.backend is Windows else self.lock:
                if not self.live or self.status == "Paused":
                    return
                snapshot_frame = self.frame
                if not snapshot_frame:
                    raise ValueError("Waiting for the first frame.")
                frame_time, frame, _ = snapshot_frame
                window = frame.get("active_window") or {}
                hwnd = int(window.get("id", "0"), 0)
                lines = []
                if cmd.startswith(("click ", "point at ")):
                    snapshot = self.ocr
                    if not snapshot or clock() - snapshot[0] > 1.5:
                        raise ValueError(self.ocr_error or "Waiting for fresh screen text.")
                    if snapshot[1].get("active_window") != window:
                        raise ValueError("Window changed. Try again.")
                    lines = snapshot[2]
                if routed and (
                    revision != routing_revision or epoch != self.epoch or hwnd != foreground
                ):
                    raise ValueError("Cloud decision expired. Nothing ran.")
                action = plan(cmd if routed or cmd in KEYS else text, lines)
                if not hwnd or hwnd != user.GetForegroundWindow() or clock() - frame_time > 1:
                    raise ValueError("Focus changed or frame expired. Try again.")
                if "click" in action or "text" in action:
                    if not confirmed:
                        self.pending = (clock() + 15, text, window, action)
                        return self.log(
                            text,
                            "Confirm within 15 seconds for " + window.get("title", "active window"),
                        )
                    if (expected is not None and expected != window) or original != action:
                        raise ValueError("Target changed. Command cancelled.")
                    if "text" in action:
                        title = window.get("title", "").lower()
                        if not title or "orbit " in title and "computer-use agent" in title:
                            raise ValueError(
                                "Switch to another app and focus a text field during the countdown."
                            )
                if not self.live or generation != self.epoch or self.stopped.is_set():
                    return
                result = self.driver.act(frame, action)
                status = result.get("status", "Unknown result")
                if "uncertain" in (result.get("verdict") or {}):
                    status = "Sent, outcome uncertain"
                self.log(
                    text,
                    status,
                    start
                    if status
                    in ("executed", "verified", "Sent, outcome uncertain", "Pointer moved")
                    else None,
                    ended,
                    route,
                )
        except Exception as e:
            if self.live:
                self.log(text, str(e))
        finally:
            self.countdown = 0
            self.busy.release()

    def state(self):
        self.seen = clock()
        f = self.frame
        pending = self.pending
        if pending and pending[0] <= clock():
            pending = None
        snapshot = self.ocr
        return dict(
            live=self.live,
            status=self.status,
            routing=self.routing,
            armed=self.voice_armed,
            frames=self.number,
            fps=self.fps,
            error=self.error,
            ready=bool(snapshot and clock() - snapshot[0] < 3),
            ocr=self.ocr_error,
            events=list(self.events.copy()),
            times=self.timings,
            voiceTimes=self.voice_times,
            proposed=pending[3].get("text", "") if pending else "",
            switch=bool(pending and pending[2] is None),
            pending=bool(pending and pending[0] > clock()),
            busy=self.busy.locked(),
            delay=self.countdown,
            title=((f[1].get("active_window") or {}).get("title") if f else ""),
        )


token = secrets.token_urlsafe(32)
session = None
control = threading.Lock()


class Handler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = "Orbit"
    sys_version = ""

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        super().end_headers()

    def log_message(self, *args):
        pass

    def reply(self, data, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") != self.server.address:
            return self.send_error(403)
        for name, mime in [
            ("index.html", "text/html"),
            ("app.js", "text/javascript"),
            ("styles.css", "text/css"),
        ]:
            if self.path == "/" + name or (self.path == "/" and name == "index.html"):
                return self.reply((ROOT / name).read_bytes(), mime + "; charset=utf-8")
        self.send_error(404)

    def do_POST(self):
        global session, routing_key, routing_revision, routing_saved, provider
        if (
            self.headers.get("Transfer-Encoding")
            or len(self.headers.get_all("Content-Length", [])) != 1
        ):
            return self.send_error(400)
        try:
            length = self.headers["Content-Length"]
            if not length.isascii() or not length.isdecimal():
                raise ValueError()
            size = int(length)
            # Consume small bodies before replying to avoid a reset on Windows.
            # Never buffer an unbounded request or parse unauthenticated JSON.
            raw = self.rfile.read(min(size, api_contract.MAX_BYTES + 1))
            if size > api_contract.MAX_BYTES:
                return self.send_error(413)
            if len(raw) != size:
                raise ValueError()
            supplied = self.headers.get("X-Orbit", "")
            if (
                self.headers.get("Host") != self.server.address
                or self.headers.get("Origin") != "http://" + self.server.address
                or not supplied.isascii()
                or not secrets.compare_digest(supplied, token)
            ):
                return self.send_error(403)
            if self.path not in api_contract.EMPTY and self.path not in api_contract.SCHEMAS:
                return self.send_error(404)
            if self.headers.get_content_type() != "application/json":
                return self.send_error(415)
            body = api_contract.parse(self.path, raw)
        except ValueError, RecursionError:
            return self.send_error(400)
        if self.path in ("/routing", "/jev"):

            def failure(msg):
                self.reply(json.dumps(dict(error=msg)).encode())

            with control:
                selected = body.get("provider", "Jev")
                if selected not in providers:
                    return self.send_error(400)
                if body.get("enable") and routing_key:
                    return failure("Disable the current provider before switching.")
                routing_revision += 1
                revision = routing_revision
                if not body.get("enable"):
                    routing_key = ""
                    if routing_saved:
                        try:
                            jev_credentials.forget(target_for(provider))
                            routing_saved = False
                        except OSError:
                            return failure(
                                "Cloud routing is off for now. Remove the Orbit credential before restarting."
                            )
            if body.get("enable"):
                candidate = body.get("key", "").strip() or env_keys[selected]
                if candidate.startswith("sk-or-") != (selected == "OpenRouter"):
                    return failure("The key does not match the selected provider.")
                try:
                    result, _ = providers[selected].decide(
                        candidate, "Please launch the Windows calculator"
                    )
                    if result != "open calculator":
                        return failure("Unexpected test answer. Cloud routing remains off.")
                except jev.RoutingError as exc:
                    return failure(str(exc))
                with control:
                    if revision == routing_revision:
                        if body.get("remember"):
                            try:
                                jev_credentials.save(candidate, target_for(selected))
                                routing_saved = True
                            except OSError:
                                return failure(
                                    "Could not save the key. Uncheck Remember for session-only access."
                                )
                        provider, routing_key = selected, candidate
            return self.reply(json.dumps(dict(enabled=bool(routing_key))).encode())
        if self.path == "/devices":
            try:
                return self.reply(json.dumps(devices()).encode())
            except Exception:
                return self.reply(b"[]")
        image = None
        with control:
            if self.path == "/start" and (not session or not session.live):
                session = Session(Driver if body.get("driver") == "desk" else Windows)
            s = session
            if self.path == "/mic":
                if body["on"]:
                    armed = bool(s and s.live and s.status == "Watching" and body.get("commands"))
                    if s:
                        s.voice_armed = armed
                    mic.start(body.get("device"), s.spoken if armed else None)
                else:
                    mic.stop(flush=True)
            if self.path == "/stop" and not (s and s.live):
                mic.clear()
            if s and s.live:
                if self.path == "/stop":
                    s.stop()
                elif self.path == "/clear":
                    s.events.clear()
                elif self.path == "/run":
                    text = body["text"].strip()
                    if text:
                        spawn(s.run, text, body.get("delay", False), True)
                elif self.path == "/frame":
                    frame = s.frame
                    if frame:
                        image = frame[2]
            state = s.state() if s else dict(live=False)
            state.update(mic.state())
            state.update(
                cloud=bool(routing_key),
                provider=provider if routing_key else None,
                saved=routing_saved,
                envProviders=[name for name, k in env_keys.items() if k],
            )
        if image:
            import base64

            return self.reply(base64.b64decode(image["data"]), image["mimeType"])
        self.reply(json.dumps(state).encode())


if __name__ == "__main__":
    if not os.getenv("ORBIT_TEST"):
        restore_routing()
        spawn(warmup)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.address = "127.0.0.1:" + str(server.server_port)
        url = "http://" + server.address + "/#" + token
        print("Orbit is running. Press Ctrl+C here to exit.", flush=True)
        if os.getenv("ORBIT_TEST") or not webbrowser.open(url):
            print(url, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            mic.stop()
            if session:
                session.stop()
