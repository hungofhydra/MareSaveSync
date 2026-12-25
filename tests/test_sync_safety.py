"""Automatic sync must never throw saves away because they're missing or can't be read on one side.

Run with: python -m unittest discover tests
"""
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.core import scan, sync                                                             # noqa: E402
from mss.core.diff import UNREADABLE, auto_direction, baseline, compute_diff, emptied       # noqa: E402
from mss.core.folders import scan_local                                                     # noqa: E402
from mss.storage.folder import FolderBackend                                                # noqa: E402
from mss.ui.play import PlayMixin                                                           # noqa: E402

G = "Game"


class SyncSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch.object(sync, "app_dir", lambda: self.tmp / "data")
        p.start()
        self.addCleanup(p.stop)
        scan._md5_cache.clear()
        (self.tmp / "cloud").mkdir()
        self.main, self.extra = self.tmp / "main", self.tmp / "extra"
        for d in (self.main, self.extra):
            (d / "sub").mkdir(parents=True)
            (d / "a.sav").write_text("a")
            (d / "sub" / "b.sav").write_text("b")
        self.roots = {"": str(self.main), "2": str(self.extra)}
        self.backend = FolderBackend(self.tmp / "cloud")
        self.backend.create_game(G)
        self.base = {}
        self.run_sync("up")

    def cloud(self):
        return self.backend.list_files(G)

    def diff(self):
        return compute_diff(scan_local(self.roots), self.cloud(), [], self.base)

    def run_sync(self, direction):
        backup = sync.execute_plan(sync.make_plan(self.diff(), direction), self.backend, G, self.roots,
                                   log=lambda m: None)
        self.base = baseline(scan_local(self.roots), self.cloud(), [], self.base)
        return backup

    def unreadable(self, name):
        real = scan.md5_file

        def md5(path, *a):
            if Path(path).name == name and self.tmp / "cloud" not in Path(path).parents:
                raise PermissionError(13, "locked", str(path))
            return real(path, *a)
        scan._md5_cache.clear()
        return mock.patch.object(scan, "md5_file", md5)

    # ------------------------------------------------- what still syncs by itself
    def test_ordinary_changes_dont_ask(self):
        self.assertIsNone(auto_direction(self.diff()))
        (self.main / "a.sav").write_text("changed")
        self.assertEqual(auto_direction(self.diff()), "up")
        (self.main / "sub" / "b.sav").unlink()
        self.assertEqual(auto_direction(self.diff()), "up")

    def test_first_sync_doesnt_ask(self):
        self.base = {}
        shutil.rmtree(self.main)
        shutil.rmtree(self.extra)
        self.assertEqual(auto_direction(self.diff()), "down")
        self.run_sync("down")
        self.backend.clear_saves(G)
        self.base = {}
        self.assertEqual(auto_direction(self.diff()), "up")

    # ------------------------------------------------- empty and missing folders
    def test_missing_folder_asks(self):
        shutil.rmtree(self.main)
        self.assertEqual(auto_direction(self.diff()), "ask")
        self.assertEqual({e.path for e in emptied(self.diff(), "up")}, {"a.sav", "sub/b.sav"})

    def test_empty_folder_asks(self):
        shutil.rmtree(self.main)
        self.main.mkdir()
        self.assertEqual(auto_direction(self.diff()), "ask")

    def test_missing_extra_folder_asks(self):
        shutil.rmtree(self.extra)
        (self.main / "a.sav").write_text("changed")
        self.assertEqual(auto_direction(self.diff()), "ask")

    def test_empty_cloud_asks(self):
        self.backend.clear_saves(G)
        self.assertEqual(auto_direction(self.diff()), "ask")

    def test_keeping_the_cloud_restores_the_saves(self):
        shutil.rmtree(self.main)
        self.run_sync("down")
        self.assertEqual((self.main / "a.sav").read_text(), "a")

    # ------------------------------------------------- backups
    def test_cloud_files_are_backed_up_before_deleting(self):
        (self.main / "a.sav").unlink()
        backup = self.run_sync("up")
        self.assertNotIn("a.sav", self.cloud())
        with zipfile.ZipFile(backup) as z:
            self.assertEqual(z.read("a.sav"), b"a")

    def test_cloud_backups_dont_push_out_local_ones(self):
        d = self.tmp / "data" / "backups" / G
        d.mkdir(parents=True)
        (d / "2000-01-01_00-00-00_before-sync-down.zip").touch()
        for i in range(25):
            (d / f"2001-01-01_00-00-{i:02}_cloud-before-sync-up.zip").touch()
        sync.backup_cloud(self.backend, G, ["a.sav"])
        self.assertEqual(len(list(d.glob("*_before-sync-down.zip"))), 1)
        self.assertEqual(len(list(d.glob("*_cloud-before-sync-up.zip"))), 20)

    # ------------------------------------------------- files that can't be read
    def test_locked_file_isnt_deleted(self):
        old = dict(self.base)
        (self.main / "sub" / "b.sav").write_text("changed")
        with self.unreadable("a.sav"):
            self.assertEqual({e.path: e.status for e in self.diff()}["a.sav"], UNREADABLE)
            self.run_sync("up")
        self.assertIn("a.sav", self.cloud())
        self.assertEqual(self.base["a.sav"], old["a.sav"])
        (self.main / "a.sav").write_text("newer")       # readable again: still known to be changed here
        self.assertEqual({e.path: e.changed_side for e in self.diff()}["a.sav"], "local")

    def test_unreadable_subfolder_isnt_deleted(self):
        real = scan.os.scandir

        def scandir(path):
            if Path(path) == self.main / "sub":
                raise PermissionError(13, "denied", str(path))
            return real(path)
        with mock.patch.object(scan.os, "scandir", scandir):
            status = {e.path: e.status for e in self.diff()}
        self.assertEqual(status["sub/b.sav"], UNREADABLE)

    def test_unreadable_save_folder_is_an_error(self):
        with mock.patch.object(scan.os, "scandir", side_effect=PermissionError(13, "denied", str(self.main))):
            with self.assertRaises(PermissionError):
                scan_local(self.roots)

    # ------------------------------------------------- pressing Play
    def play(self, answer):
        """Run the real automatic sync before launching; returns (asked, launched)."""
        case, asked, launched = self, [], []
        gs = {"base": self.base}

        class App(PlayMixin):
            game = None
            mirror_var = SimpleNamespace(get=lambda: True)
            settings = SimpleNamespace(game=lambda g: gs, save=lambda: None)
            log = note = _set_state = _after_sync = _remember_cfg = lambda self, *a, **k: None

            def run_bg(self, label, fn, done=None, failed=None):
                done(fn())

            def _scan(self, g):
                return {}, scan_local(case.roots), case.cloud()

            def _diff(self, g, cfg, local, cloud):
                return compute_diff(local, cloud, [], gs["base"])

            def _state_from(self, diff):
                return ""

            def _roots(self, g, cfg):
                return case.roots

            def _do_sync(self, g, roots, plan):
                sync.execute_plan(plan, case.backend, g, roots, log=lambda m: None)

            def show_window(self):
                pass

            def ask_conflict(self, g, diff, moment):
                asked.append(moment)
                return answer
        App().auto_sync(G, "before", launched.append)
        self.base = gs["base"]
        return bool(asked), launched

    def test_play_with_a_missing_folder_keeps_the_cloud_saves(self):
        shutil.rmtree(self.main)
        self.assertEqual(self.play("cancel"), (True, [False]))
        self.assertEqual(len(self.cloud()), 4)
        self.assertEqual(self.play("down"), (True, [True]))
        self.assertEqual((self.main / "a.sav").read_text(), "a")

    def test_fresh_saves_after_playing_without_syncing_ask(self):
        shutil.rmtree(self.main)
        self.assertEqual(self.play("skip"), (True, [True]))
        self.main.mkdir()
        (self.main / "a.sav").write_text("new game")
        self.assertEqual(auto_direction(self.diff()), "ask")


if __name__ == "__main__":
    unittest.main()
