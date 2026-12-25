"""The app's looks: each has every colour, its text can be read, and the Novel theme's words fit their box.

Run with: python -m unittest discover tests
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mss.core.playtime import hearts                                    # noqa: E402
from mss.ui import sakura_art, theme, theme_art                         # noqa: E402
from mss.ui.fs_themes import THEME_LOOK, THEMES, _fit, _lines           # noqa: E402


def contrast(a, b):
    def light(c):
        v = [x / 255 for x in theme.rgb(c)]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    a, b = sorted((light(a), light(b)), reverse=True)
    return (a + 0.05) / (b + 0.05)


class Font:
    """Every character is 10 wide."""

    def measure(self, text):
        return 10 * len(text)


class Looks(unittest.TestCase):
    def tearDown(self):
        theme.use(theme.DEFAULT_LOOK)

    def test_every_look_has_every_colour(self):
        for table in (theme._DESKTOP, theme._FULLSCREEN):
            self.assertEqual(set(table), set(theme.LOOKS))
            for look, colors in table.items():
                self.assertEqual(set(colors), set(table["classic"]), look)

    def test_the_code_asks_only_for_colours_there_are(self):
        for f in (ROOT / "mss" / "ui").rglob("*.py"):
            for name, key in re.findall(r'\b(T|FS)\["(\w+)"\]', f.read_text("utf-8")):
                self.assertIn(key, theme.T if name == "T" else theme.FS, f"{f.name}: {name}[{key!r}]")

    def test_pink_text_can_be_read(self):
        t, f = theme._DESKTOP["sakura"], theme._FULLSCREEN["sakura"]
        for table, pairs in ((t, "ink/face muted/face danger/face hi/navy hi/t1 main_ink/main grid_ink/grid "
                                 "grid_dim/grid grid_add_ink/grid ink/grid_sel ink/field"),
                             (f, "ink/bg sub/bg dim/card focus_ink/focus off/action ink/green ink/amber ink/red "
                                 "ink/blue ink/button ink/action")):
            for pair in pairs.split():
                a, b = pair.split("/")
                self.assertGreaterEqual(contrast(table[a], table[b]), 4.5, pair)

    def test_visual_novel_text_can_be_read(self):
        from mss.ui import novel, novel_kit
        t = theme._DESKTOP["novel"]
        for pair in ("ink/face muted/face danger/field hi/navy main_ink/main grid_ink/grid grid_dim/grid "
                     "grid_add_ink/grid ink/grid_sel ink/field").split():
            a, b = pair.split("/")
            self.assertGreaterEqual(contrast(t[a], t[b]), 4.5, pair)
        for back, ink in [*novel.CHIPS.values(), novel.PLAIN_CHIP]:
            self.assertGreaterEqual(contrast(back, ink), 4.5, (back, ink))
        for kind, states in novel_kit.KINDS.items():
            for fill, low, _edge, _ring, ink in states:
                self.assertGreaterEqual(contrast("#%02x%02x%02x" % (low or fill), ink), 4 if low else 4.5, kind)

    def test_fonts_change_with_the_look_and_back(self):
        ui, before = theme.UI, (list(theme.UI), list(theme.UIB), list(theme.SMALL), list(theme.MONO))
        theme.use("novel")
        self.assertIs(theme.UI, ui)                 # other modules have this list
        self.assertNotEqual(theme.UI, before[0])
        theme.use("classic")
        self.assertEqual((theme.UI, theme.UIB, theme.SMALL, theme.MONO), before)

    def test_novel_scenes_are_made_at_any_size(self):
        from mss.ui import novel_art, novel_kit
        for w, h in ((1080, 700), (1360, 860), (2560, 1300)):
            for hero in (None, ROOT / "no-such-file.png"):
                self.assertEqual(novel_art.scene(w, h, int(h * 0.65), hero, None, hero).size, (w, h))
        self.assertEqual(novel_kit.text_box(900, 200).size, (900, 200))
        self.assertEqual(novel_kit.panel_picture(700, 90).size, (700, 90))
        for f in ("ZenMaruGothic-Medium.ttf", "ZenMaruGothic-Bold.ttf", "KaiseiDecol-Bold.ttf"):
            self.assertTrue((theme.ASSETS / "novel" / f).is_file(), f)

    def test_switching_there_and_back_changes_nothing(self):
        before = dict(theme.T), dict(theme.FS), dict(theme.C), theme_art.night_sky(80, 40).tobytes()
        theme.use("sakura")
        self.assertNotEqual(theme_art.night_sky(80, 40).tobytes(), before[3])
        theme.use("classic")
        self.assertEqual((dict(theme.T), dict(theme.FS), dict(theme.C), theme_art.night_sky(80, 40).tobytes()), before)

    def test_an_unknown_look_is_the_classic_one(self):
        for bad in (None, "", "neon"):
            self.assertEqual(theme.use(bad), "classic")

    def test_pictures_are_made_at_any_size(self):
        theme.use("sakura")
        for w, h in ((50, 40), (150, 225), (212, 68), (1300, 66)):
            self.assertEqual(theme_art.render_banner(w, h, "Mare Save Sync").size, (w, h))
            self.assertEqual(theme_art.night_sky(w, h).size, (w, h))
            self.assertEqual(theme_art.placeholder_cover(w, h, "A long name of a game").size, (w, h))
        self.assertEqual(theme_art.icon_image(16).size, (16, 16))
        self.assertEqual(sakura_art.text_box(300, 90, 0.4).size, (300, 90))

    def test_themes_with_their_own_colours_exist(self):
        for key, look in THEME_LOOK.items():
            self.assertIn(key, THEMES)
            self.assertIn(look, theme.LOOKS)


class Words(unittest.TestCase):
    def test_words_wrap_and_are_cut_at_the_last_line(self):
        self.assertEqual(_lines("one two three four", Font(), 80, 5), ["one two", "three", "four"])
        self.assertEqual(_lines("one two three four", Font(), 80, 2), ["one two", "three…"])
        self.assertEqual(_lines("one two", Font(), 80, 0), [])
        self.assertEqual(_lines("", Font(), 80, 3), [])

    def test_japanese_has_no_spaces_to_break_at(self):
        lines = _lines("桜の丘の学園で過ごす一年間の物語", Font(), 60, 2)
        self.assertEqual(lines, ["桜の丘の学園", "で過ごす一…"])

    def test_a_long_name_is_cut(self):
        self.assertEqual(_fit("Short", Font(), 60), "Short")
        self.assertEqual(_fit("A much too long name", Font(), 60), "A muc…")

    def test_nothing_is_wider_than_its_line(self):
        for width in (10, 25, 70):
            for room in (1, 3, 9):
                lines = _lines("supercalifragilistic is, well. a word", Font(), width, room)
                self.assertLessEqual(len(lines), room)
                self.assertTrue(all(Font().measure(ln) <= width for ln in lines), (width, lines))


class Hearts(unittest.TestCase):
    def test_grow_with_playtime(self):
        self.assertEqual([hearts(h * 3600) for h in (0, 0.9, 1, 5, 15, 40, 100, 5000)], [0, 0, 1, 2, 3, 4, 5, 5])
        self.assertEqual(hearts(None), 0)


if __name__ == "__main__":
    unittest.main()
