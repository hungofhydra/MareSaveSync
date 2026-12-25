"""Save history: snapshots, restoring, and what a sync does with restored saves.

Run with: python -m unittest discover tests
"""
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.core import history, scan, sync                                # noqa: E402
from mss.core.diff import auto_direction, baseline, compute_diff        # noqa: E402
from mss.core.folders import FileRoot, scan_local                       # noqa: E402
from mss.storage.folder import FolderBackend                            # noqa: E402

G = "Game"
quiet = lambda m: None                                                  # noqa: E731


class HistoryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        p = mock.patch.object(sync, "app_dir", lambda: self.tmp / "data")
        p.start()
        self.addCleanup(p.stop)
        scan._md5_cache.clear()
        self.main, self.extra = self.tmp / "main", self.tmp / "extra"
        self.roots = {"": str(self.main), "2": str(self.extra)}
        self.put({"a.sav": "a1", "sub/b.sav": "b1", "@2/c.sav": "c1"})

    def path(self, rel):
        return self.extra / rel[3:] if rel.startswith("@2/") else self.main / rel

    def put(self, files):
        for rel, text in files.items():
            self.path(rel).parent.mkdir(parents=True, exist_ok=True)
            self.path(rel).write_text(text)

    def saves(self):
        return {r: self.path(r).read_text() for r in scan_local(self.roots)}

    def snap(self, excludes=(), **kw):
        return history.snapshot(G, self.roots, list(excludes), log=quiet, **kw)

    def restore(self, path, excludes=(), roots=None):
        plan = history.plan_restore(path, roots or self.roots, list(excludes))
        return plan, history.restore(plan, G, roots or self.roots, log=quiet)


