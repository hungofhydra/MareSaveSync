"""Fullscreen mode's themes: how the home screen and a game's page look. All of them put the games' art first.

A theme says where things go: its home() and game() return the pictures to show (Sprites) and where the text goes.
FsThemesMixin does the rest for all of them: making the pictures (fs_art.py), gliding them to their new places,
fading between backdrops, and the parts every theme has (the game's actions, alerts, button hints, clock).
"Classic" is the older look with more text, drawn by fullscreen.py itself.

Sizes are for a 1600 × 900 screen; self.p() scales them.
"""
from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from ..core.playtime import MAX_HEARTS, fmt_ago, fmt_play_long, hearts
from ..info import format as info_format
from .theme import FS, look, pink, rgb

try:
    from PIL import Image, ImageTk
    from . import fs_art, sakura_art
except Exception:                   # Pillow missing: only Classic works
    Image = ImageTk = fs_art = sakura_art = None

DEFAULT = "gallery"
ART_FITS = {"whole": "Whole picture", "center": "Whole, centred", "fill": "Fill the screen",      # setting "fs_art_fit"
            "balanced": "Balanced", "stretch": "Stretch"}
FIT_ABOUT = {"whole": "All of it, blurred below", "center": "All of it, blurred around", "fill": "The sides are cut off",
             "balanced": "Cut a little, pulled a little", "stretch": "All of it, pulled taller"}
CACHE_PIXELS = 45_000_000           # pictures kept ready, about 180 MB
BACKDROPS = 5
GLIDE, FADE, SPREAD = 0.20, 0.26, 0.45      # seconds
WHITE, BLACK = "#ffffff", "#000000"


@dataclass
class Sprite:
    key: object                     # what it is: the same key in the next picture glides there from here
    image: tuple                    # (PhotoImage, its alpha channel or None)
    x: float                        # centre
    y: float
    z: int = 0
    game: str | None = None         # tapping it selects (or opens) this game
    frames: list | None = None      # pictures to play while it arrives, the last one being `image`


@dataclass
class Scene:
    """What a theme wants on the screen."""
    sprites: list
    alert: tuple | None = None      # (x, y, "w" or "center"): where a warning about the saves goes
    info: dict | None = None        # a game's page: x, y, width, anchor ("top" / "bottom"), logo (w, h) or None
    dialog: dict | None = None      # a text box's words (Novel): x, y, width, bottom, plate (x, y)


class Theme:
    key = name = about = ""
    vertical = False                # up / down move between the games too
    wraps = False                   # the last game is followed by the first
    page = 5

    def __init__(self, app, W, H):
        self.app, self.W, self.H = app, W, H
        self.s = min(W / 1600, H / 900)

    def p(self, v):
        return round(v * self.s)

    def around(self, games, g, reach):
        """[(distance from the selected game, game)] of it and its neighbours, going round at the ends."""
        n, i = len(games), games.index(g)
        out = []
        for k, name in enumerate(games):
            d = (k - i) % n
            d = d - n if d > n / 2 else d
            if abs(d) <= reach:
                out.append((d, name))
        return out

    def window(self, games, g, n):
        """The n games to show, with the selected one among them (keeps its place while it can)."""
        a, i = self.app, games.index(g)
        a._fs_start = max(0, min(a._fs_start, i, max(0, len(games) - n)))
        if i >= a._fs_start + n:
            a._fs_start = i - n + 1
        return games[a._fs_start:a._fs_start + n]

    def pic(self, *key, make):
        return self.app._fs_pic((self.key, *key, self.W, self.H, look()), make)

    def art(self, g):
        return self.app._fs_files_of(g)

    def home(self, g, games) -> Scene:
        raise NotImplementedError

    def game(self, g, games) -> Scene:
        raise NotImplementedError


class Gallery(Theme):
    key, name, about = "gallery", "Gallery", "One game's art fills the screen"
    page = 8

    def home(self, g, games):
        p, W, H = self.p, self.W, self.H
        shown = self.window(games, g, 8)
        sprites, x = [self.app._fs_logo_sprite(g, p(72), H - p(104), p(460), p(230), "sw")], W - p(40)
        for name in reversed(shown):
            sel = name == g
            w, h = (p(112), p(168)) if sel else (p(76), p(114))
            cover = self.art(name)["grid"]
            im = self.pic("thumb", name, cover, sel, make=lambda: fs_art.card(
                cover, name, w, h, self.s * 0.7, sel, light=1.0 if sel else 0.8))
            sprites.append(Sprite(name, im, x - w / 2, H - p(104) - h / 2, 2 if sel else 1, name))
            x -= w + p(14)
        return Scene(sprites, (p(72), H - p(380), "w"))

    def game(self, g, games):
        return Scene([], info=dict(x=self.p(72), y=self.H - self.p(104), anchor="bottom", width=self.p(1000),
                                   logo=(self.p(460), self.p(230))))


