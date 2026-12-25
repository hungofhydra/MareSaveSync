"""A game's save history: the backups made before a sync replaces something, and snapshots of the whole save.

They're all zips in data\\backups\\<game>\\, named <date>_<time>_<kind>.zip, with the files under their cloud paths
(see core/folders.py). What else is known about one is JSON in the zip's comment:

    label, keep     the name the user gave it; kept ones are never cleaned up
    folders         snapshots only: {folder id: its cloud file name, or null for a folder} of what it covers, so it's
                    known which files are not in it because they didn't exist (restoring removes those)
    excludes        snapshots only: the exclusions then; what they left out is not touched
    digest          snapshots only: tells whether the save has changed since

Ones the user wants on every PC are also in the cloud, in the game's history/ folder. There the label is part of the
file name, so it can be shown without downloading the zip.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import sync
from .excludes import is_excluded
from .folders import (cloud_prefix, folder_of, folder_root, is_file_root, local_file, scan_local, stray_in_file_roots)
from .util import TMP_SUFFIX, prune_empty_dirs, safe_name

SESSION, RESTORE = "session", "before-restore"
KINDS = {SESSION: "Snapshot of the whole save", "before-sync-down": "Before a sync down",
         "cloud-before-sync-up": "The cloud's, before a sync up", RESTORE: "Before restoring"}
KEEP = 10                               # snapshots per game, besides the ones the user keeps
MAX_SIZE = 200 * 1024 * 1024            # bigger saves aren't snapshotted by themselves after each session
NAME = re.compile(r"(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)_([a-z-]+?)(?: - (.*))?\.zip")
MAX_COMMENT = 65535


@dataclass
class Entry:
    """One backup or snapshot, on this PC (path) and/or in the cloud (cloud_name)."""
    key: str                            # date, time and kind: the same on every PC
    time: float
    kind: str
    path: Path | None = None
    cloud_name: str | None = None
    size: int = 0
    files: list = field(default_factory=list)       # unknown ([]) while it's only in the cloud
    label: str = ""
    keep: bool = False
    complete: bool = False              # the whole save, not just the files a sync replaced

    @property
    def title(self) -> str:
        return KINDS.get(self.kind, self.kind)


def _parse(name: str):
    """(key, time, kind, label) from a file name, or None if it isn't one of these zips."""
    m = NAME.fullmatch(name)
    try:
        return (f"{m[1]}_{m[2]}", time.mktime(time.strptime(m[1], "%Y-%m-%d_%H-%M-%S")), m[2], m[3] or "") if m else None
    except (ValueError, OverflowError):
        return None


def entries(game: str, cloud: dict | None = None) -> list[Entry]:
    """The game's history, newest first. cloud: {file name: size} of its zips in the cloud."""
    out: dict[str, Entry] = {}
    d = sync.backup_dir(game)
    for p in d.glob("*.zip") if d.is_dir() else []:
        got = _parse(p.name)
        if not got:
            continue
        try:
            with zipfile.ZipFile(p) as z:
                files = [i.filename for i in z.infolist() if not i.is_dir()]
            size = p.stat().st_size
        except (OSError, zipfile.BadZipFile):
            continue                    # damaged (older versions could leave half a zip behind)
        note = sync.read_note(p)
        out[got[0]] = Entry(got[0], got[1], got[2], p, None, size, files, str(note.get("label") or ""),
                            bool(note.get("keep")), isinstance(note.get("folders"), dict))
    for name, size in (cloud or {}).items():
        got = _parse(name)
        if not got:
            continue
        e = out.setdefault(got[0], Entry(got[0], got[1], got[2], size=size, label=got[3], keep=True,
                                         complete=got[2] == SESSION))
        e.cloud_name = name
    return sorted(out.values(), key=lambda e: e.time, reverse=True)


def cloud_file_name(e: Entry) -> str:
    label = safe_name(e.label)[:60].strip(" .") if e.label else ""
    return f"{e.key} - {label}.zip" if label else f"{e.key}.zip"


