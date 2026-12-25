"""Transferring several files at the same time, and remembering file hashes between runs.

Run with: python -m unittest discover tests
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.core import scan, sync                                         # noqa: E402
from mss.core.diff import compute_diff                                  # noqa: E402
from mss.core.scan import FileInfo                                      # noqa: E402
from mss.storage import DriveBackend, Locked                            # noqa: E402

try:
    import httplib2
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
except ImportError:
    build = None

G = "Game"


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch.object(sync, "app_dir", lambda: self.tmp / "data")
        p.start()
        self.addCleanup(p.stop)


class Cloud:
    """Storage in memory that takes several files at once and notes what happens."""

    workers = 4
    concurrent = frozenset({"upload", "download", "read_bytes"})

    def __init__(self, files=(), fail=None):
        self.files, self.fail = dict(files), fail
        self.lock = threading.RLock()
        self.guard, self.now, self.most, self.events = threading.Lock(), 0, 0, []

    def _transfer(self, what, rel):
        with self.guard:
            self.now += 1
            self.most = max(self.most, self.now)
        time.sleep(0.03)
        with self.guard:
            self.now -= 1
            self.events.append((what, rel))
        if rel == self.fail:
            raise ConnectionError(rel)

    def upload(self, game, rel, src, mtime):
        self._transfer("up", rel)
        self.files[rel] = Path(src).read_bytes()

    def download(self, game, rel, dest):
        self._transfer("down", rel)
        Path(dest).write_bytes(self.files[rel])

    def read_bytes(self, game, rel):
        self._transfer("read", rel)
        return self.files[rel]

    def delete(self, game, rel):
        self.events.append(("delete", rel))
        del self.files[rel]

    def list(self):
        return {r: FileInfo(r, len(b), f"md5 {b!r}", 1000.0) for r, b in self.files.items()}


class Parallel(TempCase):
    def run_plan(self, cloud, direction, local=None):
        root = self.tmp / "saves"
        root.mkdir(exist_ok=True)
        for rel, data in (local or {}).items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        plan = sync.make_plan(compute_diff(scan.scan_folder(root), cloud.list(), [], {}), direction)
        self.logged = []
        sync.execute_plan(plan, Locked(cloud), G, {"": str(root)}, log=self.logged.append)
        return root

    def test_upload(self):
        cloud = Cloud({"old.sav": b"old"})
        local = {f"d{i % 3}/{i}.sav": b"%d" % i for i in range(12)}
        self.run_plan(cloud, "up", local)
        self.assertEqual(cloud.files, local)
        self.assertEqual(cloud.most, 4)
        self.assertEqual([e[0] for e in cloud.events], ["read"] + ["up"] * 12 + ["delete"])
        self.assertEqual([m.split("]")[0] for m in self.logged if m.startswith("[")],
                         [f"[{i}/13" for i in range(1, 14)])

    def test_download(self):
        files = {f"a/b{i % 3}/{i}.sav": b"%d" % i for i in range(12)}
        cloud = Cloud(files)
        root = self.run_plan(cloud, "down")
        self.assertEqual({r: (root / r).read_bytes() for r in files}, files)
        self.assertEqual({(root / r).stat().st_mtime for r in files}, {1000.0})
        self.assertEqual(cloud.most, 4)

    def test_failed_upload_deletes_nothing(self):
        cloud = Cloud({"old.sav": b"old"}, fail="00.sav")
        with self.assertRaises(ConnectionError):
            self.run_plan(cloud, "up", {f"{i:02}.sav": b"x" for i in range(40)})
        self.assertIn("old.sav", cloud.files)
        self.assertLess(len([e for e in cloud.events if e[0] == "up"]), 12)    # the rest wasn't started
        self.assertEqual(cloud.now, 0)                                          # and nothing is still going

    def test_failed_download_deletes_nothing(self):
        cloud = Cloud({"00.sav": b"x", "01.sav": b"x"}, fail="00.sav")
        with self.assertRaises(ConnectionError):
            self.run_plan(cloud, "down", {"mine.sav": b"mine"})
        self.assertTrue((self.tmp / "saves" / "mine.sav").is_file())

    def test_failed_backup_changes_nothing(self):
        cloud = Cloud({"a.sav": b"1", "b.sav": b"2"}, fail="b.sav")
        with self.assertRaises(ConnectionError):
            self.run_plan(cloud, "up", {"a.sav": b"new", "b.sav": b"new"})
        self.assertEqual(cloud.files, {"a.sav": b"1", "b.sav": b"2"})

    def test_backup_has_every_file(self):
        files = {f"{i}.sav": b"%d" % i for i in range(20)}
        with zipfile.ZipFile(sync.backup_cloud(Cloud(files), G, list(files))) as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, files)

    @unittest.skipUnless(os.name == "nt", "names differing in case are different files here")
    def test_names_differing_in_case_take_turns(self):
        cloud = Cloud({"A.sav": b"1", "a.sav": b"2"})
        self.run_plan(cloud, "down")
        self.assertEqual(cloud.most, 1)

    def test_one_at_a_time_for_other_storage(self):
        cloud = Cloud()
        cloud.workers = 1
        self.run_plan(cloud, "up", {f"{i}.sav": b"x" for i in range(5)})
        self.assertEqual(cloud.most, 1)

    def test_other_calls_still_wait_for_each_other(self):
        locked, order = Locked(SimpleNamespace(slow=lambda: (order.append(1), time.sleep(0.1), order.append(2)),
                                               quick=lambda: order.append(3))), []
        t = threading.Thread(target=locked.slow)
        t.start()
        time.sleep(0.03)
        locked.quick()
        t.join()
        self.assertEqual(order, [1, 2, 3])


@unittest.skipUnless(build, "Google libraries missing")
class Drive(TempCase):
    """DriveBackend's transfers against a pretend Google Drive."""

    def setUp(self):
        super().setUp()
        from google.oauth2.credentials import Credentials
        test, self.busy, self.requests, self.answers = self, set(), [], []
        self.content = b"hello"

        class Http:
            """One connection: complains if two threads use it at once."""
            def request(self, uri, method="GET", body=None, headers=None, **k):
                assert id(self) not in test.busy, "connection shared between threads"
                test.busy.add(id(self))
                time.sleep(0.01)
                test.busy.discard(id(self))
                test.requests.append((method, id(self)))
                if test.answers:
                    status, content = test.answers.pop(0)
                    return httplib2.Response({"status": status}), content
                if "alt=media" in uri:
                    if not test.content:
                        return httplib2.Response({"status": 416, "content-range": "bytes */0"}), b""
                    a, b = map(int, headers["range"][6:].split("-"))
                    part = test.content[a:b + 1]
                    return httplib2.Response({"status": 206, "content-range":
                                              f"bytes {a}-{a + len(part) - 1}/{len(test.content)}"}), part
                return httplib2.Response({"status": 200}), json.dumps({"id": f"id{len(test.requests)}"}).encode()

            def close(self):
                pass

        for p in (mock.patch("googleapiclient.http.build_http", Http),
                  mock.patch("mss.storage.gdrive.time.sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)
        b = self.b = DriveBackend.__new__(DriveBackend)
        b.creds = Credentials("token")
        b.svc = build("drive", "v3", credentials=b.creds, cache_discovery=False)
        b.lock, b._auth_lock, b._idle = threading.RLock(), threading.Lock(), []
        b._games, b._files = {G: "gid"}, {G: {f"{i}.sav": f"f{i}" for i in range(20)}}
        self.src = self.tmp / "src"
        self.src.write_bytes(b"x")

    def test_transfers_dont_share_connections(self):
        sync._each(lambda i: self.b.download(G, f"{i}.sav", self.tmp / f"{i}"), range(20), 6)
        sync._each(lambda i: self.b.upload(G, f"new{i}.sav", self.src, 1), range(20), 6)
        self.assertEqual({(self.tmp / f"{i}").read_bytes() for i in range(20)}, {b"hello"})
        self.assertEqual(len(self.b._files[G]), 40)
        self.assertLessEqual(len({c for _, c in self.requests}), 6)      # and they're used again

    def test_big_and_empty_files(self):
        self.content = bytes(range(256)) * 10
        with mock.patch("mss.storage.gdrive.CHUNK", 1000):
            self.b.download(G, "1.sav", self.tmp / "big")
        self.assertEqual((self.tmp / "big").read_bytes(), self.content)
        self.content = b""
        self.assertEqual(self.b.read_bytes(G, "1.sav"), b"")

    def test_waits_when_there_are_too_many_requests(self):
        self.answers = [(403, b'{"error": {"errors": [{"reason": "userRateLimitExceeded"}]}}'), (429, b"")]
        self.b.upload(G, "new.sav", self.src, 1)
        self.assertEqual(len(self.requests), 3)
        self.answers = [(429, b"")]
        self.b.download(G, "1.sav", self.tmp / "d")
        self.assertEqual((self.tmp / "d").read_bytes(), b"hello")

    def test_upload_isnt_repeated_after_other_errors(self):
        self.answers = [(500, b"")]             # it may have been created: again could make a duplicate
        with self.assertRaises(HttpError):
            self.b.upload(G, "new.sav", self.src, 1)
        self.assertEqual(len(self.requests), 1)

    def test_snapshots(self):
        self.b._subs = {(G, "history"): "hid"}
        with mock.patch.object(self.b, "_list", return_value=[{"id": "z1", "name": "a.zip", "size": "5"}]):
            self.assertEqual(self.b.history_files(G), {"a.zip": 5})
            self.b.download_history(G, "a.zip", self.tmp / "z")
            self.assertEqual((self.tmp / "z").read_bytes(), b"hello")
            self.requests.clear()
            self.b.upload_history(G, "a.zip", self.src)             # replaced, not made twice
            self.b.upload_history(G, "b.zip", self.src)
        self.assertEqual([m for m, _ in self.requests], ["PATCH", "POST"])

    def test_failed_download_keeps_the_save(self):
        (self.tmp / "d").write_bytes(b"mine")
        self.answers = [(404, b"")]
        with self.assertRaises(HttpError):
            self.b.download(G, "1.sav", self.tmp / "d")
        self.assertEqual((self.tmp / "d").read_bytes(), b"mine")
        self.assertEqual([p.name for p in self.tmp.glob("*.sstmp")], [])


class HashCache(TempCase):
    def setUp(self):
        super().setUp()
        self.file, self.save = self.tmp / "hashes.json", self.tmp / "saves" / "a.sav"
        self.save.parent.mkdir()
        self.write("one", age=60)
        for name, value in (("_md5_cache", {}), ("_cache_file", None), ("_cache_changed", False)):
            p = mock.patch.object(scan, name, value)
            p.start()
            self.addCleanup(p.stop)

    def write(self, text, age):
        self.save.write_text(text)
        t = time.time() - age
        os.utime(self.save, (t, t))

    def restart(self):
        scan._md5_cache.clear()
        scan.load_cache(self.file)

    def reads(self):
        """(md5, how many files were read for it)"""
        with mock.patch.object(scan, "md5_file", side_effect=scan.md5_file) as md5:
            return scan.scan_folder(self.save.parent)["a.sav"].md5, md5.call_count

    def test_remembered_after_a_restart(self):
        self.restart()
        md5, n = self.reads()
        self.assertEqual(n, 1)
        scan.save_cache()
        self.restart()
        self.assertEqual(self.reads(), (md5, 0))

    def test_changed_file_is_read_again(self):
        self.restart()
        md5, _ = self.reads()
        scan.save_cache()
        self.write("two", age=30)               # same size
        self.restart()
        self.assertNotEqual(self.reads(), (md5, 0))

    def test_file_written_just_now_isnt_remembered(self):
        self.write("now", age=0)
        self.restart()
        self.reads()
        self.assertEqual(self.reads()[1], 1)

    def test_damaged_file_is_ignored(self):
        for bad in ("", "[]", "{", '{"version": 1, "files": []}', '{"version": 1, "files": {"x": 3}}'):
            self.file.write_text(bad)
            self.restart()
            self.assertEqual(self.reads()[1], 1)

    def test_long_unseen_files_are_forgotten(self):
        self.file.write_text(json.dumps({"version": 1, "files": {"gone": [1, 1, "0" * 32, time.time() - 1e8]}}))
        self.restart()
        self.assertEqual(scan._md5_cache, {})

    def test_nothing_is_written_unless_asked(self):
        self.reads()
        scan.save_cache()
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
