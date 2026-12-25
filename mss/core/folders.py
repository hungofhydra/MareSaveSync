"""A game can keep its saves in several folders.

The first (main) folder is the root of the game's cloud saves, as in older versions. Each extra folder is
stored under its own top-level cloud folder "@<id>/". The list of extra folders ({"id", "name"}) is kept in
the game's cloud config so every PC knows it; where each folder is on this PC is in this PC's settings
(the main one in "local_path", the extra ones in "folders": {id: path}).

Any of them can be a single file instead (an emulator's .srm in a folder shared by all its games). Then the
config says which name the file has in the cloud ("main_file", or "file" in the extra folder's entry), so each PC
can call it what it likes, and local_roots() gives a FileRoot for it.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from .scan import FileInfo, scan_file, scan_folder

MAIN = ""                # id of the main folder


class FileRoot(str):
    """A save location that's one file: its path, plus the name it has in the cloud."""

    cloud_name: str

    def __new__(cls, path, cloud_name):
        s = super().__new__(cls, path)
        s.cloud_name = cloud_name
        return s

    # For a location that isn't really a file (the registry, see core/registry.py):
    made_up = False

    def refresh(self) -> None:
        """Bring the file up to date before it's looked at."""

    def apply(self) -> None:
        """Take over the file after it was replaced."""


def is_file_root(p) -> bool:
    return isinstance(p, FileRoot)


def file_name(cfg, fid) -> str | None:
    """The cloud name of a save location that's a single file, None for a folder."""
    if fid == MAIN:
        return (cfg or {}).get("main_file") or None
    return next((f.get("file") for f in extra_folders(cfg) if f["id"] == fid), None) or None


def set_file_name(cfg, fid, name) -> None:
    """Make a save location a single file (its cloud name), or a folder again (name None)."""
    holder = cfg if fid == MAIN else next(f for f in extra_folders(cfg) if f["id"] == fid)
    holder.pop("registry", None)
    key = "main_file" if fid == MAIN else "file"
    if name:
        holder[key] = name
    else:
        holder.pop(key, None)


def registry_keys(cfg, fid) -> list[str]:
    """The registry keys a save location stands for ([] for real folders and files), see core/registry.py."""
    holder = (cfg or {}) if fid == MAIN else next((f for f in extra_folders(cfg) if f["id"] == fid), {})
    return list(holder.get("registry") or [])


def extra_folders(cfg) -> list[dict]:
    return [f for f in (cfg or {}).get("folders", []) if f.get("id")]


def cloud_prefix(fid: str) -> str:
    return f"@{fid}/" if fid else ""


def new_id(cfg) -> str:
    used = [int(f["id"]) for f in extra_folders(cfg) if str(f["id"]).isdigit()]
    return str(max(used, default=1) + 1)


def local_roots(gs: dict, cfg) -> dict[str, str | None]:
    """{folder id: path on this PC or None} for the main folder and every extra folder of the game."""
    paths = gs.get("folders") or {}
    roots = {MAIN: gs.get("local_path") or None, **{f["id"]: paths.get(f["id"]) or None for f in extra_folders(cfg)}}
    for fid, p in roots.items():
        name = file_name(cfg, fid)
        if p and name:
            roots[fid] = FileRoot(p, name)
    return roots


def unset_prefixes(gs: dict, cfg) -> dict[str, str]:
    """{cloud prefix: folder name} of the extra folders that have no path on this PC (never synced here)."""
    paths = gs.get("folders") or {}
    return {cloud_prefix(f["id"]): f.get("name") or f["id"] for f in extra_folders(cfg) if not paths.get(f["id"])}


def folder_of(rel: str, ids) -> str:
    """Which folder a cloud path belongs to (MAIN unless it starts with a known extra folder's prefix)."""
    head = rel.split("/", 1)[0]
    return head[1:] if head.startswith("@") and "/" in rel and head[1:] in ids else MAIN


def scan_local(roots: dict, errors: list | None = None) -> dict[str, FileInfo]:
    """Every save folder on this PC as one tree of cloud paths."""
    out: dict[str, FileInfo] = {}
    for fid, path in roots.items():
        if not path:
            continue
        pre = cloud_prefix(fid)
        if is_file_root(path):
            path.refresh()
            fi = scan_file(path, pre + path.cloud_name, errors)
            if fi:
                out[fi.path] = fi
            continue
        for rel, fi in scan_folder(path, errors).items():
            out[pre + rel] = replace(fi, path=pre + rel) if pre else fi
    return out


def folder_root(roots: dict, rel: str):
    """The save folder (or file) on this PC that a cloud path belongs to."""
    return roots[folder_of(rel, roots)]


def local_file(roots: dict, rel: str) -> tuple[Path, Path]:
    """(folder root, file) on this PC for a cloud path. The folder must be set on this PC."""
    fid = folder_of(rel, roots)
    root = roots[fid]
    if is_file_root(root):
        return Path(root).parent, Path(root)
    return Path(root), Path(root) / rel[len(cloud_prefix(fid)):]


def stray_in_file_roots(cloud: dict, roots: dict) -> set[str]:
    """Cloud paths in a single-file save location's area other than its file (left from when it was a folder).
    They're left out of the comparison: syncing one down would overwrite the save file."""
    files = {fid: cloud_prefix(fid) + p.cloud_name for fid, p in roots.items() if is_file_root(p)}
    return {rel for rel in cloud if (fid := folder_of(rel, roots)) in files and rel != files[fid]}


def root_exists(p) -> bool:
    if is_file_root(p) and p.made_up:
        return True
    return bool(p) and (Path(p).is_file() if is_file_root(p) else Path(p).is_dir())


def to_cloud_rel(roots: dict, path) -> str | None:
    """Cloud path of a file or folder on this PC ("" for the main folder itself), None if it's in none of them."""
    p = Path(path).resolve()
    for fid, root in roots.items():
        if not root:
            continue
        try:
            rel = p.relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            continue
        return (cloud_prefix(fid) + ("" if rel == "." else rel)).rstrip("/")
    return None


def overlaps(a, b) -> bool:
    a, b = Path(a).resolve(), Path(b).resolve()
    return a == b or a in b.parents or b in a.parents
