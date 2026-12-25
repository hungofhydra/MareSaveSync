"""Saves that a game keeps in the Windows registry.

The keys are written to a JSON file in data\\registry\\<game>\\, and that file is synced like a save location that's a
single file (core/folders.py): RegRoot.refresh() writes it from the registry before every look at the saves, and
RegRoot.apply() puts it back into the registry after a sync down or a restore. So comparing, conflicts, backups and
history work as for any other save. Which keys is in the game's cloud config: "registry": [keys], in the config itself
(the main save location) or an extra folder's entry.

Only keys of the current user that belong to a game are ever read or written: see allowed().
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

from ..paths import app_dir
from .folders import FileRoot
from .util import TMP_SUFFIX, safe_name

WIN = sys.platform == "win32"
FILE_NAME = "registry.json"             # its name in the cloud
HIVE = "HKEY_CURRENT_USER"
EPOCH = 11644473600                     # seconds from 1601 (registry times) to 1970


def allowed(key: str) -> bool:
    """Whether a key can be a game's: HKEY_CURRENT_USER/Software/<something>. Not Windows' own (the list comes from
    the cloud, and a key there could start programs), and not all of Software."""
    parts = [p.casefold() for p in key.replace("\\", "/").split("/")]
    if len(parts) < 3 or not all(parts) or parts[:2] != [HIVE.casefold(), "software"] or any(c in key for c in "<>*?"):
        return False
    parts = parts[2:]
    if parts[0] == "wow6432node":
        parts = parts[1:]
    if not parts or parts[0] in ("classes", "policies", "wow6432node"):
        return False
    return parts[0] != "microsoft" or (len(parts) > 2 and parts[1] == "microsoft games")


def _sub(key: str) -> str:
    return key.replace("\\", "/").split("/", 1)[1].replace("/", "\\")


def _pack(data):
    return {"b64": base64.b64encode(data).decode("ascii")} if isinstance(data, bytes) else data


def _unpack(data):
    return base64.b64decode(data["b64"]) if isinstance(data, dict) else data


def _read(handle) -> tuple[dict, float]:
    """({"values": {name: [type, data]}, "keys": {name: …}}, when it was last changed) of an open key."""
    import winreg
    n_keys, n_values, changed = winreg.QueryInfoKey(handle)
    values = {}
    for i in range(n_values):
        name, data, kind = winreg.EnumValue(handle, i)
        values[name] = [kind, _pack(data)]
    newest, keys = changed / 1e7 - EPOCH, {}
    for name in [winreg.EnumKey(handle, i) for i in range(n_keys)]:
        with winreg.OpenKey(handle, name) as sub:
            keys[name], t = _read(sub)
            newest = max(newest, t)
    return {"values": values, "keys": keys}, newest


def read(keys) -> tuple[dict, float]:
    """({key: its contents} of the keys that exist, when they were last changed)."""
    import winreg
    out, newest = {}, 0.0
    for key in keys:
        if allowed(key):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _sub(key)) as h:
                    out[key], t = _read(h)
            except FileNotFoundError:
                continue
            newest = max(newest, t)
    return out, newest


def _delete_tree(parent, name) -> None:
    import winreg
    with winreg.OpenKey(parent, name, 0, winreg.KEY_ALL_ACCESS) as h:
        for sub in [winreg.EnumKey(h, i) for i in range(winreg.QueryInfoKey(h)[0])]:
            _delete_tree(h, sub)
    winreg.DeleteKey(parent, name)


def _write(handle, tree) -> None:
    """Make an open key exactly like `tree`: everything is written first, then what isn't in it is removed."""
    import winreg
    values, keys = tree.get("values", {}), tree.get("keys", {})
    for name, (kind, data) in values.items():
        winreg.SetValueEx(handle, name, 0, kind, _unpack(data))
    for name, sub in keys.items():
        with winreg.CreateKeyEx(handle, name, 0, winreg.KEY_ALL_ACCESS) as h:
            _write(h, sub)
    have = {n.casefold() for n in values}
    n_keys, n_values, _ = winreg.QueryInfoKey(handle)
    for name in [winreg.EnumValue(handle, i)[0] for i in range(n_values)]:
        if name.casefold() not in have:
            winreg.DeleteValue(handle, name)
    have = {n.casefold() for n in keys}
    for name in [winreg.EnumKey(handle, i) for i in range(n_keys)]:
        if name.casefold() not in have:
            _delete_tree(handle, name)


def write(doc: dict, keys) -> None:
    """Put saved contents back; only `keys`, whatever else is in it."""
    import winreg
    for key in keys:
        if key in doc and allowed(key):
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _sub(key), 0, winreg.KEY_ALL_ACCESS) as h:
                _write(h, doc[key])


class RegRoot(FileRoot):
    """A save location that's in the registry: the path of the file it's written to, and its keys."""

    made_up = True
    keys: list

    def __new__(cls, game: str, fid: str, keys):
        s = super().__new__(cls, str(app_dir() / "registry" / safe_name(game) / f"{fid or 'main'}.json"), FILE_NAME)
        s.keys = list(keys)
        return s

    def refresh(self) -> None:
        doc, changed = read(self.keys)
        p = Path(self)
        if not doc:                     # no saves yet
            p.unlink(missing_ok=True)
            return
        data = json.dumps({"version": 1, "registry": doc}, indent=1, sort_keys=True).encode("ascii")
        if p.is_file() and p.read_bytes() == data:
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + TMP_SUFFIX)
        tmp.write_bytes(data)
        os.utime(tmp, (changed, changed))
        os.replace(tmp, p)

    def apply(self) -> None:
        doc = json.loads(Path(self).read_text("utf-8"))
        if doc.get("version") != 1:
            raise ValueError("The registry saves were made by a newer version of Mare Save Sync. Update it on this PC.")
        write(doc["registry"], self.keys)
