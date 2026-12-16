"""Fullscreen mode's themes: every one lays out any library, and choosing one is only saved when you take it.

Run with: python -m unittest discover tests
"""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw                                                        # noqa: E402

from mss.providers import sgdb                                                              # noqa: E402
from mss.ui import artwork, fs_art                                                          # noqa: E402
from mss.ui.fs_themes import ART_FITS, DEFAULT, NAMES, THEMES, FsThemesMixin, _Ahead                  # noqa: E402


class FakeApp(FsThemesMixin):
    def __init__(self, theme=None):
        self.settings = SimpleNamespace(data={"games": {}}, save=mock.Mock())
        if theme:
            self.settings.data["fs_theme"] = theme
        self.all_games, self._fs_start = [], 0
        self._fs_render = self._fs_refresh = lambda: None

    def art_info(self, g):
        return {}

    def game_info(self, g):
        return {}

    def _art_file(self, url):
        return None


class Layouts(unittest.TestCase):
    def test_every_theme_lays_out_any_library(self):
        for cls in THEMES.values():
            for W, H in ((640, 360), (640, 400), (860, 360)):
                for n in (1, 2, 3, 7, 20):
                    games = [f"Game {i}" for i in range(n)]
                    for g in {games[0], games[n // 2], games[-1]}:
                        with self.subTest(theme=cls.key, size=(W, H), games=n, selected=g):
                            theme = cls(_Ahead(FakeApp(), lambda: True), W, H)
                            shown = [s.game for s in theme.home(g, games).sprites if s.game]
                            self.assertIn(g, shown)
                            self.assertEqual(len(shown), len(set(shown)), "a game is shown twice")
                            self.assertIsNotNone(theme.game(g, games).info)


class Centring(unittest.TestCase):
    def focal(self, spots, span):
        """focal_x of a plain wide picture with striped blocks at `spots` [(left, right, stripe distance)]."""
        im = Image.new("RGB", (960, 310), (40, 40, 60))
        d = ImageDraw.Draw(im)
        for a, b, step in spots:
            for x in range(a, b, step):
                d.rectangle((x, 60, x + step // 2, 250), fill=(240, 240, 240))
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "hero.png")
            im.save(path)
            return fs_art.focal_x(path, span)

    def test_plain_or_centred_art_stays_centred(self):
        self.assertAlmostEqual(self.focal([], 0.57), 0.5, delta=0.02)
        self.assertAlmostEqual(self.focal([(380, 580, 40)], 0.57), 0.5, delta=0.03)

    def test_follows_a_subject_at_the_side(self):
        self.assertGreater(self.focal([(640, 900, 40)], 0.57), 0.6)

    def test_a_wide_crop_keeps_both_subjects(self):
        self.assertAlmostEqual(self.focal([(240, 400, 40), (560, 720, 40)], 0.57), 0.5, delta=0.06)


class WholeBanner(unittest.TestCase):
    def test_backdrops_show_both_ends_of_a_banner(self):
        im = Image.new("RGB", (960, 310), (90, 90, 90))
        im.paste((255, 0, 0), (0, 0, 60, 310))
        im.paste((0, 255, 0), (900, 0, 960, 310))
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "hero.png")
            im.save(path)
            for W, H in ((1280, 720), (1280, 800), (1720, 720)):
                for fit in ("whole", "center", "stretch"):
                    with self.subTest(size=(W, H), fit=fit):
                        out = fs_art.banner(path, W, H, fit)
                        self.assertEqual(out.size, (W, H))
                        left, right = out.getpixel((10, H // 2)), out.getpixel((W - 10, H // 2))
                        self.assertGreater(left[0], left[1] + 100)
                        self.assertGreater(right[1], right[0] + 100)

    def test_balanced_keeps_more_than_fill(self):
        im = Image.new("RGB", (930, 300), (0, 0, 0))
        for x in range(930):
            im.paste((x * 255 // 929,) * 3, (x, 0, x + 1, 300))        # how bright a column is says where it's from
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "hero.png")
            im.save(path)

            def shown(fit):
                out = fs_art.banner(path, 1280, 720, fit)
                self.assertEqual(out.size, (1280, 720))
                return out.getpixel((1279, 300))[0] - out.getpixel((0, 300))[0]
            self.assertLess(shown("fill") + 20, shown("balanced"))
            self.assertLess(shown("balanced") + 20, shown("stretch"))


class Choosing(unittest.TestCase):
    def test_art_fit_goes_round_and_is_saved(self):
        from mss.ui.fs_settings import FsSettingsMixin
        app = FakeApp()
        self.assertEqual(app.fs_art_fit(), "whole")
        seen = []
        for _ in ART_FITS:
            FsSettingsMixin._fs_next_art_fit(app)
            seen.append(app.settings.data["fs_art_fit"])
        self.assertEqual(seen, ["center", "fill", "balanced", "stretch", "whole"])
        self.assertEqual(app.settings.save.call_count, len(ART_FITS))
        app.settings.data["fs_art_fit"] = "gone"
        self.assertEqual(app.fs_art_fit(), "whole")

    def test_every_fit_fills_the_screen_without_art_too(self):
        for fit in ART_FITS:
            for theme in THEMES:
                with self.subTest(fit=fit, theme=theme):
                    self.assertEqual(fs_art.backdrop(theme, "game", None, None, 640, 360, fit).size, (640, 360))

    def test_unknown_theme_is_the_default(self):
        self.assertEqual(FakeApp().fs_theme_key(), DEFAULT)
        self.assertEqual(FakeApp("gone").fs_theme_key(), DEFAULT)

    def test_looking_is_not_saved_until_taken(self):
        app = FakeApp("slash")
        app.fs_pick_theme()
        app._fs_picking_input("right")
        self.assertNotEqual(app.fs_theme_key(), "slash")
        self.assertEqual(app.settings.data["fs_theme"], "slash")
        app._fs_picking_input("b")
        self.assertEqual(app.fs_theme_key(), "slash")
        app.fs_pick_theme()
        app._fs_picking_input("right")
        app._fs_picking_input("a")
        self.assertEqual(app.settings.data["fs_theme"], list(NAMES)[list(NAMES).index("slash") + 1])


class WideCovers(unittest.TestCase):
    def add(self, theme, art, images=lambda *a: [{"url": "u"}]):
        app = SimpleNamespace(settings=SimpleNamespace(data={"sgdb_key": "k"}), fs_theme_key=lambda: theme,
                              log_ts=lambda s: None)
        backend = mock.Mock()
        with mock.patch.object(sgdb.SGDB, "images", side_effect=images):
            return artwork.ArtworkMixin._add_wide_cover(app, backend, "G", art), backend.write_art.called

    def test_looked_up_once_and_only_for_the_themes_showing_them(self):
        old = {"sgdb_id": 1, "grid": "g"}
        self.assertEqual(self.add("reel", old), (dict(old, tile="u"), True))
        self.assertEqual(self.add("gallery", old), (old, False))
        self.assertEqual(self.add("reel", dict(old, tile="")), (dict(old, tile=""), False))
        self.assertEqual(self.add("reel", {"none": True}), ({"none": True}, False))

    def test_a_failed_lookup_keeps_the_artwork(self):
        old = {"sgdb_id": 1, "grid": "g"}
        self.assertEqual(self.add("reel", old, sgdb.SGDBError("down")), (old, False))


if __name__ == "__main__":
    unittest.main()