def set_note(path: Path, **changes) -> None:
    """Change what a zip says about itself. Done on a copy, so it can't be damaged halfway."""
    note = {**sync.read_note(path), **changes}
    tmp = path.with_suffix(".tmp")
    try:
        shutil.copy2(path, tmp)
        with zipfile.ZipFile(tmp, "a") as z:
            z.comment = json.dumps({k: v for k, v in note.items() if v not in ("", False)}).encode("utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


# ------------------------------------------------------------ taking snapshots
class TooBig(Exception):
    pass


def snapshot(game: str, roots: dict, excludes, label: str = "", keep: bool = False, max_size: int | None = None,
             log=print) -> Path | None:
    """Zip the whole save as it is on this PC. None if there's nothing to save, or (unless it's labelled or kept)
    it hasn't changed since the last snapshot. Raises TooBig, or OSError if a file can't be read."""
    errors: list = []
    stray = lambda files: stray_in_file_roots(files, roots)  # noqa: E731
    scan = scan_local(roots, errors)
    files = {r: f for r, f in scan.items() if not is_excluded(r, excludes) and r not in stray(scan)}
    bad = [r for r, f in files.items() if not f.readable]
    if bad:
        raise OSError(f"{bad[0]} can't be read" + (f" (and {len(bad) - 1} more)" if len(bad) > 1 else ""))
    if not files:
        return None
    size = sum(f.size for f in files.values())
    if max_size is not None and size > max_size:
        raise TooBig(f"the save is {size / 1024 / 1024:.0f} MB")
    digest = hashlib.sha256("\n".join(f"{r}\0{files[r].md5}" for r in sorted(files)).encode("utf-8")).hexdigest()
    d = sync.backup_dir(game)
    if not label and not keep:
        last = max(d.glob(f"*_{SESSION}.zip"), default=None) if d.is_dir() else None
        if last and sync.read_note(last).get("digest") == digest:
            return None
    note = {"digest": digest, "folders": {fid: p.cloud_name if is_file_root(p) else None
                                          for fid, p in roots.items() if p}, "excludes": list(excludes)}
    if label:
        note["label"] = label
    if keep:
        note["keep"] = True
    comment = json.dumps(note).encode("utf-8")
    if len(comment) > MAX_COMMENT:      # thousands of exclusions: then it's only known what is in it
        note.pop("folders")
        note.pop("excludes")
        comment = json.dumps(note).encode("utf-8")
    with sync.new_zip(game, SESSION) as (z, zp):
        for r in files:
            z.write(local_file(roots, r)[1], r)
        z.comment = comment
    sync.prune(d, SESSION, KEEP)
    log(f"{game}: snapshot of {len(files)} save file(s) kept in {zp}")
    return zp


# ------------------------------------------------------------------- restoring
@dataclass
class RestorePlan:
    path: Path
    write: list = field(default_factory=list)       # files that will be put back
    delete: list = field(default_factory=list)      # files that didn't exist then (whole snapshots only)
    same: list = field(default_factory=list)        # already as they were
    skipped: list = field(default_factory=list)     # excluded, or their save folder isn't set on this PC

    @property
    def empty(self) -> bool:
        return not self.write and not self.delete


def _target(roots: dict, rel: str) -> Path | None:
    """Where a file of a zip goes on this PC, None if nowhere."""
    parts = rel.split("/")
    if "\\" in rel or ":" in rel or any(p in ("", ".", "..") for p in parts):
        return None                     # never outside the save folder
    if re.fullmatch(r"@\d+", parts[0]) and len(parts) > 1 and parts[0][1:] not in roots:
        return None                     # an extra save folder that was removed since
    root = folder_root(roots, rel)
    if not root or (is_file_root(root) and rel != cloud_prefix(folder_of(rel, roots)) + root.cloud_name):
        return None
    return local_file(roots, rel)[1]


def plan_restore(path: Path, roots: dict, excludes) -> RestorePlan:
    """What restoring a zip would change on this PC."""
    plan = RestorePlan(Path(path))
    errors: list = []
    local = scan_local(roots, errors)
    if any(not f.readable for f in local.values()):
        raise OSError(f"Some save files can't be read (is the game still running?):\n{errors[0]}")
    note = sync.read_note(path)
    with zipfile.ZipFile(path) as z:
        names = {i.filename for i in z.infolist() if not i.is_dir()}
        for rel in sorted(names):
            if _target(roots, rel) is None or is_excluded(rel, excludes):
                plan.skipped.append(rel)
            elif rel in local and hashlib.md5(z.read(rel)).hexdigest() == local[rel].md5:
                plan.same.append(rel)
            else:
                plan.write.append(rel)
    covered = note.get("folders")
    if isinstance(covered, dict):
        then = note.get("excludes") or []
        lower = {n.casefold() for n in names}
        for rel in local:
            fid = folder_of(rel, roots)
            root = roots[fid]
            if is_file_root(root) or fid not in covered or covered[fid] is not None:
                continue                # not a folder then or now: what else is in it isn't this snapshot's business
            if rel.casefold() not in lower and not is_excluded(rel, excludes) and not is_excluded(rel, then):
                plan.delete.append(rel)
    return plan


def restore(plan: RestorePlan, game: str, roots: dict, log=print) -> Path | None:
    """Put the files back. What they replace is zipped first; returns that zip (None if nothing was replaced)."""
    affected = {r: local_file(roots, r)[1] for r in plan.write + plan.delete}
    with zipfile.ZipFile(plan.path) as z:
        bad = z.testzip()
        if bad:
            raise OSError(f"The backup is damaged ({bad}), so nothing was changed.")
        data = sorted((z.getinfo(r) for r in plan.write), key=lambda i: i.date_time)
        backup = sync.backup_files(affected, game, kind=RESTORE)
        # Oldest first and with the time of now: the restored save is the newest one there is (which is what a
        # conflict question shows), and games that look for their latest slot still find the same one.
        for info in data:
            dest = affected[info.filename]
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + TMP_SUFFIX)
            try:
                with z.open(info) as src, open(tmp, "wb") as out:
                    shutil.copyfileobj(src, out)
                if dest.exists():
                    os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)      # Windows doesn't replace read-only files
                os.replace(tmp, dest)
            finally:
                tmp.unlink(missing_ok=True)
            log(f"Restored  {info.filename}")
    for root in {folder_root(roots, r) for r in plan.write}:
        if is_file_root(root):
            root.apply()
    for rel in plan.delete:
        root, p = local_file(roots, rel)
        p.unlink(missing_ok=True)
        prune_empty_dirs(p.parent, root)
        log(f"Removed (not in the snapshot)  {rel}")
    return backup


def fix_base(base: dict, plan: RestorePlan, local: dict, cloud: dict) -> dict:
    """The sync baseline after restoring. A restored file that's now as it was at the last sync looks unchanged here,
    so newer cloud saves would silently replace it: forget it, and the user is asked which to keep."""
    return {r: md5 for r, md5 in base.items()
            if not (r in plan.write and r in local and local[r].md5 == md5 and r in cloud and cloud[r].md5 != md5)}
