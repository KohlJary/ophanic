"""Drive a system Chromium over the DevTools protocol, standard library only.

Just enough of a WebSocket client (RFC 6455, client side, text frames) and of CDP to
open a page, set the viewport, navigate, wait for load and evaluate JavaScript.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from urllib.parse import urlparse


class CDPError(RuntimeError):
    """The browser couldn't be started or talked to."""


class PageError(RuntimeError):
    """JavaScript run in the page threw."""


class WebSocket:
    def __init__(self, url: str, timeout: float = 30.0):
        u = urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (f"?{u.query}" if u.query else "")
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CDPError("websocket handshake: connection closed")
            head += chunk
        head, self.buf = head.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise CDPError("websocket handshake refused: " + head.split(b"\r\n", 1)[0].decode(errors="replace"))

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise CDPError("websocket closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        head = bytes([0x80 | opcode])
        n = len(payload)
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(head + mask + body)

    def send(self, text: str) -> None:
        self._send_frame(0x1, text.encode())

    def recv(self) -> str:
        parts = []
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x8:
                raise CDPError("websocket closed by the browser")
            if op == 0x9:
                self._send_frame(0xA, data)
                continue
            if op in (0x1, 0x2, 0x0):
                parts.append(data)
                if b0 & 0x80:
                    return b"".join(parts).decode()

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except OSError:
            pass
        self.sock.close()


class BrowserWontStart(CDPError):
    """The browser is there and it died, or never opened its port. The message says why."""


def _why_no_start(log: str) -> str:
    try:
        with open(log, encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f if ln.strip()]
    except OSError:
        lines = []
    if any("sandbox" in ln.lower() for ln in lines):
        return ("the system won't let it use its sandbox (common in containers, CI and Ubuntu 23.10+). "
                "If you trust the page, set OPHANIC_NO_SANDBOX=1")
    fatal = [ln for ln in lines if "FATAL" in ln] or lines
    return fatal[-1][:300] if fatal else "it didn't open a DevTools port"


class Page:
    def __init__(self, browser: "Chromium", session: str):
        self.b, self.session = browser, session
        self.b.call("Page.enable", session=session)

    def set_viewport(self, width: int, height: int) -> None:
        self.b.call("Emulation.setDeviceMetricsOverride",
                    {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False},
                    session=self.session)

    def goto(self, url: str) -> None:
        self.b.events.clear()
        res = self.b.call("Page.navigate", {"url": url}, session=self.session)
        if res.get("errorText"):
            raise PageError(f"couldn't load {url}: {res['errorText']}")
        self.b.wait_event("Page.loadEventFired", self.session)

    def evaluate(self, expression: str):
        res = self.b.call("Runtime.evaluate", {"expression": expression, "returnByValue": True,
                                               "awaitPromise": True}, session=self.session)
        if "exceptionDetails" in res:
            ex = res["exceptionDetails"]
            msg = (ex.get("exception") or {}).get("description") or ex.get("text") or "error"
            raise PageError(msg.splitlines()[0])
        return res.get("result", {}).get("value")


class Chromium:
    """A headless Chromium on a private profile, closed (and the profile removed) on exit."""

    def __init__(self, exe: str, timeout: float = 30.0):
        self.exe, self.timeout = exe, timeout
        self.events: list[dict] = []
        self._id = 0

    def __enter__(self) -> "Chromium":
        self.profile = tempfile.mkdtemp(prefix="ophanic-see-")
        args = [self.exe, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.profile}",
                "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars",
                "--mute-audio", "--disable-extensions", "--disable-background-networking", "about:blank"]
        if (hasattr(os, "geteuid") and os.geteuid() == 0) or os.environ.get("OPHANIC_NO_SANDBOX") == "1":
            args.insert(1, "--no-sandbox")
        log = os.path.join(self.profile, "ophanic-stderr.log")
        try:
            with open(log, "wb") as err:
                self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=err)
        except OSError as e:
            shutil.rmtree(self.profile, ignore_errors=True)
            raise CDPError(f"couldn't start {self.exe}: {e}") from e
        port_file = os.path.join(self.profile, "DevToolsActivePort")
        deadline = time.time() + self.timeout
        while True:
            if os.path.exists(port_file):
                lines = open(port_file).read().split()
                if len(lines) >= 2:
                    break
            if self.proc.poll() is not None or time.time() > deadline:
                why = _why_no_start(log)
                self.__exit__(None, None, None)
                raise BrowserWontStart(f"{os.path.basename(self.exe)} is installed but didn't start: {why}")
            time.sleep(0.05)
        self.ws = WebSocket(f"ws://127.0.0.1:{lines[0]}{lines[1]}", timeout=self.timeout)
        return self

    def __exit__(self, *exc) -> None:
        ws = getattr(self, "ws", None)
        if ws:
            try:
                self.call("Browser.close")
            except Exception:
                pass
            ws.close()
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        shutil.rmtree(self.profile, ignore_errors=True)

    def call(self, method: str, params: dict | None = None, session: str | None = None) -> dict:
        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.ws.send(json.dumps(msg))
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            m = json.loads(self.ws.recv())
            if m.get("id") == self._id:
                if "error" in m:
                    raise CDPError(f"{method}: {m['error'].get('message')}")
                return m.get("result", {})
            if "method" in m:
                self.events.append(m)
        raise CDPError(f"{method}: timed out")

    def wait_event(self, name: str, session: str | None = None) -> dict:
        deadline = time.time() + self.timeout
        while True:
            for i, e in enumerate(self.events):
                if e.get("method") == name and (session is None or e.get("sessionId") == session):
                    return self.events.pop(i)
            if time.time() > deadline:
                raise PageError(f"timed out waiting for {name}")
            m = json.loads(self.ws.recv())
            if "method" in m:
                self.events.append(m)

    def new_page(self) -> Page:
        tid = self.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        sid = self.call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        return Page(self, sid)
