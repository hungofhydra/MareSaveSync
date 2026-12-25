"""Sync plans and running them (with zip backups of whatever gets overwritten)."""
from __future__ import annotations

import os
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from ..paths import app_dir
from .diff import CHANGED, CLOUD_ONLY, LOCAL_ONLY
from .folders import is_file_root, local_file
from .util import prune_empty_dirs, safe_name


@dataclass
class SyncPlan:
    direction: str                     # "up" (PC -> cloud) or "down" (cloud -> PC)
    transfer: list = field(default_factory=list)
    delete: list = field(default_factory=list)
    at_risk: list = field(default_factory=list)   # changes on the target that will be lost

    @property
    def empty(self) -> bool:
        return not self.transfer and not self.delete


def make_plan(diff, direction: str, mirror_deletes: bool = True) -> SyncPlan:
    up = direction == "up"
    src_only = LOCAL_ONLY if up else CLOUD_ONLY
    dst_only = CLOUD_ONLY if up else LOCAL_ONLY
    target = "cloud" if up else "local"
    plan = SyncPlan(direction)
    for e in diff:
        if e.status in (src_only, CHANGED):
            plan.transfer.append(e)
        elif e.status == dst_only and mirror_deletes:
            plan.delete.append(e)
        else:
            continue
        if e.changed_side in (target, "both") or (e.status == CHANGED and e.changed_side is None):
            plan.at_risk.append(e)
    return plan


def _each(fn, items, workers: int) -> None:
    """fn(item) for every item, up to `workers` at the same time. After an error no more are started; the ones
    under way finish first, then the error is raised."""
    items = list(items)
    if workers < 2 or len(items) < 2:
        for it in items:
            fn(it)
        return
    todo, errors, taking = iter(items), [], threading.Lock()

    def work():
        while True:
            with taking:
                it = None if errors else next(todo, None)
            if it is None:
                return
            try:
                fn(it)
            except BaseException as ex:
                errors.append(ex)
    # Not a ThreadPoolExecutor: closing the app would wait for everything still in its queue.
    threads = [threading.Thread(target=work, daemon=True) for _ in range(min(workers, len(items)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]


def _prune(d: Path, kind: str, keep: int) -> None:
    """Keep the newest backups of each kind: the cloud ones, made more often, don't push out the local ones."""
    for old in sorted(d.glob(f"*_{kind}.zip"))[:-keep]:
        old.unlink(missing_ok=True)


def backup_files(files: dict, game: str, keep: int = 20):
    """Zip local files ({cloud path: file on this PC}) that are about to be replaced or deleted."""
    files = {r: p for r, p in files.items() if Path(p).is_file()}
    if not files:
        return None
    d = app_dir() / "backups" / safe_name(game)
    d.mkdir(parents=True, exist_ok=True)
    zp = d / f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_before-sync-down.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for r, p in files.items():
            z.write(p, r)
    _prune(d, "before-sync-down", keep)
    return zp


def backup_cloud(backend, game: str, rels, keep: int = 20):
    """Zip the cloud versions of files that are about to be overwritten (in a conflict) or deleted."""
    if not rels:
        return None
    d = app_dir() / "backups" / safe_name(game)
    d.mkdir(parents=True, exist_ok=True)
    zp = d / f"{time.strftime('%Y-%m-%d_%H-%M-%S')}_cloud-before-sync-up.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        writing = threading.Lock()

        def add(r):
            data = backend.read_bytes(game, r)
            with writing:
                z.writestr(r, data)
        _each(add, rels, getattr(backend, "workers", 1))
    _prune(d, "cloud-before-sync-up", keep)
    return zp


def execute_plan(plan: SyncPlan, backend, game: str, roots: dict, log=print):
    """roots: {folder id: path on this PC} (see core/folders.py)."""
    total = len(plan.transfer) + len(plan.delete)
    workers = getattr(backend, "workers", 1)      # how many files the storage takes at the same time
    i = 0
    backup = None
    counting = threading.Lock()

    def step(what, path):
        nonlocal i
        with counting:
            i += 1
            log(f"[{i}/{total}] {what}  {path}")

    def upload(e):
        step("Upload", e.path)
        backend.upload(game, e.path, local_file(roots, e.path)[1], e.local.mtime)

    def download(same_file):
        for e in same_file:
            step("Download", e.path)
            dest = local_file(roots, e.path)[1]
            dest.parent.mkdir(parents=True, exist_ok=True)
            backend.download(game, e.path, dest)
            if e.cloud and e.cloud.mtime:
                try:
                    os.utime(dest, (time.time(), e.cloud.mtime))
                except OSError:
                    pass

    if plan.direction == "up":
        risky = list(dict.fromkeys(e.path for e in plan.at_risk + plan.delete if e.cloud))
        if risky:
            backup = backup_cloud(backend, game, risky)
            log(f"Backed up {len(risky)} cloud file(s) to {backup}")
        _each(upload, plan.transfer, workers)
        for e in plan.delete:                     # only once everything is uploaded
            step("Delete from cloud", e.path)
            backend.delete(game, e.path)
    else:
        for root in roots.values():
            if root:                    # a single-file save location: its folder
                (Path(root).parent if is_file_root(root) else Path(root)).mkdir(parents=True, exist_ok=True)
        affected = [e.path for e in plan.transfer if e.local] + [e.path for e in plan.delete]
        backup = backup_files({r: local_file(roots, r)[1] for r in affected}, game)
        if backup:
            log(f"Backed up {len(affected)} local file(s) to {backup}")
        by_file: dict[str, list] = {}             # names differing only in case are one file on Windows: in turn
        for e in plan.transfer:
            by_file.setdefault(os.path.normcase(local_file(roots, e.path)[1]), []).append(e)
        _each(download, by_file.values(), workers)
        for e in plan.delete:                     # only once everything is downloaded
            step("Delete on this PC", e.path)
            root, p = local_file(roots, e.path)
            try:
                p.unlink()
            except FileNotFoundError:
                pass
            prune_empty_dirs(p.parent, root)
    return backup