class Panels(Theme):
    key, name, about = "panels", "Panels", "Tall slices of every game's art; the selected one opens wide"
    page = 7

    def _slices(self, g, games, thin):
        p, W, H = self.p, self.W, self.H
        lap = p(54)
        shown = self.window(games, g, max(3, round(W / p(200))))
        total, n = W + p(120), len(shown)
        wide = total + (n - 1) * (lap - thin)
        sprites, x = [], -p(60)
        for name in shown:
            sel = name == g
            w = wide if sel else thin
            a = self.art(name)
            im = self.pic("slice", name, a["hero"], a["grid"], w, sel, make=lambda: fs_art.panel(
                a["hero"], a["grid"], w, H, p(60), sel))
            sprites.append(Sprite(name, im, x + w / 2, H / 2, 2 if sel else 1, name))
            if sel:
                mid = x + w / 2 - p(15)
            x += w - lap
        return sprites, mid

    def home(self, g, games):
        sprites, mid = self._slices(g, games, self.p(160))
        sprites.append(self.app._fs_logo_sprite(g, mid, self.H - self.p(100), self.p(420), self.p(210), "s"))
        return Scene(sprites, (mid, self.H - self.p(345), "center"))

    def game(self, g, games):
        sprites, mid = self._slices(g, games, self.p(92))
        w = self.p(880)
        return Scene(sprites, info=dict(x=mid - w // 2, y=self.H - self.p(104), anchor="bottom", width=w,
                                        logo=(self.p(420), self.p(210))))


class Wide(Theme):
    """Shared by the themes that pick a game by its wide cover."""
    wraps = True

    def tile(self, name, w, h, sel, light):
        a = self.art(name)
        return self.pic("tile", name, a["tile"], a["hero"], a["logo"], w, make=lambda: fs_art.wide_tile(
            a["tile"], a["hero"], a["logo"], name, w, h, self.s, sel, light))


class Marquee(Wide):
    key, name, about = "marquee", "Marquee", "Wide covers along the bottom"

    def home(self, g, games):
        p, H, n = self.p, self.H, len(games)
        i, sprites = games.index(g), []
        for d in range(min(n, 1 + math.ceil((self.W - p(414)) / p(230)))):
            name, sel = games[(i + d) % n], d == 0
            w, h = (p(340), p(159)) if sel else (p(210), p(98))
            x = p(72) if sel else p(434) + (d - 1) * p(230)
            sprites.append(Sprite(name, self.tile(name, w, h, sel, 1.0 if sel else 0.75), x + w / 2,
                                  H - p(100) - h / 2, 2 if sel else 1, name))
        return Scene(sprites, (p(72), H - p(300), "w"))

    def game(self, g, games):
        p, (w, h) = self.p, (self.p(460), self.p(215))
        return Scene([Sprite(g, self.tile(g, w, h, True, 1.0), p(72) + w / 2, self.H - p(104) - h / 2, 2, g)],
                     info=dict(x=p(572), y=self.H - p(104), anchor="bottom", width=p(880), logo=None))


class Reel(Wide):
    key, name, about = "reel", "Reel", "Wide covers down the side, clear of the art"
    vertical = True

    def home(self, g, games):
        p, mid, sprites = self.p, self.H / 2, []
        for d, name in self.around(games, g, math.ceil((mid - p(98)) / p(125))):
            sel = d == 0
            w, h = (p(340), p(159)) if sel else (p(230), p(107))
            y = mid + (0 if sel else math.copysign(p(98) + h / 2 + (abs(d) - 1) * (h + p(18)), d))
            sprites.append(Sprite(name, self.tile(name, w, h, sel, 1.0 if sel else 0.68), p(72) + w / 2, y,
                                  2 if sel else 1, name))
        return Scene(sprites, (p(436), mid, "w"))

    def game(self, g, games):
        p, (w, h) = self.p, (self.p(460), self.p(215))
        y = self.H / 2 - p(250)
        return Scene([Sprite(g, self.tile(g, w, h, True, 1.0), p(72) + w / 2, y + h / 2, 2, g)],
                     info=dict(x=p(72), y=y + h + p(36), anchor="top", width=p(640), logo=None))


class Moonrise(Theme):
    key, name, about = "moonrise", "Moonrise", "Games as moons; opening one spreads its art over the screen"
    wraps = True

    def center(self):
        return self.W // 2, self.p(440)

    def home(self, g, games):
        p, (cx, cy) = self.p, self.center()
        sprites = []
        for d, name in self.around(games, g, 3):
            a, color = self.art(name), self.app._fs_tint(name)
            if d == 0:
                size = p(760)
                im = self.pic("world", name, a["hero"], a["grid"], make=lambda: fs_art.moon(
                    a["hero"], a["grid"], size, self.s, color, self.W, self.H, cy))
                sprites.append(Sprite(name, im, cx, cy, 5, name))
                continue
            size = p((0, 220, 140, 90)[abs(d)])
            t = math.radians((0, -20, 22, 48)[abs(d)])
            newer = self.app.settings.data["games"].get(name, {}).get("state") == "cloud_newer"
            im = self.pic("moon", name, a["hero"], a["grid"], size, newer, make=lambda: fs_art.moon(
                a["hero"], a["grid"], size, self.s, color, ring=(90, 157, 255) if newer else None))
            sprites.append(Sprite(name, im, cx + math.copysign(p(640) * math.cos(t), d),
                                  p(470) + p(330) * math.sin(t), 4 - abs(d), name))
        sprites.append(self.app._fs_logo_sprite(g, cx, p(785), p(400), p(180), "s", z=6))
        return Scene(sprites, (cx, p(856), "center"))

    def game(self, g, games):
        return Scene([], info=dict(x=self.p(72), y=self.H - self.p(104), anchor="bottom", width=self.p(1000),
                                   logo=(self.p(460), self.p(230))))


