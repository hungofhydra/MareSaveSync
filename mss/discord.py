"""Discord Rich Presence: show the game being played in the user's Discord status.

Talks to the Discord desktop app over its local IPC pipe (\\\\.\\pipe\\discord-ipc-N on Windows, a Unix socket
elsewhere), so nothing is sent over the internet by the app itself and no extra package is needed. The Discord
application it shows up as is DISCORD_CLIENT_ID (environment or .env, built into the exe like the Google client;
see .env_example). Without it, the feature is off.

Everything runs on one background thread: set() never blocks, and while Discord isn't running it keeps trying
quietly, so the status appears as soon as Discord is started.
"""
from __future__ import annotations

import json
import os
import socket
import struct
import sys
import threading
import uuid

from .buildenv import setting

CLIENT_ID = setting("DISCORD_CLIENT_ID")

OP_HANDSHAKE, OP_FRAME, OP_CLOSE, OP_PING, OP_PONG = 0, 1, 2, 3, 4
OPTIONAL = ("status_display_type", "assets")    # left out and tried again if Discord refuses the activity


class DiscordError(Exception):
    """Discord answered, but with an error (unknown client ID, an activity it won't take, …)."""


def _socket_dirs() -> list[str]:
    base = [os.environ.get(k) for k in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP")] + ["/tmp"]
    out = []
    for b in filter(None, base):
        out += [b, os.path.join(b, "app", "com.discordapp.Discord"), os.path.join(b, "snap.discord")]
    return out


class _Connection:
    """One open connection to the Discord app, after the handshake."""

    def __init__(self, client_id: str):
        self.io = self._open()
        try:
            self._send(OP_HANDSHAKE, {"v": 1, "client_id": client_id})
            op, data = self._recv()
            if op == OP_CLOSE or data.get("evt") != "READY":
                raise DiscordError(data.get("message") or f"Discord refused the connection ({data})")
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _open():
        for i in range(10):
            if sys.platform == "win32":
                try:
                    return open(rf"\\.\pipe\discord-ipc-{i}", "r+b", buffering=0)
                except OSError:
                    continue
            for d in _socket_dirs():
                path = os.path.join(d, f"discord-ipc-{i}")
                if not os.path.exists(path):
                    continue
                s = socket.socket(socket.AF_UNIX)  # type: ignore[attr-defined]
                s.settimeout(10)
                try:
                    s.connect(path)
                    return s.makefile("rwb", buffering=0)
                except OSError:
                    s.close()
        raise OSError("Discord isn't running")

    def _send(self, op: int, data: dict) -> None:
        payload = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.io.write(struct.pack("<II", op, len(payload)) + payload)

    def _read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.io.read(n - len(buf))
            if not chunk:
                raise OSError("Discord closed the connection")
            buf += chunk
        return buf

    def _recv(self) -> tuple[int, dict]:
        op, length = struct.unpack("<II", self._read(8))
        try:
            data = json.loads(self._read(length).decode("utf-8")) if length else {}
        except ValueError:
            data = {}
        return op, data if isinstance(data, dict) else {}

    def set_activity(self, activity: dict | None) -> None:
        """Show `activity` (None clears it). DiscordError if Discord refuses it, OSError if the pipe broke."""
        nonce = uuid.uuid4().hex
        self._send(OP_FRAME, {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), "activity": activity},
                              "nonce": nonce})
        while True:
            op, data = self._recv()
            if op == OP_PING:
                self._send(OP_PONG, data)
            elif op == OP_CLOSE:
                raise OSError(data.get("message") or "Discord closed the connection")
            elif data.get("nonce") == nonce:
                if data.get("evt") == "ERROR":
                    raise DiscordError((data.get("data") or {}).get("message") or "Discord refused the status")
                return

    def close(self) -> None:
        try:
            self.io.close()
        except OSError:
            pass


class DiscordPresence:
    """Keeps the Discord status showing what set() was last given, reconnecting when needed."""

    RETRY = 20          # seconds between tries while Discord isn't running
    REFRESH = 60        # seconds between re-sending the status while connected (also notices Discord restarting)

    def __init__(self, client_id: str = CLIENT_ID, log=None):
        self.client_id = client_id
        self.log = log or (lambda msg: None)
        self._want: dict | None = None
        self._changed = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._conn: _Connection | None = None
        self._status = ""                       # last thing logged, so a closed Discord isn't logged every try

    @property
    def available(self) -> bool:
        return bool(self.client_id)

    def set(self, activity: dict | None) -> None:
        """Show this activity in Discord (a Rich Presence activity dict), or nothing (None)."""
        if not self.available:
            return
        with self._lock:
            self._want = activity
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="discord-presence", daemon=True)
                self._thread.start()
        self._changed.set()

    def _note(self, status: str) -> None:
        if status != self._status:
            self._status = status
            self.log(status)

    def _disconnect(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def _show(self, want: dict) -> None:
        if self._conn is None:
            self._conn = _Connection(self.client_id)
        try:
            self._conn.set_activity(want)
        except DiscordError:
            plain = {k: v for k, v in want.items() if k not in OPTIONAL}
            if plain == want:
                raise
            self._conn.set_activity(plain)      # an older Discord, or a cover image it won't take

    def _run(self) -> None:
        while True:
            with self._lock:
                want = self._want
            failed = False
            try:
                if want is not None:
                    self._show(want)
                    self._note(f"Discord status: playing {want.get('details', '')}")
                elif self._conn is not None:
                    try:
                        self._conn.set_activity(None)
                    finally:
                        self._disconnect()      # closing the pipe clears it too, if that failed
                    self._note("Discord status cleared")
            except DiscordError as ex:
                self._disconnect()
                failed = True
                self._note(f"Discord didn't accept the status: {ex}")
            except OSError as ex:
                self._disconnect()
                failed = True
                self._note(f"Discord status not shown: {ex}")
            except Exception as ex:             # never let this thread die
                self._disconnect()
                failed = True
                self._note(f"Discord status failed: {ex}")
            timeout = None if want is None else self.RETRY if failed else self.REFRESH
            self._changed.wait(timeout)
            self._changed.clear()
