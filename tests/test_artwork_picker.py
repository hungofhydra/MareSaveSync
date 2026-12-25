"""The artwork picker: only what's picked changes.

Run with: python -m unittest discover tests
"""
import shutil
import sys
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.art import images, sources as art_sources                      # noqa: E402
from mss.art.picks import Picks, merge                                  # noqa: E402
from mss.info import sources as info_sources                            # noqa: E402
from mss.providers import igdb, sgdb                                    # noqa: E402
from mss.storage.folder import FolderBackend                            # noqa: E402
from mss.ui.artwork import ArtworkMixin                                 # noqa: E402
from mss.ui.dialogs import metadata                                     # noqa: E402

G = "Game"
ART = {"sgdb_id": 1, "sgdb_name": "Game", "grid": "g0", "hero": "h0", "logo": "l0", "tile": "t0"}
NEW = {"sgdb_id": 2, "sgdb_name": "Other"}


def img(url):
    return {"url": url, "_file": None}


class Merge(unittest.TestCase):
    def test_only_the_picked_image_changes(self):
        self.assertEqual(merge(ART, {"hero": "h9"}, cover_from=NEW), dict(ART, hero="h9"))
        self.assertEqual(merge(ART, {"grid": "g9"}, cover_from=NEW), dict(ART, grid="g9"))

    def test_missing_kinds_stay_missing(self):
        old = {"sgdb_id": 1, "grid": "g0"}      # no "tile": it's still added when a theme needs it
        self.assertNotIn("tile", merge(old, {"hero": "h9"}))

    def test_first_art_of_a_game(self):
        self.assertEqual(merge({"none": True}, {"grid": "g9"}, cover_from=NEW), dict(NEW, grid="g9", tile=""))
        self.assertEqual(merge({"none": True}, {"hero": "h9"}), {"hero": "h9"})

    def test_everything_replaces_the_match(self):
        new = merge(ART, {"grid": "g9", "logo": ""}, match={"igdb_id": 5, "igdb_name": "X"})
        self.assertEqual(new, {"igdb_id": 5, "igdb_name": "X", "grid": "g9", "logo": "", "hero": "h0", "tile": "t0"})


class PickState(unittest.TestCase):
    def test_click_again_or_current_undoes(self):
        for undo in ("g9", "g0"):
            p = Picks(ART)
            p.toggle("grid", img("g9"))
            self.assertEqual(p.urls(), {"grid": "g9"})
            p.toggle("grid", img(undo))
            self.assertEqual(p.urls(), {})
            self.assertEqual(p.shown("grid"), "g0")

    def test_take_all_keeps_clicked_images(self):
        p = Picks(ART)
        p.toggle("hero", img("mine"))
        p.take_all({"grid": img("a"), "hero": img("a"), "logo": img(""), "tile": img("t0")}, NEW)
        self.assertEqual(p.urls(), {"grid": "a", "hero": "mine", "logo": ""})
        p.take_all({"grid": img("b"), "hero": img("b"), "logo": img("b"), "tile": img("b")}, NEW)
        self.assertEqual(p.urls(), {"grid": "b", "hero": "mine", "logo": "b", "tile": "b"})


class Providers(unittest.TestCase):
    def test_art_for_takes_a_logo(self):
        for cls, key in ((sgdb.SGDB, "k"), (igdb.IGDB, "a:b")):
            with mock.patch.object(cls, "images", lambda s, kind, gid: [{"url": kind}]):
                art = cls(key).art_for(1, "n", logo_url="mine")
                self.assertEqual((art["logo"], art["grid"], art["tile"]), ("mine", "grids", "tiles"))


class FakeSource:
    """Two games, 7 and 8, with two images of each kind; 8 has no logo."""
    def __init__(self, key):
        pass

    def search(self, term):
        return [{"id": 7, "name": "Seven"}, {"id": 8, "name": "Eight"}]

    def images(self, kind, gid):
        return [] if (kind, gid) == ("logos", 8) else [{"url": f"{kind}-{gid}-{i}"} for i in (1, 2)]

    def art_for(self, gid, name="", grid=None, hero=None, tile=None, logo=None):
        return {"sgdb_id": gid, "sgdb_name": name, "grid": grid or "first", "hero": hero or "first",
                "tile": tile or "first", "logo": logo or "first"}

    def fetch(self, name, gid=None):
        return {"name": f"Info {gid}", "description": "d"}


class FakeApp(ArtworkMixin, tk.Tk):
    busy, icon16, game = False, None, None

    def _field(self, w):
        return {}

    def log_ts(self, m):
        pass

    def run_bg(self, label, fn, done=None, failed=None):
        done(fn())

    def _show_meta(self, g, art=None, info=None):
        self.saved.append((art, info))


