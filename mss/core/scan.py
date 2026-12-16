"""Scanning a save folder into {relative path: FileInfo}."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .util import TMP_SUFFIX, md5_file

# {(path, size, mtime_ns): md5}: an unchanged file isn't read again (the library is checked every 30 minutes)
_md5_cache: dict[tuple, str] = {}


def _md5(path: Path, st) -> str:
    key = (str(path), st.st_size, st.st_mtime_ns)
    md5 = _md5_cache.get(key)
    if md5 is None:
        md5 = _md5_cache[key] = md5_file(path)
    return md5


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