class Snapshots(HistoryCase):
    def test_restores_exactly(self):
        before = self.saves()
        z = self.snap()
        self.put({"a.sav": "bad", "new.sav": "new"})
        self.path("sub/b.sav").unlink()
        now = self.saves()
        plan, backup = self.restore(z)
        self.assertEqual(self.saves(), before)
        self.assertEqual((plan.write, plan.delete, plan.same), (["a.sav", "sub/b.sav"], ["new.sav"], ["@2/c.sav"]))
        self.restore(backup)                                # and what it replaced can be put back
        self.assertEqual({r: t for r, t in self.saves().items() if r != "sub/b.sav"}, now)

    def test_unchanged_save_isnt_kept_twice(self):
        self.assertTrue(self.snap())
        self.assertIsNone(self.snap())
        self.assertTrue(self.snap(label="named"))           # asked for by hand
        self.put({"a.sav": "a2"})
        self.assertTrue(self.snap())
        self.assertEqual(len(history.entries(G)), 3)        # made within the same second

    def test_kept_ones_arent_cleaned_up(self):
        first = self.snap(label="before the boss", keep=True)
        for i in range(history.KEEP + 3):
            self.put({"a.sav": f"v{i}"})
            self.snap()
        es = history.entries(G)
        self.assertEqual(len(es), history.KEEP + 1)
        self.assertEqual((es[-1].path, es[-1].label, es[-1].keep), (first, "before the boss", True))
        history.set_note(first, keep=False)
        self.assertEqual([history.sync.read_note(first).get(k) for k in ("keep", "label")], [None, "before the boss"])
        self.restore(first)
        self.assertEqual(self.saves()["a.sav"], "a1")

    def test_too_big_or_unreadable(self):
        with self.assertRaises(history.TooBig):
            self.snap(max_size=3)
        with mock.patch.object(scan, "md5_file", side_effect=PermissionError(13, "locked")):
            with self.assertRaises(OSError):
                self.snap()
        self.assertEqual(history.entries(G), [])

    def test_nothing_to_save(self):
        self.assertIsNone(history.snapshot(G, {"": str(self.tmp / "none")}, [], log=quiet))

    def test_failed_zip_leaves_nothing(self):
        with mock.patch.object(zipfile.ZipFile, "write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.snap()
        self.assertEqual(list(sync.backup_dir(G).iterdir()), [])

    def test_very_old_file_times(self):
        os.utime(self.main / "a.sav", (0, 0))               # before 1980, which zips can't hold
        self.assertTrue(self.snap())


class Restoring(HistoryCase):
    def test_excluded_files_are_left_alone(self):
        self.put({"then.log": "x", "now.txt": "x"})
        z = self.snap(["*.log"])
        self.put({"then.log": "y", "now.txt": "y"})
        plan, _ = self.restore(z, ["*.txt"])
        self.assertTrue(plan.empty)
        self.assertEqual(plan.skipped, ["now.txt"])

    def test_a_folder_added_since_is_left_alone(self):
        z = history.snapshot(G, {"": str(self.main)}, [], log=quiet)
        self.put({"@2/new.sav": "x"})
        self.assertTrue(self.restore(z)[0].empty)

    def test_a_folder_not_set_here_is_skipped(self):
        z = self.snap()
        shutil.rmtree(self.main)
        for roots in ({"": str(self.main), "2": None}, {"": str(self.main)}):
            self.assertEqual(history.plan_restore(z, roots, []).skipped, ["@2/c.sav"])

    def test_folder_that_became_a_file(self):
        z = self.snap()
        root = FileRoot(str(self.main / "a.sav"), "a.sav")
        self.put({"a.sav": "a2"})
        plan, _ = self.restore(z, roots={"": root})
        self.assertEqual((plan.write, plan.delete), (["a.sav"], []))
        self.assertEqual((self.main / "a.sav").read_text(), "a1")

    def test_partial_backup_removes_nothing(self):
        z = sync.backup_files({"a.sav": self.main / "a.sav"}, G)
        self.put({"a.sav": "a2", "new.sav": "n"})
        plan, _ = self.restore(z)
        self.assertEqual((plan.write, plan.delete), (["a.sav"], []))
        self.assertFalse(history.entries(G)[-1].complete)

    def test_never_outside_the_save_folder(self):
        z = sync.backup_dir(G) / "2020-01-01_00-00-00_session.zip"
        z.parent.mkdir(parents=True)
        bad = ["../out.sav", "sub/../../out.sav", "C:/out.sav", "/out.sav", "@2/../out.sav"]
        with zipfile.ZipFile(z, "w") as f:
            for n in bad:
                f.writestr(n, "x")
        plan = history.plan_restore(z, self.roots, [])
        self.assertEqual((plan.write, len(plan.skipped)), ([], len(bad)))

    def test_damaged_backup_changes_nothing(self):
        z = self.snap()
        data = bytearray(z.read_bytes())
        data[40] ^= 0xFF
        z.write_bytes(data)
        self.put({"a.sav": "a2", "sub/b.sav": "b2", "@2/c.sav": "c2"})
        now = self.saves()
        with self.assertRaises(Exception):
            self.restore(z)
        self.assertEqual(self.saves(), now)
        (z.parent / "2020-01-01_00-00-00_session.zip").write_bytes(b"half a zip")
        history.entries(G)                                  # doesn't stop the list

    def test_failed_backup_changes_nothing(self):
        z = self.snap()
        self.put({"a.sav": "a2"})
        now = self.saves()
        with mock.patch.object(sync, "backup_files", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.restore(z)
        self.assertEqual(self.saves(), now)

    def test_read_only_file(self):
        z = self.snap()
        self.put({"a.sav": "a2"})
        os.chmod(self.main / "a.sav", 0o444)
        self.restore(z)
        self.assertEqual(self.saves()["a.sav"], "a1")

    def test_keeps_the_order_of_file_times(self):
        for i, n in enumerate(("sub/b.sav", "@2/c.sav", "a.sav")):
            os.utime(self.path(n), (1.6e9 + i * 100,) * 2)
        z = self.snap()
        self.put({"a.sav": "x", "sub/b.sav": "x", "@2/c.sav": "x"})
        self.restore(z)
        t = [self.path(n).stat().st_mtime_ns for n in ("sub/b.sav", "@2/c.sav", "a.sav")]
        self.assertEqual(t, sorted(t))


class RestoreAndSync(HistoryCase):
    def setUp(self):
        super().setUp()
        (self.tmp / "cloud").mkdir()
        self.backend = FolderBackend(self.tmp / "cloud")
        self.backend.create_game(G)
        self.base = {}
        self.sync("up")

    def look(self):
        return scan_local(self.roots), self.backend.list_files(G)

    def way(self):
        return auto_direction(compute_diff(*self.look(), [], self.base))

    def sync(self, way):
        sync.execute_plan(sync.make_plan(compute_diff(*self.look(), [], self.base), way), self.backend, G, self.roots,
                          log=quiet)
        self.base = baseline(*self.look(), [], self.base)

    def test_restored_save_is_uploaded(self):
        good = self.saves()
        z = self.snap()
        self.put({"a.sav": "corrupt", "junk.sav": "x"})
        self.sync("up")
        plan, _ = self.restore(z)
        self.base = history.fix_base(self.base, plan, *self.look())
        self.assertEqual(self.way(), "up")
        self.sync("up")
        self.assertEqual({r: self.backend.read_bytes(G, r).decode() for r in self.look()[1]}, good)

    def test_newer_cloud_saves_dont_silently_replace_it(self):
        z = self.snap()
        self.put({"a.sav": "here"})
        (self.tmp / "other").write_text("other pc")
        self.backend.upload(G, "a.sav", self.tmp / "other", 1)
        plan, _ = self.restore(z)                           # now as at the last sync: looks unchanged
        self.assertEqual(self.way(), "down")
        self.base = history.fix_base(self.base, plan, *self.look())
        self.assertEqual(self.way(), "ask")

    def test_undo_back_to_the_cloud_is_in_sync(self):
        z = self.snap()
        self.put({"a.sav": "here"})
        plan, _ = self.restore(z)
        base = history.fix_base(self.base, plan, *self.look())
        self.assertEqual((base, self.way()), (self.base, None))

    def test_snapshot_from_another_pc(self):
        z = self.snap(label="boss: 1/2", keep=True)
        e = history.entries(G)[0]
        self.backend.upload_history(G, history.cloud_file_name(e), z)
        z.unlink()                                          # the other PC doesn't have it
        self.assertNotIn("history", " ".join(self.backend.list_files(G)))
        [e] = history.entries(G, self.backend.history_files(G))
        self.assertEqual((e.path, e.label, e.kind, e.complete), (None, "boss_ 1_2", "session", True))
        dest = z.parent / f"{e.key}.zip"
        self.backend.download_history(G, e.cloud_name, dest)
        [e] = history.entries(G, self.backend.history_files(G))
        self.assertEqual((e.path, e.label, bool(e.cloud_name)), (dest, "boss: 1/2", True))
        self.put({"a.sav": "x"})
        self.restore(dest)
        self.assertEqual(self.saves()["a.sav"], "a1")
        self.backend.delete_history(G, e.cloud_name)
        self.assertEqual(self.backend.history_files(G), {})


if __name__ == "__main__":
    unittest.main()