class Shelf(Theme):
    key, name, about = "shelf", "Shelf", "Boxed games on a shelf; the selected one turns to face you"
    page = 10

    def _box(self, g, w, h):
        a, color, s = self.art(g), self.app._fs_tint(g), self.s
        pics = [self.pic("box", g, a["grid"], a["logo"], w, t, make=lambda: fs_art.box(
            a["grid"], a["logo"], g, w, h, s, color, t)) for t in ((0.3, 0.6, 0.85, 1.0) if self.app._fs_motion()
                                                                   else (1.0,))]
        bw, bh = fs_art.box_size(w, h, s)
        return pics, bw, bh

    def home(self, g, games):
        p, floor = self.p, self.H - self.p(100)
        room = min(self.W * 0.62, self.W - p(144)) - p(282)
        sprites, x = [], p(72)
        for name in self.window(games, g, max(3, 1 + int(room // p(66)))):
            if name == g:
                pics, bw, bh = self._box(g, p(232), p(348))
                sprites.append(Sprite(name, pics[-1], x - p(20) + bw / 2, floor + fs_art.box_foot(self.s) - bh / 2, 2,
                                      name, pics))
                x += p(264)
                continue
            w, h, a, color = p(60), p(270), self.art(name), self.app._fs_tint(name)
            im = self.pic("spine", name, a["logo"], make=lambda: fs_art.spine(a["logo"], name, w, h, color))
            sprites.append(Sprite(name, im, x + w / 2, floor - h / 2, 1, name))
            x += p(66)
        return Scene(sprites, (p(72), self.H - p(44), "w"))

    def game(self, g, games):
        p = self.p
        pics, bw, bh = self._box(g, p(300), p(450))
        return Scene([Sprite(g, pics[-1], p(52) + bw / 2, self.H - p(100) + fs_art.box_foot(self.s) - bh / 2, 2, g)],
                     info=dict(x=p(500), y=self.H - p(124), anchor="bottom", width=p(880), logo=None))


class Slash(Theme):
    key, name, about = "slash", "Slash", "Slashed bars in each game's own colour"
    vertical = wraps = True

    def _bar(self, name, w, h, sel, offset):
        a, color, p = self.art(name), self.app._fs_tint(name), self.p
        im = self.pic("bar", name, a["hero"], a["grid"], a["logo"], w, sel, make=lambda: fs_art.bar(
            a["hero"], a["grid"], a["logo"], name, w, h, self.s, sel, color, p(80)))
        x, y = fs_art.bar_center(-p(80), self.H / 2, w, h, offset, p(20) if sel else 0)
        return Sprite(name, im, x, y, 5 if sel else 1, name)

    def home(self, g, games):
        p, sprites = self.p, []
        for d, name in self.around(games, g, 3):
            off = math.copysign(p((0, 149, 263, 377)[abs(d)]), d) if d else 0
            sprites.append(self._bar(name, p((600, 410, 375, 340)[abs(d)]), p(100 if d else 170), d == 0, off))
        return Scene(sprites, (p(590), self.H / 2 + p(44), "w"))

    def game(self, g, games):
        p = self.p
        return Scene([self._bar(g, p(700), p(170), True, 0)],
                     info=dict(x=p(72), y=self.H - p(290), anchor="top", width=p(640), logo=None))


class Hand(Theme):
    key, name, about = "hand", "Hand", "A hand of cards; opening a game plays it"
    wraps = True

    def home(self, g, games):
        p, base, sprites = self.p, self.H - self.p(900), []
        cx = min(self.W / 2, p(480))            # left of the button hints
        for d, name in self.around(games, g, 3):
            cover, k = self.art(name)["grid"], abs(d)
            if d == 0:
                sprites.append(self._played(g, p(200), p(300), 0, cx, base + p(722)))
                continue
            w, h, angle = p(150), p(225), -math.copysign((0, 7, 14, 21)[k], d)
            im = self.pic("card", name, cover, angle, make=lambda: fs_art.card(
                cover, name, w, h, self.s, light=0.82, angle=angle))
            sprites.append(Sprite(name, im, cx + math.copysign(p((0, 158, 268, 372)[k]), d),
                                  base + p((0, 854, 876, 912)[k]), 4 - k, name))
        return Scene(sprites, (cx, base + p(535), "center"))

    def _played(self, g, w, h, angle, x, y):
        cover, color = self.art(g)["grid"], self.app._fs_tint(g)
        im = self.pic("played", g, cover, w, make=lambda: fs_art.card(
            cover, g, w, h, self.s, True, color, angle=angle, foil=True))
        return Sprite(g, im, x, y, 6, g)

    def game(self, g, games):
        p = self.p
        return Scene([self._played(g, p(360), p(540), 4, p(320), self.H / 2 - p(10))],
                     info=dict(x=p(600), y=self.H / 2 + p(250), anchor="bottom", width=p(880),
                               logo=(p(460), p(230))))


class Novel(Theme):
    key, name, about = "novel", "Novel", "A visual novel: your games stand behind a pink text box"
    page = 6

    def _box(self, x, y, w, h):
        im = self.pic("textbox", w, h, make=lambda: sakura_art.text_box(w, h, self.s))
        return Sprite("textbox", im, x + w / 2, y + h / 2, 4)

    def home(self, g, games):
        p, W, H = self.p, self.W, self.H
        x, y, w, h = p(72), H - p(312), W - p(144), p(218)
        sprites, right = [self._box(x, y, w, h)], W - p(110)
        for name in reversed(self.window(games, g, 6)):         # they stand behind the text box
            sel, cover = name == g, self.art(name)["grid"]
            cw, ch = (p(236), p(354)) if sel else (p(130), p(195))
            im = self.pic("cast", name, cover, sel, make=lambda: fs_art.card(
                cover, name, cw, ch, self.s, sel, sakura_art.PINK if sel else None, light=1.0 if sel else 0.78))
            sprites.append(Sprite(name, im, right - cw / 2, y + p(24) - ch / 2, 3 if sel else 2, name))
            right -= cw + p(16)
        return Scene(sprites, (p(112), y - p(72), "w"),
                     dialog=dict(x=p(116), y=y + p(46), width=w - p(150), bottom=y + h - p(16), plate=(p(104), y)))

    def game(self, g, games):
        p, W, H = self.p, self.W, self.H
        x, y, w, h = p(72), H - p(520), W - p(144), p(426)
        cover, cw, ch = self.art(g)["grid"], p(300), p(450)
        im = self.pic("lead", g, cover, make=lambda: fs_art.card(cover, g, cw, ch, self.s, True, sakura_art.PINK))
        left = x + cw + p(80)
        return Scene([self._box(x, y, w, h), Sprite(g, im, x + p(36) + cw / 2, y + h - p(28) - ch / 2, 5, g)],
                     info=dict(x=left, y=y + h - p(14), anchor="bottom", width=x + w - left - p(40), logo=None),
                     dialog=dict(x=left, y=y + p(44), width=x + w - left - p(110), bottom=None, plate=(left - p(12), y)))


THEMES = {t.key: t for t in (Gallery, Panels, Marquee, Reel, Moonrise, Shelf, Slash, Hand, Novel)}
THEME_LOOK = {"novel": "sakura"}    # themes with colours of their own (a key of theme.LOOKS), whatever the app's look
NAMES = {**{k: t.name for k, t in THEMES.items()}, "classic": "Classic"}
ABOUT = {**{k: t.about for k, t in THEMES.items()}, "classic": "The original look, with each game's details"}


def wants_tiles(key) -> bool:
    """Whether a theme shows wide covers, which are only looked up then."""
    return issubclass(THEMES.get(key, Theme), Wide)


class FsThemesMixin:
    """Part of App (see ui/app.py)."""

    _fs_picking = None              # while choosing a theme: the one being looked at
    _fs_glide = _fs_fade = None     # (after id) of the movement / the fade going on
    _fs_bg_shown = None             # key of the backdrop on the screen (or being faded to)
    _fs_bg_pil = _fs_bg_photo = None
    _fs_scene_is = None             # (theme, width, height) of the sprites on the screen

    # ------------------------------------------------------------ which theme
    def fs_theme_key(self) -> str:
        key = self._fs_picking or self.settings.data.get("fs_theme")
        if fs_art is None:
            return "classic"
        return key if key in NAMES else "novel" if pink() else DEFAULT

    def _fs_theme(self) -> Theme | None:
        """The theme drawing the current view; None: fullscreen.py draws it (Classic, and the pages of text)."""
        cls = THEMES.get(self.fs_theme_key())
        if cls is None or self._fs_view not in ("home", "game") or self._fs_focus is None:
            return None
        return cls(self, self._fs_c.winfo_width(), self._fs_c.winfo_height())

    def set_fs_theme(self, key):
        self.settings.data["fs_theme"] = key
        self.settings.save()
        if wants_tiles(key):
            for g in self.all_games:            # older artwork has no wide cover yet
                art = self.art_info(g)
                if art.get("sgdb_id") and "tile" not in art:
                    self.art_q.put((g, False))
        self._fs_refresh()

    def fs_art_fit(self) -> str:
        """How a game's banner fills the screen: a key of ART_FITS."""
        fit = self.settings.data.get("fs_art_fit")
        return fit if fit in ART_FITS else "whole"

    def set_fs_art_fit(self, fit):
        self.settings.data["fs_art_fit"] = fit
        self.settings.save()
        self._fs_refresh()

    def fs_pick_theme(self):
        """Choose a theme by looking through them with your own games."""
        if fs_art is None:
            self.tell("Theme", "The themes need Pillow, which isn't installed.", "warning")
            return
        self._fs_view, self._fs_picking = "home", self.fs_theme_key()
        self._fs_render()

    def _fs_picking_input(self, b):
        keys, cur = list(NAMES), self.fs_theme_key()
        if b in ("left", "right", "up", "down", "lb", "rb"):
            step = 1 if b in ("right", "down", "rb") else -1
            self._fs_picking = keys[(keys.index(cur) + step) % len(keys)]
        elif b in ("a", "b", "start", "back"):
            self._fs_picking = None
            if b == "a":
                self.set_fs_theme(cur)
        self._fs_render()

    def _fs_motion(self) -> bool:
        return self.settings.data.get("fs_motion", True)

    # ------------------------------------------------------------ pictures
    def _fs_files_of(self, g) -> dict:
        art = self.art_info(g)
        out = {}
        for k in ("grid", "hero", "logo", "tile"):
            f = self._art_file(art.get(k))
            out[k] = str(f) if f else None
        return out

    def _fs_tint(self, g):
        a = self._fs_files_of(g)
        return fs_art.tint(a["grid"] or a["hero"])

    def _fs_pic(self, key, make):
        """(PhotoImage, alpha) of a picture, made once and kept while there's room."""
        cache = self.__dict__.setdefault("_fs_pics", OrderedDict())
        if key in cache:
            cache.move_to_end(key)
            return cache[key][0]
        im = self.__dict__.get("_fs_ready", {}).pop(key, None) or make()
        alpha = im.getchannel("A") if im.mode == "RGBA" else None
        cache[key] = ((ImageTk.PhotoImage(im), alpha), im.width * im.height)
        total = sum(n for _, n in cache.values())
        while total > CACHE_PIXELS and len(cache) > 1:
            total -= cache.popitem(last=False)[1][1]        # pictures on the screen are also held by the scene
        return cache[key][0]

    def _fs_look_ahead(self, theme, g, games):
        """Make the pictures of the likely next screens in the background, so going there doesn't stutter."""
        if self._fs_view == "game":
            return
        i, n = games.index(g), len(games)
        near = [games[(i + d) % n] if theme.wraps else games[max(0, min(n - 1, i + d))] for d in (1, -1)]
        turn = self._fs_turn = object()         # moving on replaces this round by the next

        def work():
            ahead = _Ahead(self, lambda: turn is self._fs_turn and self.fs_on)
            other = type(theme)(ahead, theme.W, theme.H)
            try:
                for name in near:
                    ahead._fs_start = self._fs_start
                    other.home(name, games)
                other.game(g, games)
            except _Stale:
                pass
            except Exception as ex:
                self.log_ts(f"Fullscreen pictures: {ex}")
        self._debounce("fsahead", 60, lambda: threading.Thread(target=work, daemon=True).start())

    def _fs_logo_sprite(self, g, x, y, w, h, anchor, z=8) -> Sprite:
        """The game's logo (or name) with its bottom left ("sw") or bottom middle ("s") at x, y."""
        logo = self._fs_files_of(g)["logo"]
        name = self._fs_title(g)
        im = self._fs_pic(("logo", logo, name, w, h), lambda: fs_art.logo_image(logo, name, w, h))
        iw, ih = im[0].width(), im[0].height()
        return Sprite(("logo", g), im, x + (iw / 2 if anchor == "sw" else 0), y - ih / 2, z)

    def _fs_title(self, g):
        info = self.game_info(g)
        return (info.get("name") or g) if info_format.found(info) else g

    # ------------------------------------------------------------ backdrop
    def _fs_backdrop(self, theme, g, games):
        """Put up the backdrop of g. It's made in the background; until it's ready the last one stays."""
        W, H, a, fit = theme.W, theme.H, self._fs_files_of(g), self.fs_art_fit()
        key = ("theme", theme.key, self._fs_view, a["hero"], a["grid"], W, H, fit, look())
        made = self.__dict__.setdefault("_fs_backdrops", OrderedDict())
        self._fs_bg_want = key
        if self._fs_bg_photo is None or (self._fs_bg_photo.width(), self._fs_bg_photo.height()) != (W, H):
            self._fs_stop_fade()
            self._fs_bg_pil = Image.new("RGB", (W, H), fs_art._ink())
            self._fs_bg_photo, self._fs_bg_shown = ImageTk.PhotoImage(self._fs_bg_pil), None
        if key in made:
            made.move_to_end(key)
            self._fs_show_backdrop(key)
        else:
            near = [self._fs_files_of(n)["hero"] for _, n in theme.around(games, g, 2)]
            first, view = self._fs_bg_shown is None, self._fs_view

            def make():
                if key != self._fs_bg_want or key in self._fs_bg_making:
                    return
                self._fs_bg_making.add(key)

                def work():
                    try:
                        im = fs_art.backdrop(theme.key, view, a["hero"], a["grid"], W, H, fit)
                    except Exception as ex:
                        self.log_ts(f"Fullscreen backdrop for {g}: {ex}")
                        im = Image.new("RGB", (W, H), fs_art._ink())
                    self.q.put(("fsbg", key, im))
                    fs_art.preload(near, H)         # so moving to the next games doesn't wait for their art
                threading.Thread(target=work, daemon=True).start()
            opening = self._fs_bg_shown is not None and self._fs_bg_shown[2] != view
            self._debounce("fsbg", 0 if first or opening else 110, make)
        self._fs_c.create_image(0, 0, image=self._fs_bg_photo, anchor="nw")

    def _fs_backdrop_ready(self, key, im):
        self._fs_bg_making.discard(key)
        made = self.__dict__.setdefault("_fs_backdrops", OrderedDict())
        made[key] = im
        while len(made) > BACKDROPS:
            made.popitem(last=False)
        if self.fs_on and key == self._fs_bg_want and key in made and self._fs_bg_photo is not None \
                and im.size == (self._fs_bg_photo.width(), self._fs_bg_photo.height()):
            self._fs_show_backdrop(key)

    def _fs_stop_fade(self):
        if self._fs_fade is not None:
            self.after_cancel(self._fs_fade)
            self._fs_fade = None

    def _fs_show_backdrop(self, key):
        if key == self._fs_bg_shown:
            return
        self._fs_stop_fade()
        was, self._fs_bg_shown = self._fs_bg_shown, key
        new, old, photo = self._fs_backdrops[key], self._fs_bg_pil, self._fs_bg_photo
        if was is None or not self._fs_motion():
            self._fs_bg_pil = new
            photo.paste(new)
            return
        W, H = new.size
        # Moonrise: opening a game spreads its art from the moon, going back gathers it there again
        spread = "moonrise" == was[1] == key[1] and was[2] != key[2] and was[3:] == key[3:]
        opening, start, length = key[2] == "game", time.perf_counter(), SPREAD if spread else FADE
        cx, cy = W // 2, round(440 * min(W / 1600, H / 900))
        near, far = round(380 * min(W / 1600, H / 900)), math.hypot(W / 2, max(cy, H - cy)) + 4

        def step():
            self._fs_fade = None
            t = min(1.0, (time.perf_counter() - start) / length)
            if t >= 1 or not self.fs_on:
                self._fs_bg_pil = new
                photo.paste(new)
                return
            if spread:
                e = t * t * (3 - 2 * t)
                r = near + (far - near) * (e if opening else 1 - e)
                self._fs_bg_pil = fs_art.iris(new if opening else old, old if opening else new, cx, cy, r)
            else:
                self._fs_bg_pil = Image.blend(old, new, t)
            photo.paste(self._fs_bg_pil)
            self._fs_fade = self.after(8, step)
        step()

    # ------------------------------------------------------------ drawing
    def _fs_draw_theme(self, theme, g, games):
        """The home screen or a game's page in a theme."""
        p = self._fs_px
        self._fs_page = theme.page
        self._fs_backdrop(theme, g, games)
        scene = theme.game(g, games) if self._fs_view == "game" else theme.home(g, games)
        self._fs_place(theme, sorted(scene.sprites, key=lambda s: s.z))
        self._fs_look_ahead(theme, g, games)
        top = self._fs_game_info(g, **scene.info) if scene.info else None
        if scene.dialog:
            self._fs_dialog(g, **{**scene.dialog, "bottom": scene.dialog["bottom"] or top}, facts=not scene.info)
        if scene.alert and not scene.info:
            self._fs_alerts(g, *scene.alert)
        filtered = self._fs_filter_text(games)
        if filtered and self._fs_view == "home":
            self._fs_text_pill(p(40), p(48), filtered, "w")
        self._fs_corner_clock(theme.W)

    def _fs_place(self, theme, sprites):
        """Draw the sprites, gliding those that were somewhere else a moment ago."""
        c, W = self._fs_c, theme.W
        if self._fs_glide is not None:
            self.after_cancel(self._fs_glide)
            self._fs_glide = None
        kind = (theme.key, theme.W, theme.H)
        before = self.__dict__.get("_fs_at", {}) if self._fs_scene_is == kind and self._fs_motion() else {}
        selected = self.__dict__.get("_fs_front")
        self._fs_scene_is, self._fs_on_screen = kind, []
        at, moving = {}, []
        for s in sprites:
            item = c.create_image(s.x, s.y, image=s.image[0])
            self._fs_on_screen.append((item, s))            # keeps the pictures alive, and finds what was tapped
            at[s.key] = (s.x, s.y)
            if s.game:
                c.tag_bind(item, "<Button-1>", self._fs_sprite_tap)
            x, y = before.get(s.key, (s.x, s.y))
            turning = s.frames if s.frames and len(s.frames) > 1 and selected != s.key and before else None
            if turning or (2 < math.hypot(x - s.x, y - s.y) < W * 0.6):
                moving.append((item, s, x, y, turning))
                at[s.key] = (x, y)
        self._fs_at = at
        self._fs_front = next((s.key for s in sprites if s.frames), None)
        if not moving:
            return
        start = time.perf_counter()

        def step():
            self._fs_glide = None
            t = min(1.0, (time.perf_counter() - start) / GLIDE)
            e = 1 - (1 - t) ** 3
            for item, s, x, y, turning in moving:
                at[s.key] = (x + (s.x - x) * e, y + (s.y - y) * e)
                c.coords(item, *at[s.key])
                if turning:
                    c.itemconfigure(item, image=turning[min(len(turning) - 1, int(t * len(turning)))][0])
            if t < 1 and self.fs_on:
                self._fs_glide = self.after(8, step)
        step()

    def _fs_sprite_tap(self, e):
        """A tap goes to the picture that's visible there: leaning ones have clear corners over their neighbours."""
        for item, s in reversed(self._fs_on_screen):
            if not s.game:
                continue
            photo, alpha = s.image
            cx, cy = self._fs_c.coords(item)
            x, y = int(e.x - cx + photo.width() / 2), int(e.y - cy + photo.height() / 2)
            if 0 <= x < photo.width() and 0 <= y < photo.height() \
                    and (alpha is None or alpha.getpixel((x, y)) > 200):
                self._fs_click_tile(s.game)
                return

    def _fs_shadow_text(self, x, y, text, font, fill=WHITE, **kw):
        o = max(1, self._fs_px(2))
        self._fs_c.create_text(x + o, y + o, text=text, font=font, fill=BLACK, **kw)
        return self._fs_c.create_text(x, y, text=text, font=font, fill=fill, **kw)

    def _fs_text_pill(self, x, y, text, anchor, size=18):
        """Text on a see-through dark pill; x is its left ("w"), middle ("center") or right ("e")."""
        c, p, f = self._fs_c, self._fs_px, self._fs_font(size, semi=True)
        w, h = f.measure(text) + p(36), p(42)
        left = x if anchor == "w" else x - w if anchor == "e" else x - w // 2
        self._fs_pill(left, y - h // 2, w, h)
        c.create_text(left + w // 2, y, text=text, fill=WHITE, font=f)
        return left

    def _fs_pill(self, x, y, w, h, r=None):
        im = self._fs_pic(("pill", w, h, r, FS["bg"]), lambda: fs_art.pill(w, h, r or h // 2, rgb(FS["bg"])))
        self._fs_c.create_image(x, y, image=im[0], anchor="nw")
        self._fs_on_screen.append((0, Sprite("pill", im, 0, 0)))

    def _fs_alerts(self, g, x, y, anchor):
        """On the home screen only what matters now: playing, or saves that need attention."""
        chips = self._fs_chips(g, urgent=True)
        f, p = self._fs_font(17, semi=True), self._fs_px
        if anchor == "center":
            x -= (sum(f.measure(t) + p(32) for t, _ in chips) + p(12) * max(0, len(chips) - 1)) // 2
        for text, color in chips:
            x = self._fs_chip(x, y, text, color) + p(12)

    def _fs_game_info(self, g, x, y, anchor, width, logo):
        """A game's page: its logo, playtime, status and actions, from y down (top) or ending at y (bottom)."""
        c, p = self._fs_c, self._fs_px
        x = int(x)
        st = self.stats_all.get(g, {})
        meta = (f"{fmt_play_long(st['seconds'])} played   ·   Last played {fmt_ago(st.get('last_played'))}"
                if st.get("seconds") else "Not played yet")
        chips, hint = self._fs_chips(g), self._fs_game_hint(g)
        actions = self._fs_actions(g)
        self._fs_btn = max(0, min(self._fs_btn, len(actions) - 1))
        f, bh, gap = self._fs_font(20, semi=True), p(64), p(14)
        rows, cur, used = [], [], 0
        for i, (text, _fn, ok) in enumerate(actions):
            w = f.measure(text) + p(52)
            if cur and used + w > width:
                rows.append(cur)
                cur, used = [], 0
            cur.append((i, text, ok, w))
            used += w + gap
        rows.append(cur)
        sprite = self._fs_logo_sprite(g, x, 0, *logo, "sw") if logo else None
        lh = sprite.image[0].height() + p(26) if sprite else 0
        total = lh + p(44) + (p(54) if chips else 0) + len(rows) * (bh + gap) + p(22)
        y = top = int(y - total if anchor == "bottom" else y)
        if sprite:
            c.create_image(x, y, image=sprite.image[0], anchor="nw")
            self._fs_on_screen.append((0, sprite))
            y += lh
        self._fs_shadow_text(x, y + p(14), meta, self._fs_font(21, semi=True), anchor="w")
        y += p(44)
        if chips:
            cx = x
            for text, color in chips:
                cx = self._fs_chip(cx, y + p(18), text, color) + p(12)
            y += p(54)
        for row in rows:
            bx = x
            for i, text, ok, w in row:
                on, tag = i == self._fs_btn, f"btn{i}"
                if on:
                    self._fs_rrect(bx - p(5), y - p(5), bx + w + p(5), y + bh + p(5), p(18), fill="",
                                   outline=FS["glow"], width=p(3), tags=tag)
                self._fs_rrect(bx, y, bx + w, y + bh, p(14), tags=tag, outline="",
                               fill=FS["focus"] if on else FS["action"])
                c.create_text(bx + w // 2, y + bh // 2, text=text, font=f, tags=tag,
                              fill=FS["focus_ink"] if on else WHITE if ok else FS["off"])
                c.tag_bind(tag, "<Button-1>", lambda e, i=i: self._fs_click_button(i))
                bx += w + gap
            y += bh + gap
        if hint:
            self._fs_shadow_text(x, y + p(10), hint, self._fs_font(16), fill=FS["sub"], anchor="w")

        return top

    def _fs_dialog(self, g, x, y, width, bottom, plate, facts):
        """The words in a visual novel's text box: who speaks (the game) and what it's about, from y to bottom.
        facts: with its playtime above that (a game's page shows it already)."""
        c, p, st = self._fs_c, self._fs_px, self.stats_all.get(g, {})
        f, h = self._fs_font(27, bold=True), p(58)
        name = _fit(self._fs_title(g), f, p(760))
        w = f.measure(name) + p(72)
        im = self._fs_pic(("plate", w, h), lambda: sakura_art.name_plate(w, h, self._fs_s))
        self._fs_on_screen.append((0, Sprite("plate", im, 0, 0)))
        px, py = plate
        c.create_image(px, py - h // 2, image=im[0], anchor="nw")
        c.create_text(px + w // 2, py, text=name, fill=WHITE, font=f)
        n = hearts(st.get("seconds", 0))
        love = "♥" * n + "♡" * (MAX_HEARTS - n)
        if facts:
            t = c.create_text(x, y, text=love, anchor="nw", fill=FS["glow"], font=self._fs_font(24))
            c.create_text(c.bbox(t)[2] + p(18), (c.bbox(t)[1] + c.bbox(t)[3]) // 2, anchor="w", fill=FS["sub"],
                          font=self._fs_font(18, semi=True),
                          text=f"{fmt_play_long(st['seconds'])} together   ·   Last played {fmt_ago(st.get('last_played'))}"
                          if st.get("seconds") else "Not played yet")
            y = c.bbox(t)[3] + p(6)
        else:
            c.create_text(x + width, bottom + p(14), text=love, anchor="e", fill=FS["glow"], font=self._fs_font(24))
        f = self._fs_font(21)
        info = self.game_info(g)
        words = (info.get("description") if info_format.found(info) else "") or (
            "“You came back! Shall we pick up where we left off?”" if st.get("seconds") else
            "“Nice to meet you! Shall we start our story today?”")
        lines = _lines(words, f, width, int((bottom - y) // f.metrics("linespace")))
        c.create_text(x, y, text="\n".join(lines), anchor="nw", fill=WHITE, font=f)

    # ------------------------------------------------------------ the corners
    def _fs_corner_clock(self, W):
        """The time, the battery and, if there's none, that there's no connection."""
        p = self._fs_px
        parts = [] if self.backend is not None else [self._backend_desc if len(self._backend_desc) < 50
                                                     else "Not connected"]
        bat = self._fs_battery()
        if bat:
            parts.append(("⚡ " if bat[1] else "") + f"{bat[0]}%")
        parts.append(time.strftime("%I:%M %p").lstrip("0"))
        self._fs_text_pill(W - p(40), p(48), "    ".join(parts), "e")

    def _fs_corner_hints(self, W, H):
        """The controller's buttons, and on the left what the app is doing."""
        c, p, f = self._fs_c, self._fs_px, self._fs_font(18)
        hints = self._fs_hints()
        glyph = lambda b: p(42) if b in ("lb", "rb") else p(30)  # noqa: E731
        w = sum(f.measure(t) + p(10) + sum(glyph(b) + p(6) for b in bs.split()) for bs, t in hints) \
            + p(24) * (len(hints) - 1) + p(44)
        y = H - p(52)
        self._fs_pill(W - p(40) - w, y - p(24), w, p(48))
        x = W - p(40) - p(22)
        for bs, text in reversed(hints):
            x = c.bbox(c.create_text(x, y, text=text, anchor="e", fill=WHITE, font=f))[0] - p(10)
            for b in reversed(bs.split()):
                x = self._fs_glyph(x, y, b) - p(6)
            x -= p(18)
        status = self.status.cget("text")
        if self.busy or (status and status != "Ready"):
            status = status if len(status) < 70 else status[:68] + "…"
            self._fs_text_pill(p(40), p(48) if not self._fs_filter_text(self._fs_games()) else p(100),
                               ("⟳  " if self.busy else "") + status, "w", 16)

    def _fs_draw_picking(self, W):
        """The bar at the top while choosing a theme."""
        c, p, key = self._fs_c, self._fs_px, self.fs_theme_key()
        w, h, y = p(760), p(92), p(24)
        self._fs_rrect(W // 2 - w // 2, y, W // 2 + w // 2, y + h, p(24), fill=FS["panel"], outline=FS["edge"],
                       tags="picking")
        n = list(NAMES).index(key) + 1
        c.create_text(W // 2, y + p(32), text=f"◀     {NAMES[key]}     ▶", fill=WHITE, font=self._fs_font(26, bold=True),
                      tags="picking")
        c.create_text(W // 2, y + p(66), text=f"{ABOUT[key]}   ·   {n} of {len(NAMES)}", fill=FS["sub"],
                      font=self._fs_font(16), tags="picking")
        c.tag_bind("picking", "<Button-1>", lambda e: self._fs_input(       # tap a side to flip, the middle to take it
            "left" if e.x < W // 2 - w // 6 else "right" if e.x > W // 2 + w // 6 else "a"))


def _fit(text, font, width) -> str:
    """text, cut with … if it's wider than that."""
    return text if font.measure(text) <= width else _more(text, font, width)


def _lines(text, font, width, room) -> list:
    """text in at most `room` lines of that width, the last one ending in … if there was more. Breaks between
    words, and inside one that's too long (Japanese has no spaces)."""
    out, cur = [], ""
    words = " ".join(text.split()).split(" ")
    while words and len(out) < room:
        word = words[0]
        if font.measure(f"{cur} {word}" if cur else word) <= width:
            cur = f"{cur} {word}" if cur else word
            words.pop(0)
        elif cur:
            out.append(cur)
            cur = ""
        else:
            n = next((i for i in range(1, len(word)) if font.measure(word[:i + 1]) > width), len(word))
            out.append(word[:n])
            words[0] = word[n:]
    if cur and len(out) < room:
        return out + [cur]
    if out and (words or cur):
        out[-1] = _more(out[-1], font, width)
    return out


def _more(line, font, width) -> str:
    while line and font.measure(line + "…") > width:
        line = line[:-1]
    return line.rstrip(" ,.;:") + "…"


class _Stale(Exception):
    """The screen changed while pictures were being made for it."""


class _Size:
    """Stands in for a PhotoImage, which only the main thread can make."""

    def __init__(self, im):
        self._size = im.size

    def width(self):
        return self._size[0]

    def height(self):
        return self._size[1]


class _Ahead(FsThemesMixin):
    """The app as a theme sees it, for laying out a screen in a background thread: the pictures are only made and
    kept in app._fs_ready, for _fs_pic() to pick up."""

    def __init__(self, app, wanted):
        self._app, self._wanted, self._fs_start = app, wanted, app._fs_start

    def __getattr__(self, name):
        return getattr(self._app, name)

    def _fs_pic(self, key, make):
        if not self._wanted():
            raise _Stale
        ready = self._app.__dict__.setdefault("_fs_ready", {})
        shown = self._app.__dict__.get("_fs_pics", {}).get(key)
        if shown:
            return shown[0]
        im = ready.get(key)
        if im is None:
            im = make()
            while len(ready) >= 40:             # never used: the user went another way
                try:
                    del ready[next(iter(ready))]
                except (StopIteration, RuntimeError, KeyError):
                    break
            ready[key] = im
        return _Size(im), None
