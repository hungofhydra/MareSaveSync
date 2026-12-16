"""Comparing this PC with the cloud, file by file."""
from __future__ import annotations

from dataclasses import dataclass

from .excludes import is_excluded, matching_patterns
from .scan import FileInfo

SAME, LOCAL_ONLY, CLOUD_ONLY, CHANGED, EXCLUDED, UNREADABLE = (
    "same", "local_only", "cloud_only", "changed", "excluded", "unreadable")


@dataclass
class DiffEntry:
    path: str
    status: str
    local: FileInfo | None = None
    cloud: FileInfo | None = None
    hint: str = ""
    changed_side: str | None = None   # "local" | "cloud" | "both" | None (unknown)


def _under(rel: str, paths: set) -> bool:
    """Whether rel is one of these paths or inside one of them."""
    parts = rel.split("/")
    return any("/".join(parts[:i]) in paths for i in range(1, len(parts) + 1))


def _unreadable(files) -> set[str]:
    return {r for r, f in files.items() if not f.readable}


def compute_diff(local, cloud, excludes, base=None, unset=None) -> list[DiffEntry]:
    """Compare this PC with the cloud.

    `base` is {path: md5} of the state both sides shared after this PC's last
    sync. It lets us tell *which* side changed (and spot conflicts).
    `unset` is {cloud prefix: name} of save folders not set on this PC; their files are left alone.
    So are files that couldn't be read (UNREADABLE): they may be changed or not, but they aren't deleted.
    """
    base = base or {}
    unset = unset or {}
    bad_local, bad_cloud = _unreadable(local), _unreadable(cloud)
    out = []
    for rel in sorted(set(local) | set(cloud), key=str.lower):
        l, c = local.get(rel), cloud.get(rel)
        e = DiffEntry(rel, SAME, l, c)
        hits = matching_patterns(rel, excludes)
        skip = next((n for p, n in unset.items() if rel.startswith(p)), None)
        if skip is not None:
            e.status, e.hint = EXCLUDED, f"Folder “{skip}” not set on this PC"
        elif hits:
            e.status, e.hint = EXCLUDED, f"Matches {hits[0]}"
        elif _under(rel, bad_local):
            e.status, e.hint = UNREADABLE, "Couldn't be read on this PC"
        elif _under(rel, bad_cloud):
            e.status, e.hint = UNREADABLE, "Couldn't be read in the cloud"
        elif l and c:
            if l.md5 != c.md5:
                e.status = CHANGED
                b = base.get(rel)
                if b == c.md5:
                    e.changed_side, e.hint = "local", "Changed on this PC"
                elif b == l.md5:
                    e.changed_side, e.hint = "cloud", "Changed in cloud"
                elif b:
                    e.changed_side, e.hint = "both", "Changed on both sides"
                else:
                    e.hint = "This PC is newer" if l.mtime >= c.mtime else "Cloud is newer"
        elif l:
            e.status = LOCAL_ONLY
            if rel in base:
                e.changed_side, e.hint = "cloud", "Deleted from cloud"
            else:
                e.changed_side, e.hint = "local", "New on this PC"
        else:
            e.status = CLOUD_ONLY
            if rel in base:
                e.changed_side, e.hint = "local", "Deleted on this PC"
            else:
                e.changed_side, e.hint = "cloud", "New in cloud"
        out.append(e)
    return out


def baseline(local, cloud, excludes, old=None) -> dict[str, str]:
    """What both sides share now. Files that couldn't be read keep what's known of them from `old`."""
    bad = _unreadable(local) | _unreadable(cloud)
    kept = {r: md5 for r, md5 in (old or {}).items() if _under(r, bad)}
    return kept | {r: l.md5 for r, l in local.items()
                   if r in cloud and l.readable and cloud[r].readable and cloud[r].md5 == l.md5
                   and not is_excluded(r, excludes)}


def emptied(diff, direction: str) -> list[DiffEntry]:
    """The files a sync in this direction would delete because a whole save folder is empty or missing on the side
    it copies from. That's rarely meant: the game was reinstalled, a drive isn't connected, …"""
    up = direction == "up"
    gone: dict[str, list] = {}
    filled = set()
    for e in diff:
        head = e.path.split("/", 1)[0]
        folder = head if head.startswith("@") and "/" in e.path else ""      # see core/folders.py
        if e.status == (CLOUD_ONLY if up else LOCAL_ONLY):
            gone.setdefault(folder, []).append(e)
        elif e.status in (SAME, CHANGED, LOCAL_ONLY, CLOUD_ONLY):
            filled.add(folder)
    return [e for folder, entries in gone.items() if folder not in filled for e in entries]


def emptied_warning(diff) -> str:
    """For the save conflict question: what each choice would delete, "" if no save folder is empty."""
    n = lambda k: "1 file" if k == 1 else f"{k} files"  # noqa: E731
    lines = []
    up, down = len(emptied(diff, "up")), len(emptied(diff, "down"))
    if up:
        lines.append(f"A save folder on this PC is empty or missing, but the cloud has {n(up)} for it. "
                     "Keeping this PC's saves would delete them from the cloud.")
    if down:
        lines.append(f"The cloud has no files for a save folder that has {n(down)} on this PC. "
                     "Keeping the cloud saves would delete them here.")
    return "\n".join(lines)


def auto_direction(diff):
    """Decide an automatic sync direction: None (in sync), "up", "down" or "ask" (conflict/unknown, or a
    whole save folder would be deleted)."""
    pending = [e for e in diff if e.status not in (SAME, EXCLUDED, UNREADABLE)]
    if not pending:
        return None
    sides = {e.changed_side for e in pending}
    way = "up" if sides <= {"local"} else "down" if sides <= {"cloud"} else "ask"
    return "ask" if way != "ask" and emptied(diff, way) else way
