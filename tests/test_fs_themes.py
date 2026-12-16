"""Fullscreen mode's themes: every one lays out any library, and choosing one is only saved when you take it.

Run with: python -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.providers import sgdb                                                              # noqa: E402
from mss.ui import artwork                                                                  # noqa: E402
from mss.ui.fs_themes import DEFAULT, NAMES, THEMES, FsThemesMixin, _Ahead                  # noqa: E402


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


class Choosing(unittest.TestCase):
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
