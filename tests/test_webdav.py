"""WebDAV storage against a small WebDAV server on this PC.

Run with: python -m unittest discover tests
"""
import base64
import hashlib
import shutil
import sys
import tempfile
import threading
import unittest
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.storage import DavBackend, Locked, is_offline_error            # noqa: E402
from mss.storage.folder import FolderBackend                            # noqa: E402

G = "Gáme & 100% #1?"
USER, PASSWORD = "mé", "pässword"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def answer(self, status, body=b"", **headers):
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_any(self):
        s = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        s.seen.append((self.command, unquote(self.path)))
        if s.redirect:
            return self.answer(301, Location=s.redirect)
        want = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
        if self.headers.get("Authorization") != want:
            return self.answer(401)
        p = self.local(self.path)
        getattr(self, "on_" + self.command.lower())(p, body)

    do_GET = do_PUT = do_DELETE = do_MKCOL = do_MOVE = do_PROPFIND = handle_any

    def local(self, url):
        path = unquote(urlsplit(url).path)
        assert path.startswith("/dav/me"), path
        return self.server.root / path[len("/dav/me"):].strip("/")

    def on_get(self, p, body):
        self.answer(200, p.read_bytes()) if p.is_file() else self.answer(404)

    def on_put(self, p, body):
        if not p.parent.is_dir():
            return self.answer(409)
        p.write_bytes(body)
        self.answer(201)

    def on_mkcol(self, p, body):
        if p.exists():
            return self.answer(405)
        if not p.parent.is_dir():
            return self.answer(409)
        p.mkdir()
        self.answer(201)

    def on_delete(self, p, body):
        if not p.exists():
            return self.answer(404)
        shutil.rmtree(p) if p.is_dir() else p.unlink()
        self.answer(204)

    def on_move(self, p, body):
        if self.server.fail_move:
            return self.answer(507)
        p.replace(self.local(self.headers["Destination"]))
        self.answer(201)

    def on_propfind(self, p, body):
        if self.headers["Depth"] == "infinity":
            return self.answer(403)
        if not p.exists():
            return self.answer(404)
        out = []
        for f in [p] + (sorted(p.iterdir()) if p.is_dir() and self.headers["Depth"] == "1" else []):
            href = "/dav/me/" + quote(f.relative_to(self.server.root).as_posix().strip(".") if f == self.server.root
                                      else f.relative_to(self.server.root).as_posix()) + ("/" if f.is_dir() else "")
            props = "<d:resourcetype><d:collection/></d:resourcetype>" if f.is_dir() else (
                f"<d:resourcetype/><d:getcontentlength>{f.stat().st_size}</d:getcontentlength>"
                f"<d:getetag>\"{hashlib.sha1(f.read_bytes()).hexdigest()}\"</d:getetag>")
            out.append(f"<d:response><d:href>{escape(href)}</d:href><d:propstat><d:prop>{props}<d:getlastmodified>"
                       f"{formatdate(f.stat().st_mtime, usegmt=True)}</d:getlastmodified></d:prop>"
                       "<d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>")
        xml = '<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">' + "".join(out) + "</d:multistatus>"
        self.answer(207, xml.encode("utf-8"))


