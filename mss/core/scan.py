"""Scanning a save folder into {relative path: FileInfo}."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .util import TMP_SUFFIX, md5_file

# {path: (size, mtime_ns, md5, when it was last used)}: an unchanged file isn't read again (the library is checked
# every 30 minutes). Kept in a file between runs once load_cache() was called.
_md5_cache: dict[str, tuple] = {}
_cache_file: Path | None = None
_cache_changed = False
_cache_lock = threading.Lock()
CACHE_VERSION = 1
FORGET_AFTER = 90 * 24 * 3600        # seconds since a file was last seen
SETTLED = 5                          # seconds, see _md5


def _md5(path: Path, st) -> str:
    global _cache_changed
    key, now = str(path), time.time()
    hit = _md5_cache.get(key)
    if hit and hit[:2] == (st.st_size, st.st_mtime_ns):
        _md5_cache[key] = (*hit[:3], now)
        return hit[2]
    md5 = md5_file(path)
    # A file written just now can change again without its time showing it (FAT drives count in steps of 2 seconds),
    # so it's only remembered once it has been left alone for a bit.
    if st.st_mtime < now - SETTLED:
        _md5_cache[key] = (st.st_size, st.st_mtime_ns, md5, now)
        _cache_changed = True
    return md5


def load_cache(path) -> None:
    """Take over the hashes the last run saved, and keep them in this file from now on."""
    global _cache_file
    _cache_file = Path(path)
    try:
        doc = json.loads(_cache_file.read_text("utf-8"))
        if doc["version"] != CACHE_VERSION:
            return
        oldest = time.time() - FORGET_AFTER
        for p, (size, mtime_ns, md5, used) in doc["files"].items():
            if isinstance(md5, str) and len(md5) == 32 and used > oldest:
                _md5_cache.setdefault(p, (size, mtime_ns, md5, used))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass                         # none yet, or damaged: the files are just read again


def save_cache() -> None:
    """Write the hashes to their file if there are new ones. Failing is fine: it only saves time."""
    global _cache_changed
    with _cache_lock:
        if _cache_file is None or not _cache_changed:
            return
        _cache_changed = False
        tmp = _cache_file.with_name(_cache_file.name + ".tmp")
        try:
            tmp.write_text(json.dumps({"version": CACHE_VERSION, "files": _md5_cache.copy()}), "utf-8")
            os.replace(tmp, _cache_file)
        except OSError:
            _cache_changed = True


@dataclass
class FileInfo:
    path: str      # relative, forward slashes
    size: int
    md5: str
    mtime: float
    readable: bool = True    # False: it's there but couldn't be read (locked, no access), so md5 is unknown


def scan_file(path, rel: str, errors: list | None = None) -> FileInfo | None:
    """One file as `rel` (a save location that's a single file), None if it isn't there."""
    p = Path(path)
    st = None
    try:
        st = p.stat()
        if not p.is_file():
            return None
        return FileInfo(rel, st.st_size, _md5(p, st), st.st_mtime)
    except FileNotFoundError:
        return None
    except OSError as ex:
        return _unreadable(rel, st, ex, errors)


def _unreadable(rel, st, ex, errors) -> FileInfo:
    """A file or folder that can't be read stays in the scan: left out, it would look deleted."""
    if errors is not None:
        errors.append(f"{rel}: {ex}")
    return FileInfo(rel, st.st_size if st else 0, "", st.st_mtime if st else 0.0, readable=False)


def scan_folder(root, errors: list | None = None) -> dict[str, FileInfo]:
    """Every file in a folder. A file or subfolder that can't be read is in it with readable=False; if the folder
    itself can't be read, that's an error."""
    out: dict[str, FileInfo] = {}
    if not root:
        return out
    root = Path(root)
    if not root.is_dir():
        return out

    def walk_failed(ex: OSError):
        if isinstance(ex, FileNotFoundError):      # deleted meanwhile
            return
        rel = Path(ex.filename).relative_to(root).as_posix()
        if rel == ".":
            raise ex
        out[rel] = _unreadable(rel, None, ex, errors)

    for dirpath, _dirs, files in os.walk(root, onerror=walk_failed):
        for fn in files:
            if fn.endswith(TMP_SUFFIX):
                continue
            full = Path(dirpath, fn)
            rel = full.relative_to(root).as_posix()
            st = None
            try:
                st = full.stat()
                out[rel] = FileInfo(rel, st.st_size, _md5(full, st), st.st_mtime)
            except FileNotFoundError:      # deleted meanwhile
                pass
            except OSError as ex:          # e.g. file locked by the running game
                out[rel] = _unreadable(rel, st, ex, errors)
    return out
