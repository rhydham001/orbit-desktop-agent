import hashlib
import itertools
import json
import pathlib
import subprocess
import threading
from contextlib import suppress

ROOT = pathlib.Path(__file__).resolve().parent


class Driver:
    def __init__(self):
        binary = ROOT / "deskdive.exe"
        if (
            not binary.is_file()
            or hashlib.sha256(binary.read_bytes()).hexdigest()
            != "6f9f7020538253a05368073ffdc0c824f06a67348df6f9bbb1ab80fb03f1879e"
        ):
            raise RuntimeError(
                "DeskDive v0.4.2 is missing or changed. Rerun Start.cmd after moving any damaged executable aside or use Windows Direct."
            )
        self.p = subprocess.Popen(
            [str(binary), "mcp"],
            cwd=ROOT,
            stdin=-1,
            stdout=-1,
            encoding="utf8",
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.close_lock = threading.Lock()
        self.ids = itertools.count(1)
        try:
            self.initialize()
        except Exception:
            self.close()
            raise

    def initialize(self):
        self.rpc(
            "initialize",
            protocolVersion="2025-06-18",
            capabilities={},
            clientInfo=dict(name="orbit", version="1"),
        )
        self.p.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')

        self.p.stdin.flush()

    def rpc(self, method, **params):
        i = next(self.ids)
        self.p.stdin.write(
            json.dumps(dict(jsonrpc="2.0", id=i, method=method, params=params)) + "\n"
        )
        self.p.stdin.flush()
        timer = threading.Timer(15, self.close)
        timer.start()
        try:
            while True:
                line = self.p.stdout.readline()
                if not line:
                    raise RuntimeError("DeskDive disconnected. Restart the session.")
                msg = json.loads(line)
                if msg.get("id") == i:
                    break
            if "error" in msg:
                raise RuntimeError(msg["error"]["message"])
            return msg["result"]
        finally:
            timer.cancel()

    def call(self, name, **arguments):
        r = self.rpc("tools/call", name=name, arguments=arguments)
        items = r["content"]
        if r.get("isError"):
            raise RuntimeError(items[0]["text"][:250])
        return json.loads(items[0]["text"]), next((c for c in items if c["type"] == "image"), None)

    def observe(self):
        return self.call("desktop_observe", max_size=[1280, 800])

    def act(self, frame, action):
        return self.call(
            "desktop_act", envelope=frame["envelope"], action=action, return_observation=False
        )[0]

    def close(self):
        with self.close_lock:
            if self.p.poll() is None:
                with suppress(ProcessLookupError):
                    self.p.kill()
                self.p.wait(timeout=2)
            for stream in (self.p.stdin, self.p.stdout):
                with suppress(OSError):
                    stream.close()
