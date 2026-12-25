"""Saves in the Windows registry. Uses a key of its own, which is deleted afterwards.

Run with: python -m unittest discover tests
"""
import json
import shutil
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.core import folders, history, registry, scan, sync             # noqa: E402
from mss.core.diff import auto_direction, baseline, compute_diff        # noqa: E402
from mss.storage.folder import FolderBackend                            # noqa: E402
from mss.ui.app import App                                              # noqa: E402

G = "Game"
quiet = lambda m: None                                                  # noqa: E731


class Allowed(unittest.TestCase):
    def test_only_a_games_own_keys(self):
        for k in ("HKEY_CURRENT_USER/Software/Team Cherry/Hollow Knight", "HKEY_CURRENT_USER/Software/Game",
                  "HKEY_CURRENT_USER/SOFTWARE/Wow6432Node/Studio",
                  "HKEY_CURRENT_USER/Software/Microsoft/Microsoft Games/Age of Empires"):
            self.assertTrue(registry.allowed(k), k)
        for k in ("HKEY_CURRENT_USER/Software", "HKEY_CURRENT_USER/Software/", "HKEY_CURRENT_USER/Environment/x",
                  "HKEY_LOCAL_MACHINE/Software/Studio/Game", "HKEY_CURRENT_USER/Software/Classes/x",
                  "HKEY_CURRENT_USER/Software/Microsoft/Windows/CurrentVersion/Run",
                  "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows", "HKEY_CURRENT_USER/Software//x",
                  "HKEY_CURRENT_USER/Software/Microsoft/Microsoft Games",
                  "HKEY_CURRENT_USER/Software/Wow6432Node/Microsoft/Windows", "HKEY_CURRENT_USER/Software/<x>"):
            self.assertFalse(registry.allowed(k), k)


@unittest.skipUnless(registry.WIN, "Windows only")
class Registry(unittest.TestCase):
    def setUp(self):
        import winreg
        self.reg = winreg
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        for m in (sync, registry):
            p = mock.patch.object(m, "app_dir", lambda: self.tmp / "data")
            p.start()
            self.addCleanup(p.stop)
        scan._md5_cache.clear()
        self.name = f"MareSaveSync-test-{uuid.uuid4().hex}"
        self.key = f"{registry.HIVE}/Software/{self.name}"
        self.addCleanup(self.wipe)
        self.root = registry.RegRoot(G, "", [self.key])
        self.set("slot", winreg.REG_DWORD, 1)

    def wipe(self):
        try:
            with self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, "Software", 0, self.reg.KEY_ALL_ACCESS) as h:
                registry._delete_tree(h, self.name)
        except FileNotFoundError:
            pass

    def set(self, name, kind, data, sub=""):
        with self.reg.CreateKey(self.reg.HKEY_CURRENT_USER, f"Software\\{self.name}{sub}") as h:
            self.reg.SetValueEx(h, name, 0, kind, data)

    def tree(self):
        return registry.read([self.key])[0].get(self.key)

    def test_every_kind_of_value_comes_back(self):
        r = self.reg
        for name, kind, data in (("text é", r.REG_SZ, "héllo"), ("", r.REG_SZ, "default"), ("bin", r.REG_BINARY, bytes(range(256))),
                                 ("empty", r.REG_BINARY, b""), ("big", r.REG_QWORD, 2 ** 63), ("list", r.REG_MULTI_SZ, ["a", "b"]),
                                 ("path", r.REG_EXPAND_SZ, "%TEMP%"), ("max", r.REG_DWORD, 2 ** 32 - 1)):
            self.set(name, kind, data)
        self.set("deep", r.REG_SZ, "x", "\\a\\b")
        before = self.tree()
        self.root.refresh()
        saved = Path(self.root).read_bytes()
        self.set("slot", r.REG_DWORD, 2)
        self.set("extra", r.REG_SZ, "x")
        self.set("deep2", r.REG_SZ, "x", "\\c\\d")
        self.root.apply()
        self.assertEqual(self.tree(), before)
        self.wipe()                                         # and on a PC where the game never ran
        self.root.apply()
        self.assertEqual(self.tree(), before)
        self.root.refresh()
        self.assertEqual(Path(self.root).read_bytes(), saved)

    def test_only_its_own_keys_are_written(self):
        self.root.refresh()
        doc = json.loads(Path(self.root).read_text())
        doc["registry"][self.key + "-other"] = doc["registry"][self.key]
        Path(self.root).write_text(json.dumps(doc))
        self.root.apply()
        self.assertEqual(registry.read([self.key + "-other"])[0], {})

    def test_sync_and_restore(self):
        roots, base = {"": self.root}, {}
        (self.tmp / "cloud").mkdir()
        backend = FolderBackend(self.tmp / "cloud")
        backend.create_game(G)
        look = lambda: (folders.scan_local(roots), backend.list_files(G))  # noqa: E731
        diff = lambda: compute_diff(*look(), [], base)  # noqa: E731
        run = lambda way: sync.execute_plan(sync.make_plan(diff(), way), backend, G, roots, log=quiet)  # noqa: E731
        run("up")
        base = baseline(*look(), [])
        self.assertIsNone(auto_direction(diff()))
        good = history.snapshot(G, roots, [], log=quiet)
        self.set("slot", self.reg.REG_DWORD, 2)
        self.assertEqual(auto_direction(diff()), "up")
        backup = run("down")                                # the cloud's back, after backing up this PC's
        self.assertEqual(self.tree()["values"]["slot"][1], 1)
        history.restore(history.plan_restore(backup, roots, []), G, roots, log=quiet)
        self.assertEqual(self.tree()["values"]["slot"][1], 2)
        history.restore(history.plan_restore(good, roots, []), G, roots, log=quiet)
        self.assertEqual(self.tree()["values"]["slot"][1], 1)
        self.wipe()                                         # the game was removed: never deletes the cloud's by itself
        self.assertEqual(auto_direction(diff()), "ask")

    def test_as_an_extra_location(self):
        cfg = {"folders": [{"id": "2", "name": "Windows registry", "file": "registry.json", "registry": [self.key]}]}
        app = SimpleNamespace(settings=SimpleNamespace(data={"games": {G: {"local_path": str(self.tmp / "saves")}}}))
        app._roots = lambda g, c: App._roots(app, g, c)
        roots = app._roots(G, cfg)
        local = folders.scan_local(roots)
        self.assertEqual(list(local), ["@2/registry.json"])
        [e] = App._diff(app, G, cfg, local, {})             # set on every PC, without choosing where it is
        self.assertEqual(e.status, "local_only")
        self.assertFalse(App._share_where(cfg, {"2": roots["2"]}))


if __name__ == "__main__":
    unittest.main()