class WebDav(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.root, self.server.seen = self.tmp / "server", []
        self.server.redirect, self.server.fail_move = None, False
        self.server.root.mkdir()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}/dav/me/"
        self.b = self.connect()
        self.b.create_game(G)
        self.src = self.tmp / "src"

    def connect(self, password=PASSWORD):
        return Locked(DavBackend(self.url, USER, password))

    def up(self, rel, data, b=None):
        self.src.write_bytes(data)
        (b or self.b).upload(G, rel, self.src, 1234.5)

    def gets(self):
        n = [p for m, p in self.server.seen if m == "GET" and "/files/" in p]
        self.server.seen.clear()
        return len(n)

    def test_files(self):
        files = {"a.sav": b"hello", "sub dir/é #%&+.sav": bytes(range(256)), "empty": b""}
        for rel, data in files.items():
            self.up(rel, data)
        for b in (self.b, self.connect()):
            got = b.list_files(G)
            self.assertEqual({r: (f.md5, f.size, f.mtime) for r, f in got.items()},
                             {r: (hashlib.md5(d).hexdigest(), len(d), 1234.5) for r, d in files.items()})
        self.assertEqual({r: self.b.read_bytes(G, r) for r in files}, files)
        self.b.download(G, "sub dir/é #%&+.sav", self.tmp / "d")
        self.assertEqual((self.tmp / "d").read_bytes(), bytes(range(256)))
        self.b.delete(G, "sub dir/é #%&+.sav")
        self.assertEqual(set(self.b.list_files(G)), {"a.sav", "empty"})
        self.assertEqual([p.name for p in (self.server.root / "MareSaveSync").rglob("*") if p.is_dir()][1:], ["files"])
        self.b.clear_saves(G)
        self.assertEqual(self.b.list_files(G), {})
        self.up("a.sav", b"again")
        self.assertEqual(set(self.connect().list_files(G)), {"a.sav"})

    def test_only_changed_files_are_downloaded_to_compare(self):
        self.up("a.sav", b"1")
        self.up("b.sav", b"2")
        self.b.list_files(G)
        other = self.connect()
        self.gets()
        other.list_files(G)
        self.assertEqual(self.gets(), 0)                    # another PC takes the hashes from the server
        [f] = (self.server.root / "MareSaveSync").rglob("a.sav")
        f.write_bytes(b"changed by something else")
        self.assertEqual(other.list_files(G)["a.sav"].md5, hashlib.md5(b"changed by something else").hexdigest())
        self.assertEqual(self.gets(), 1)
        [h] = (self.server.root / "MareSaveSync").rglob("hashes.json")
        for bad in ("", "[]", '{"files": 3}', '{"files": {"a.sav": "x"}}'):
            h.write_text(bad)
            self.assertEqual(set(self.connect().list_files(G)), {"a.sav", "b.sav"})

    def test_failed_upload_keeps_the_save(self):
        self.up("a.sav", b"good")
        self.server.fail_move = True
        with self.assertRaises(OSError) as r:
            self.up("a.sav", b"new")
        self.assertIn("full", str(r.exception))
        self.assertFalse(is_offline_error(r.exception))
        self.assertEqual(self.b.read_bytes(G, "a.sav"), b"good")
        self.assertEqual(list(self.server.root.rglob("*.sstmp")), [])

    def test_folder_deleted_by_someone_else(self):
        self.up("sub/a.sav", b"1")
        [d] = self.server.root.rglob("sub")
        shutil.rmtree(d)
        self.up("sub/a.sav", b"2")
        self.assertEqual(self.b.read_bytes(G, "sub/a.sav"), b"2")

    def test_games_and_everything_else(self):
        b = self.b
        with self.assertRaises(ValueError):
            b.create_game(G)
        b.set_game_config(G, {"excludes": ["*.log"]})
        self.assertEqual(b.get_game_config(G)["excludes"], ["*.log"])
        b.write_art(G, {"grid": "x"})
        self.src.write_bytes(b"img")
        b.upload_art_file(G, "grid.png", self.src)
        self.assertEqual((b.read_art(G), b.art_files(G)), ({"grid": "x"}, {"grid.png"}))
        b.write_info(G, {"name": "n"})
        b.write_shared({"k": 1})
        b.upload_history(G, "x - é.zip", self.src)
        b.write_stats("pc", {"device": "PC", "games": {G: {"seconds": 60, "last_played": 5, "days": {"2026-01-01": 60}}}})
        c = self.connect()
        self.assertEqual(c.list_games(), [G])
        self.assertEqual((c.read_info(G), c.read_shared()), ({"name": "n"}, {"k": 1}))
        self.assertEqual(c.history_files(G), {"x - é.zip": 3})
        c.download_history(G, "x - é.zip", self.tmp / "z")
        self.assertEqual((self.tmp / "z").read_bytes(), b"img")
        c.delete_history(G, "x - é.zip")
        self.assertEqual(c.history_files(G), {})
        self.assertEqual(c.read_all_stats()[0]["games"][G]["seconds"], 60)
        self.assertEqual(c.read_play_history()[0]["days"], {"2026-01-01": 60})
        c.delete_game(G)
        self.assertEqual(self.connect().list_games(), [])
        c.create_game(G)                                    # comes back as it was
        self.assertEqual(c.get_game_config(G)["excludes"], ["*.log"])
        c.delete_game(G, purge=True)
        self.assertEqual(list((self.server.root / "MareSaveSync").glob("*/")), [])

    def test_same_layout_as_a_synced_folder(self):
        self.up("sub/a.sav", b"1")
        f = FolderBackend(self.server.root)
        self.assertEqual(f.list_games(), [G])
        self.assertEqual(f.list_files(G)["sub/a.sav"].md5, self.b.list_files(G)["sub/a.sav"].md5)

    def test_problems_are_explained(self):
        with self.assertRaisesRegex(PermissionError, "password"):
            self.connect("wrong")
        with self.assertRaisesRegex(ValueError, "https"):
            DavBackend("example.com")
        self.server.redirect = "https://elsewhere/"
        with self.assertRaisesRegex(OSError, "https://elsewhere/"):
            self.connect()
        with self.assertRaises(Exception) as r:
            DavBackend("http://127.0.0.1:1/", USER, PASSWORD)
        self.assertTrue(is_offline_error(r.exception))


if __name__ == "__main__":
    unittest.main()
