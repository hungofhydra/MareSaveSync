"""Pieces shared by the storage backends: cloud layout names, locking, playtime records."""
from __future__ import annotations

import json
import os
import socket
import stat
import threading
import time
from pathlib import Path

from ..core.util import TMP_SUFFIX

CONFIG_NAME = "savesync.json"
ART_SUB = "art"
PLAYTIME_SUB = "playtime"
HISTORY_SUB = "history"           # snapshots the user wants on every PC (core/history.py)
ART_JSON = "art.json"
INFO_JSON = "info.json"           # game info (name, description, …) in the game's folder
SHARED_JSON = "shared-settings.json"   # settings kept for every PC (API keys), in the MareSaveSync folder itself
LEGACY_STATS_DIR = ".mss-stats"   # older versions: one playtime file per PC for all games
LEGACY_ART_DIR = ".mss-art"       # older versions: one art folder per game, outside the game's folder


class Locked:
    """Serialises backend calls so background threads can share one connection safely. Only the calls a backend
    names in `concurrent` run side by side: it makes those safe itself, with its `lock` (the one used here)."""

    def __init__(self, inner):
        self._inner = inner
        self._lock = getattr(inner, "lock", None) or threading.RLock()

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not callable(attr) or name in getattr(self._inner, "concurrent", ()):
            return attr

        def call(*a, **k):
            with self._lock:
                return attr(*a, **k)
        return call


def is_offline_error(ex: BaseException) -> bool:
    """Whether ex (or what caused it) means the cloud couldn't be reached: no internet, DNS failing, a timeout."""
    offline: tuple = (ConnectionError, TimeoutError, socket.gaierror)
    try:
        import httplib2
        offline += (httplib2.ServerNotFoundError,)
    except ImportError:
        pass
    try:
        import requests
        offline += (requests.ConnectionError, requests.Timeout)
    except ImportError:
        pass
    try:
        from google.auth.exceptions import TransportError
        offline += (TransportError,)
    except ImportError:
        pass
    seen = set()
    while ex is not None and id(ex) not in seen:
        seen.add(id(ex))
        if isinstance(ex, offline):
            return True
        ex = ex.__cause__ or ex.__context__
    return False


def _replace(tmp: Path, dest: Path) -> None:
    try:
        os.replace(tmp, dest)
    except PermissionError:                      # read-only target on Windows
        os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)
        os.replace(tmp, dest)


def _playtime_entry(game, device_id, doc, st) -> dict:
    e = {"game": game, "device_id": device_id, "device": doc.get("device", ""),
         "updated": doc.get("updated", time.time()),
         "seconds": st.get("seconds", 0), "last_played": st.get("last_played", 0)}
    if st.get("days"):
        e["days"] = st["days"]           # seconds per date, for the weekly chart (see core/playtime.py)
    if st.get("edited"):
        e["edited"] = st["edited"]       # when the total was set by hand
    return e


def _playtime_seen(e) -> tuple:
    """What tells whether a playtime entry in the cloud is the one this PC would write."""
    return e.get("seconds", 0), e.get("last_played", 0), e.get("edited") or 0


def _group_playtime(entries, legacy) -> list[dict]:
    """Per-game playtime entries (plus older per-PC files) -> one {"device_id", "device", "games"} doc per PC,
    which is what the app works with."""
    docs: dict[str, dict] = {}

    def add(dev, devname, game, st):
        d = docs.setdefault(dev, {"device_id": dev, "device": devname, "games": {}})
        d["device"] = d["device"] or devname
        g = d["games"].setdefault(game, {"seconds": 0, "last_played": 0})
        g["last_played"] = max(g["last_played"], float(st.get("last_played") or 0))
        secs, edited = float(st.get("seconds") or 0), float(st.get("edited") or 0)
        if edited > g.get("edited", 0):          # set by hand since: replaces what was counted before
            g.update(seconds=secs, edited=edited)
        elif edited == g.get("edited", 0):
            g["seconds"] = max(g["seconds"], secs)

    for doc in legacy:
        for game, st in (doc.get("games") or {}).items():
            add(doc.get("device_id"), doc.get("device", ""), game, st)
    for e in entries:
        add(e.get("device_id"), e.get("device", ""), e["game"], e)
    return list(docs.values())


def _write_json(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + TMP_SUFFIX)
    tmp.write_text(json.dumps(data, indent=2), "utf-8")
    _replace(tmp, p)