class Dialog(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        src = art_sources.Source("SteamGridDB", "sgdb_key", FakeSource, "sgdb")
        for p in (mock.patch.object(images, "app_dir", lambda: self.tmp),
                  mock.patch.object(images, "fetch", lambda url: None),
                  mock.patch.dict(art_sources.SOURCES, {"SteamGridDB": src}),
                  mock.patch.dict(info_sources.SOURCES,
                                  {"SteamGridDB": info_sources.Source("SteamGridDB", "sgdb_key", FakeSource)})):
            p.start()
            self.addCleanup(p.stop)
        try:
            self.app = FakeApp()
        except tk.TclError as ex:
            self.skipTest(f"no display: {ex}")
        self.addCleanup(self.app.destroy)
        self.app.saved = []
        self.app.settings = mock.Mock(data={"art_cache": {G: dict(ART)}, "sgdb_key": "k"})
        self.app.backend = FolderBackend(self.tmp)
        self.app.backend.create_game(G)
        self.app.backend.write_art(G, dict(ART))

    def until(self, cond):
        end = time.time() + 10
        while not cond():
            self.assertLess(time.time(), end, "timed out")
            self.app.update()
            time.sleep(0.01)

    def open(self):
        d = metadata.MetadataDialog(self.app, G)
        self.until(lambda: d.imgs["grid"] and d.infos.get(7))
        return d

    def tab(self, d, kind):
        d.kind_var.set(kind)
        d._set_kind()
        self.until(lambda: d.imgs[kind])

    def select(self, d, i):
        d.res_list.selection_clear(0, "end")
        d.res_list.selection_set(i)
        d._on_select()
        gid = d.results[i]["id"]
        self.until(lambda: d.loaded[d.kind] == gid and d.imgs[d.kind] and d.infos.get(gid))

    def use(self, d):
        d.apply()
        self.until(lambda: not d.winfo_exists())

    def test_nothing_preselected_and_nothing_saved(self):
        d = self.open()
        self.select(d, 1)
        for k in metadata.KINDS:
            if k != "logo":
                self.tab(d, k)
        self.assertEqual(d.picks.urls(), {})
        self.assertEqual(d._tiles()[0]["url"], "t0")
        self.assertEqual(d.ok_btn["state"], "disabled")
        d.apply()
        self.app.update()
        self.assertTrue(d.winfo_exists())
        self.assertEqual(self.app.saved, [])
        d.destroy()

    def test_only_the_banner(self):
        d = self.open()
        self.tab(d, "hero")
        d._choose(d.imgs["hero"][1])
        self.assertTrue(d.tabs["hero"]["text"].startswith("●"))
        self.assertEqual(d.tabs["grid"]["text"], "Cover")
        # The art in the cloud was changed on another PC meanwhile: that stays too.
        self.app.backend.write_art(G, dict(ART, logo="l5"))
        self.use(d)
        want = dict(ART, hero="heroes-7-2", logo="l5")
        self.assertEqual(self.app.saved, [(want, None)])
        self.assertEqual(self.app.backend.read_art(G), want)

    def test_picks_from_two_games(self):
        d = self.open()
        d._choose(d.imgs["grid"][1])
        self.select(d, 1)
        self.assertIn("grids-7-2", [t["url"] for t in d._tiles()])
        self.tab(d, "hero")
        d._choose(d.imgs["hero"][0])
        self.use(d)
        self.assertEqual(self.app.saved, [(dict(ART, grid="grids-7-2", hero="heroes-8-1"), None)])

    def test_only_the_info(self):
        d = self.open()
        d.info_chk.invoke()
        self.select(d, 1)           # looking at another game doesn't change what was ticked
        self.use(d)
        self.assertEqual(self.app.saved, [(None, {"name": "Info 7", "description": "d"})])
        self.assertEqual(self.app.backend.read_art(G), ART)

    def test_own_image(self):
        f = self.tmp / "own.png"
        from PIL import Image
        Image.new("RGB", (9, 9)).save(f)
        d = self.open()
        with mock.patch.object(metadata.filedialog, "askopenfilename", lambda **k: str(f)):
            d.pick_file()
        self.use(d)
        (art, info), = self.app.saved
        self.assertTrue(images.is_custom(art["grid"]))
        self.assertEqual((dict(art, grid="g0"), info), (ART, None))

    def test_everything_from_another_game(self):
        d = self.open()
        self.select(d, 1)
        d.use_everything()
        self.until(lambda: not d.waiting)
        self.assertEqual(self.app.saved, [])        # shown first, saved by Use this
        self.assertIn("logo (removed)", d.summary["text"])
        self.use(d)
        self.assertEqual(self.app.saved, [({"sgdb_id": 8, "sgdb_name": "Eight", "grid": "grids-8-1",
                                            "hero": "heroes-8-1", "tile": "tiles-8-1", "logo": ""},
                                           {"name": "Info 8", "description": "d"})])

    def test_adding_a_game_preselects(self):
        def drive(d):
            if not (d.imgs["grid"] and d.infos.get(7)):
                d.after(20, drive, d)
                return
            self.assertEqual(d.picks.urls(), {"grid": "grids-7-1"})
            d._choose(d.imgs["grid"][1])
            d.apply()
        orig = metadata.MetadataDialog.wait_window
        with mock.patch.object(metadata.MetadataDialog, "wait_window",
                               lambda d, *a: (d.after(20, drive, d), orig(d, *a))):
            res = metadata.MetadataDialog(self.app, "New", add=True).result
        self.assertEqual(res, {"name": "Info 7", "info": {"name": "Info 7", "description": "d"},
                               "art": {"sgdb_id": 7, "sgdb_name": "Seven", "grid": "grids-7-2", "hero": "first",
                                       "tile": "first", "logo": "first"}})
        self.assertEqual(self.app.saved, [])


if __name__ == "__main__":
    unittest.main()
