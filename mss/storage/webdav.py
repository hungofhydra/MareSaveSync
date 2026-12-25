"""Storage on a WebDAV server: Nextcloud, ownCloud, a NAS, …

The layout is the one of FolderBackend (<url>/MareSaveSync/<game>/files/…), so a folder synced by the server's own
client can be used on another PC.

WebDAV has no checksums, which comparing saves needs. So each game has a hashes.json: {path: [etag, md5, size, mtime]}.
The server changes a file's etag whenever its contents change, so an entry only counts while its etag is the file's;
a file without a good entry (changed by something else, or two PCs wrote hashes.json at once) is downloaded and hashed.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from .. import CLOUD_ROOT
from ..core.scan import FileInfo
from ..core.util import TMP_SUFFIX, safe_name
from .common import (ART_JSON, ART_SUB, CONFIG_NAME, HISTORY_SUB, INFO_JSON, PLAYTIME_SUB, SHARED_JSON,
                     _group_playtime, _playtime_entry, _playtime_seen, _replace)

HASHES = "hashes.json"
TIMEOUT = (15, 120)                     # seconds to connect, and to wait for data
PROPS = (b'<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/>'
         b'<d:getcontentlength/><d:getlastmodified/><d:getetag/></d:prop></d:propfind>')


class DavError(OSError):
    pass


class DavBackend:
    kind = "webdav"

    def __init__(self, url: str, user: str = "", password: str = ""):
        import requests
        url = (url or "").strip().rstrip("/")
        if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).netloc:
            raise ValueError("The WebDAV address must start with https:// (or http://). Check Settings.")
        self.lock = threading.RLock()
        self._http = requests.Session()
        self._http.trust_env = False                # a .netrc would replace the sign-in from Settings
        self._http.proxies = requests.utils.getproxies()
        if user:
            # as UTF-8: requests itself would send names and passwords as Latin-1
            self._http.auth = (user.encode("utf-8"), password.encode("utf-8"))
        self.url = url
        self._base = unquote(urlsplit(url).path).rstrip("/")
        self._made: set[str] = set()                # folders known to exist
        self._dirs: dict[str, str] = {}             # game -> its folder's name, removed ones included
        self._removed: set[str] = set()
        self._added: dict[str, float] = {}
        self._pt_seen: dict[tuple, tuple] = {}
        self._hashes: dict[str, dict] = {}          # game -> what this PC knows for its hashes.json
        if self._propfind("", 0) is None:
            raise DavError(f"The WebDAV folder wasn't found: {url}")
        self._mkdir(CLOUD_ROOT)

    def describe(self) -> str:
        return f"WebDAV: {urlsplit(self.url).hostname}{self._base}"

    # ---------------------------------------------------------- low level
    def _url(self, path: str) -> str:
        return self.url + "".join("/" + quote(p, safe="") for p in path.split("/") if p)

    def _request(self, method, path, ok=(200, 201, 204, 207), **kw):
        """Send a request; the answer's status must be in `ok`."""
        import requests
        problem = None
        try:
            r = self._http.request(method, self._url(path), timeout=TIMEOUT, allow_redirects=False, **kw)
        except requests.exceptions.SSLError as ex:
            problem = f"The server's certificate isn't trusted: {ex}"
        if problem:                                 # outside the except: a bad certificate isn't being offline
            raise DavError(problem)
        if r.status_code in ok:
            return r
        r.close()
        if 300 <= r.status_code < 400:
            raise DavError(f"The WebDAV server says the address is {r.headers.get('Location')}. Use that in Settings.")
        if r.status_code == 401:
            raise PermissionError("The WebDAV server didn't accept the user name or password. Check Settings.")
        text = {403: "access denied", 404: "not found", 423: "the file is locked", 507: "the storage is full"}.get(
            r.status_code, r.reason)
        raise DavError(f"WebDAV: {method} {path or '/'} failed: {r.status_code} {text}")

    def _propfind(self, path, depth) -> list[tuple] | None:
        """[(path, is it a folder, size, mtime, etag)] of a file or folder (depth 1: and what's in it), None if it
        doesn't exist."""
        r = self._request("PROPFIND", path, ok=(207, 404), data=PROPS,
                          headers={"Depth": str(depth), "Content-Type": "application/xml; charset=utf-8"})
        if r.status_code == 404:
            return None
        try:
            tree = ET.fromstring(r.content)
        except ET.ParseError:
            raise DavError(f"{self.url} doesn't answer like a WebDAV server. Check the address in Settings.") from None
        out = []
        for resp in tree.iter("{DAV:}response"):
            href = unquote(urlsplit(resp.findtext("{DAV:}href", "").strip()).path).rstrip("/")
            if href != self._base and not href.startswith(self._base + "/"):
                continue
            get = lambda name: next((e.text for e in resp.iter("{DAV:}" + name) if e.text), "")  # noqa: E731,B023
            try:
                mtime = parsedate_to_datetime(get("getlastmodified")).timestamp()
            except (TypeError, ValueError):
                mtime = 0.0
            size = int(get("getcontentlength") or 0)
            etag = get("getetag").removeprefix("W/").strip('"') or f"{size}-{mtime}"
            out.append((href[len(self._base):].strip("/"), resp.find(".//{DAV:}collection") is not None, size, mtime,
                        etag))
        return out

    def _children(self, path) -> list[tuple]:
        return [e for e in self._propfind(path, 1) or [] if e[0] != path.strip("/")]

    def _mkdir(self, path) -> None:
        """Make a folder, and the ones it's in."""
        parts = [p for p in path.split("/") if p]
        for i in range(1, len(parts) + 1):
            p = "/".join(parts[:i])
            if p not in self._made:
                r = self._request("MKCOL", p, ok=(201, 301, 405))        # 405 (and Apache's 301): it's there already
                r.close()
                self._made.add(p)

    def _delete(self, path) -> None:
        self._request("DELETE", path, ok=(200, 202, 204, 404))
        self._made = {p for p in self._made if p != path and not p.startswith(path + "/")}

    def _put(self, path, data) -> None:
        """Write a file. It's uploaded under another name first, so a cut connection can't leave half of it."""
        folder = path.rsplit("/", 1)[0]
        tmp = path + TMP_SUFFIX
        for last in (False, True):
            self._mkdir(folder)
            r = self._request("PUT", tmp, ok=(200, 201, 204) if last else (200, 201, 204, 404, 409), data=data)
            if r.status_code < 400:
                break
            self._made.clear()                      # the folder was deleted by someone else: make it again
            if hasattr(data, "seek"):
                data.seek(0)
        try:
            self._request("MOVE", tmp, headers={"Destination": self._url(path), "Overwrite": "T"})
        except BaseException:
            try:
                self._delete(tmp)
            except Exception:
                pass
            raise

    def _get(self, path) -> bytes | None:
        r = self._request("GET", path, ok=(200, 404))
        return r.content if r.status_code == 200 else None

    def _download(self, path, dest) -> None:
        dest = Path(dest)
        tmp = dest.with_name(dest.name + TMP_SUFFIX)
        try:
            with self._request("GET", path, ok=(200,), stream=True) as r, open(tmp, "wb") as fh:
                for block in r.iter_content(1 << 20):
                    fh.write(block)
            _replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)

    def _read_json(self, path) -> dict | None:
        data = self._get(path)
        try:
            doc = json.loads(data.decode("utf-8")) if data else None
        except ValueError:
            return None
        return doc if isinstance(doc, dict) else None

    def _write_json(self, path, doc) -> None:
        self._put(path, json.dumps(doc, indent=2).encode("utf-8"))

    # --------------------------------------------------------------- games
    def list_games(self):
        dirs, removed, added = {}, set(), {}
        for path, is_dir, _size, mtime, _etag in self._children(CLOUD_ROOT):
            folder = path.rsplit("/", 1)[-1]
            data = self._get(f"{path}/{CONFIG_NAME}") if is_dir and not folder.startswith(".") else None
            if data is None:
                continue
            try:
                cfg = json.loads(data.decode("utf-8"))
            except ValueError:
                cfg = {}
            name = cfg.get("name", folder)
            dirs[name] = folder
            if cfg.get("removed"):
                removed.add(name)
            added[name] = float(cfg.get("added") or mtime)
        self._dirs, self._removed, self._added = dirs, removed, added
        return sorted((g for g in dirs if g not in removed), key=str.lower)

    def added_times(self) -> dict[str, float]:
        """{game: when it was added to the library} as of the last list_games()."""
        return dict(self._added)

    def _dir(self, game) -> str:
        if game not in self._dirs:
            self.list_games()
        if game not in self._dirs:
            raise KeyError(f"Game {game!r} not found in storage")
        return f"{CLOUD_ROOT}/{self._dirs[game]}"

    def create_game(self, name):
        if name in self.list_games():
            raise ValueError(f"A game called {name!r} already exists.")
        if name in self._removed:                 # added again: bring back its playtime, art and exclusions
            cfg = self.get_game_config(name)
            cfg.pop("removed", None)
            cfg["added"] = self._added[name] = time.time()
            self.set_game_config(name, cfg)
            self._removed.discard(name)
            return
        taken = {p.rsplit("/", 1)[-1].casefold() for p, *_ in self._children(CLOUD_ROOT)}
        folder, n = safe_name(name), 2
        while folder.casefold() in taken:
            folder, n = f"{safe_name(name)} ({n})", n + 1
        self._mkdir(f"{CLOUD_ROOT}/{folder}/files")
        self._dirs[name] = folder
        self._added[name] = time.time()
        self.set_game_config(name, {"excludes": [], "added": self._added[name]})

    def delete_game(self, name, purge=False):
        """Hides the game from the library, keeping everything. purge: delete its whole folder instead."""
        if purge:
            self._delete(self._dir(name))
            self._dirs.pop(name, None)
            self._removed.discard(name)
            self._hashes.pop(name, None)
            for k in [k for k in self._pt_seen if k[0] == name]:
                del self._pt_seen[k]
            return
        cfg = self.get_game_config(name)
        cfg["removed"] = True
        self.set_game_config(name, cfg)
        self._removed.add(name)

    def get_game_config(self, name):
        data = self._get(f"{self._dir(name)}/{CONFIG_NAME}")
        cfg = json.loads(data.decode("utf-8")) if data else {}
        cfg.setdefault("excludes", [])
        return cfg

    def set_game_config(self, name, cfg):
        self._write_json(f"{self._dir(name)}/{CONFIG_NAME}", dict(cfg, name=name))

    # --------------------------------------------------------------- files
    def _file(self, name, rel) -> str:
        return f"{self._dir(name)}/files/{rel}"

    def _walk(self, path):
        for e in self._children(path):              # one level at a time: many servers refuse "Depth: infinity"
            if e[1]:
                yield from self._walk(e[0])
            elif not e[0].endswith(TMP_SUFFIX):
                yield e

    def list_files(self, name):
        root = f"{self._dir(name)}/files"
        stored = (self._read_json(f"{self._dir(name)}/{HASHES}") or {}).get("files")
        stored = stored if isinstance(stored, dict) else {}
        mine = self._hashes.get(name, {})
        out, known = {}, {}
        for path, _is_dir, size, mtime, etag in self._walk(root):
            rel = path[len(root) + 1:]
            hit = next((h for h in (mine.get(rel), stored.get(rel))
                        if isinstance(h, list) and len(h) == 4 and h[0] == etag), None)
            if hit is None:
                data = self._get(path)
                if data is None:                    # deleted meanwhile
                    continue
                hit = [etag, hashlib.md5(data).hexdigest(), len(data), mtime]
            known[rel] = hit
            out[rel] = FileInfo(rel, int(hit[2]), str(hit[1]), float(hit[3]))
        self._hashes[name] = known
        if known != stored:
            try:
                self._write_json(f"{self._dir(name)}/{HASHES}", {"version": 1, "files": known})
            except OSError:
                pass                                # it only saves the other PCs time
        return out

    def upload(self, name, rel, src, mtime):
        path = self._file(name, rel)
        data = Path(src).read_bytes()               # hashed and sent as one: the file can't change in between
        self._put(path, data)
        found = self._propfind(path, 0)
        if found:
            self._hashes.setdefault(name, {})[rel] = [found[0][4], hashlib.md5(data).hexdigest(), len(data),
                                                      float(mtime)]

    def download(self, name, rel, dest):
        self._download(self._file(name, rel), dest)

    def delete(self, name, rel):
        path, root = self._file(name, rel), f"{self._dir(name)}/files"
        self._delete(path)
        self._hashes.get(name, {}).pop(rel, None)
        folder = path.rsplit("/", 1)[0]
        while folder != root and not self._children(folder):      # don't leave empty folders behind
            self._delete(folder)
            folder = folder.rsplit("/", 1)[0]

    def read_bytes(self, name, rel):
        data = self._get(self._file(name, rel))
        if data is None:
            raise FileNotFoundError(f"{rel!r} not found in cloud for {name!r}")
        return data

    def clear_saves(self, name):
        root = f"{self._dir(name)}/files"
        self._delete(root)
        self._mkdir(root)
        self._hashes.pop(name, None)

    # ------------------------------------------------- snapshots kept in the cloud
    def history_files(self, name) -> dict[str, int]:
        return {p.rsplit("/", 1)[-1]: size for p, is_dir, size, *_ in self._children(f"{self._dir(name)}/{HISTORY_SUB}")
                if not is_dir and p.endswith(".zip")}

    def upload_history(self, name, fname, src):
        with open(src, "rb") as fh:
            self._put(f"{self._dir(name)}/{HISTORY_SUB}/{fname}", fh if os.path.getsize(src) else b"")

    def download_history(self, name, fname, dest):
        self._download(f"{self._dir(name)}/{HISTORY_SUB}/{fname}", dest)

    def delete_history(self, name, fname):
        self._delete(f"{self._dir(name)}/{HISTORY_SUB}/{fname}")

    # ------------------------------------------------------------ playtime
    def _playtime(self, game):
        for path, is_dir, *_ in self._children(f"{self._dir(game)}/{PLAYTIME_SUB}"):
            e = self._read_json(path) if not is_dir and path.endswith(".json") else None
            if e:
                yield dict(e, game=game)

    def read_all_stats(self):
        self.list_games()
        entries = []
        for game in self._dirs:
            for e in self._playtime(game):
                entries.append(e)
                self._pt_seen[(game, e.get("device_id"))] = _playtime_seen(e)
        return _group_playtime(entries, [])

    def read_play_history(self, since=0.0, skip_device=None):
        """See FolderBackend."""
        return [{"game": game, "device_id": e.get("device_id"), "device": e.get("device", ""), "days": e["days"]}
                for game in list(self._dirs) if game not in self._removed for e in self._playtime(game)
                if e.get("days") and e.get("device_id") != skip_device and e.get("last_played", 0) >= since]

    def write_stats(self, device_id, doc):
        """Writes this PC's playtime into each game's playtime/ folder (only games that changed)."""
        for game, st in (doc.get("games") or {}).items():
            e = _playtime_entry(game, device_id, doc, st)
            if game not in self._dirs or self._pt_seen.get((game, device_id)) == _playtime_seen(e):
                continue
            self._write_json(f"{self._dir(game)}/{PLAYTIME_SUB}/{device_id}.json", e)
            self._pt_seen[(game, device_id)] = _playtime_seen(e)

    # ------------------------------------------------------------- artwork
    def _art(self, name, fname="") -> str:
        return f"{self._dir(name)}/{ART_SUB}" + (f"/{fname}" if fname else "")

    def read_art(self, name):
        return (self._read_json(self._art(name, ART_JSON)) or {}).get("art")

    def write_art(self, name, art):
        self._write_json(self._art(name, ART_JSON), {"name": name, "art": art})

    def art_files(self, name):
        return {p.rsplit("/", 1)[-1] for p, is_dir, *_ in self._children(self._art(name)) if not is_dir} - {ART_JSON}

    def upload_art_file(self, name, fname, src):
        self._put(self._art(name, fname), Path(src).read_bytes())

    def download_art_file(self, name, fname, dest):
        self._download(self._art(name, fname), dest)

    def delete_art_file(self, name, fname):
        self._delete(self._art(name, fname))

    # --------------------------------------- settings kept for every PC, game info
    def read_shared(self) -> dict:
        return self._read_json(f"{CLOUD_ROOT}/{SHARED_JSON}") or {}

    def write_shared(self, doc: dict) -> None:
        self._write_json(f"{CLOUD_ROOT}/{SHARED_JSON}", doc)

    def read_info(self, name):
        return (self._read_json(f"{self._dir(name)}/{INFO_JSON}") or {}).get("info")

    def write_info(self, name, info):
        self._write_json(f"{self._dir(name)}/{INFO_JSON}", {"name": name, "info": info})
