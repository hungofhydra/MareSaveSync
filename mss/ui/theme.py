"""Look and feel: colours, fonts and sizes.

The whole app reads its colours from T (desktop) and FS (fullscreen mode) when it draws, and use() fills them in for
one of the LOOKS:
  classic   silver window chrome on a teal desktop, navy→blue title bars, a starry night banner
  sakura    the same windows in pink: cherry blossoms, hearts, plum text (pictures: sakura_art.py)
  novel     not those windows at all: the title screen of a visual novel (novel.py), with round, drawn buttons and
            fields (novel_kit.py) and its own fonts
App.set_look() switches while the app is running. A new look needs every key the classic one has.
"""
from __future__ import annotations

import sys
from importlib.util import find_spec

from ..paths import ASSETS

WIN = sys.platform == "win32"

LOOKS = {"classic": "Classic", "sakura": "Sakura", "novel": "Visual novel"}
LOOK_ABOUT = {"classic": "Silver windows and a starry night",
              "sakura": "Pink, with cherry blossoms and hearts",
              "novel": "The title screen of a visual novel, all in pink"}
DEFAULT_LOOK = "classic"

_DESKTOP = {
    "classic": dict(
        desk="#2b8383", face="#c0c0c0", hi="#ffffff", shadow="#808080", dark="#000000",
        t1="#0b0b86", t2="#3a6fd8", t1i="#7b7b7b", t2i="#b4b4b4", navy="#0a0a80", ink="#000000",
        field="#ffffff", muted="#4a4a4a", danger="#8b1a2b", moon="#fff4c4",
        trough="#d8d8d8", scroll="#dcdcdc", hover="#d0d0d0",
        main="#c0c0c0", main_ink="#000000", main_off="#808080",         # the main button of a window
        grid="#14124e", grid_ink="#ffffff", grid_dim="#9d9dd0", grid_sel="#c9bdf0", grid_add="#8f86d8",
        grid_add_ink="#c9bdf0", ring="",                                # the covers; ring: around the selected one
        mark="#ffe27a",                                                 # around the image picked in Game info & artwork
        banner1="#0d0b70", banner2="#2f64d6", banner_ink="#e6ebff", hero_sub="#c9cdf2", hero_bar="#080828",
        outline="#060634",                                              # behind a game's name on the drawn art
        shade="#06081e",                                                # what fullscreen art is darkened with
        bar="#3a6fd8", bar_hover="#0a0a80"),
    "sakura": dict(
        desk="#f7a8c8", face="#ffe3ee", hi="#ffffff", shadow="#c98aa8", dark="#8a3560",
        t1="#b8276c", t2="#f48bb8", t1i="#b58a9d", t2i="#e3c4d2", navy="#c2307a", ink="#4a1230",
        field="#fffafc", muted="#85405f", danger="#a80f3c", moon="#fff4c4",
        trough="#fbcfe0", scroll="#fbcfe0", hover="#ffd0e2",
        main="#cf3580", main_ink="#ffffff", main_off="#f3b3d0",
        grid="#ffeef5", grid_ink="#4a1230", grid_dim="#94577a", grid_sel="#ffb8d5", grid_add="#e0649c",
        grid_add_ink="#b8276c", ring="#e0418c", mark="#d12a78",
        banner1="#a3246a", banner2="#e0629f", banner_ink="#ffffff", hero_sub="#ffd3e6", hero_bar="#4a1034",
        outline="#6b1746", shade="#250a1b",
        bar="#cf3580", bar_hover="#8a1f55"),
    "novel": dict(
        desk="#fff6fa", face="#fff6fa", hi="#ffffff", shadow="#d9a3bc", dark="#8c1d55",
        t1="#c62f74", t2="#e0508e", t1i="#d9a3bc", t2i="#f3c3d7", navy="#c62f74", ink="#5a2442",
        field="#ffffff", muted="#8a4a6b", danger="#a8123f", moon="#fff4c4",
        trough="#fbdce9", scroll="#ffffff", hover="#ffe3ee",
        main="#c62f74", main_ink="#ffffff", main_off="#fbe6ef",
        grid="#fff6fa", grid_ink="#5a2442", grid_dim="#94577a", grid_sel="#ffd3e4", grid_add="#e0649c",
        grid_add_ink="#a02463", ring="#e0508e", mark="#d12a78",
        banner1="#a3246a", banner2="#e0629f", banner_ink="#ffffff", hero_sub="#ffd3e6", hero_bar="#4a1034",
        outline="#6b1746", shade="#250a1b",
        bar="#e0508e", bar_hover="#8c1d55"),
}
_FULLSCREEN = {
    "classic": dict(
        bg="#06081e", panel="#0c1030", card="#151a3c", line="#2e3670", button="#232a55", ink="#ffffff",
        sub="#c3c9ee", dim="#8088bf", focus="#ffffff", focus_ink="#0a0d26", glow="#7fb2ff",
        green="#2f9e4f", amber="#b98010", red="#c8443a", blue="#2f6fd6",
        action="#1b2148", off="#8f97c9", edge="#4a55a0", scrim="#020310"),
    "sakura": dict(
        bg="#250a1b", panel="#3a1029", card="#4b1736", line="#93406f", button="#6d2850", ink="#ffffff",
        sub="#ffd3e6", dim="#dd9fbf", focus="#ffc2dc", focus_ink="#3f0d29", glow="#ff7fb8",
        green="#23844a", amber="#a06a08", red="#c42f45", blue="#5a63d6",
        action="#5e1f45", off="#cf95b3", edge="#e0649c", scrim="#16040e"),
}

_FULLSCREEN["novel"] = dict(_FULLSCREEN["sakura"])

T = dict(_DESKTOP[DEFAULT_LOOK])
C = dict(panel2=T["face"], fg=T["ink"], sel=T["navy"])          # used by context menus
FS = dict(_FULLSCREEN[DEFAULT_LOOK])
_now = DEFAULT_LOOK


def use(look) -> str:
    """Fill T, C and FS with a look's colours. Returns the look used (the default one if there's no such look)."""
    global _now
    _now = look if look in LOOKS else DEFAULT_LOOK
    if _now == "novel" and find_spec("PIL") is None:        # all of it is drawn with Pillow
        _now = DEFAULT_LOOK
    T.update(_DESKTOP[_now])
    C.update(panel2=T["face"], fg=T["ink"], sel=T["navy"])
    use_fs(_now)
    if _now == "novel":
        _load_fonts()
    family, size, mono = _FONTS["novel" if _now == "novel" else "classic"]
    UI[:] = [family, size]                          # changed in place: every module has these lists
    UIB[:] = ["Zen Maru Gothic" if _now == "novel" and WIN else family, size, "bold"]
    SMALL[:] = [family, size - 1]
    MONO[:] = mono
    return _now


def use_fs(look):
    """Fullscreen mode's colours only: a theme there can bring its own."""
    FS.update(_FULLSCREEN[look])


def look() -> str:
    return _now


def pink() -> bool:
    """The looks with cherry blossoms, hearts and the pink icon."""
    return _now != "classic"


def novel() -> bool:
    return _now == "novel"


def _load_fonts():
    """The fonts in assets/novel, for this program only. Without them Windows' own are used."""
    global _fonts_loaded
    if WIN and not _fonts_loaded:
        import ctypes
        for f in (ASSETS / "novel").glob("*.ttf"):
            ctypes.windll.gdi32.AddFontResourceExW(str(f), 0x10, 0)
        _fonts_loaded = True


def rgb(color: str) -> tuple:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


_FONTS = {"classic": ("Tahoma", 9, ["Lucida Console", 9]) if WIN else ("Helvetica", 10, ["Courier", 10]),
          "novel": ("Zen Maru Gothic Medium", 10, ["Consolas", 10]) if WIN else ("Helvetica", 10, ["Courier", 10])}
_fonts_loaded = False
SERIF = "Kaisei Decol"                          # the novel look's titles
UI = [_FONTS["classic"][0], _FONTS["classic"][1]]
UIB = [*UI, "bold"]
SMALL = [UI[0], UI[1] - 1]
MONO = list(_FONTS["classic"][2])
TILE_W, TILE_H = 150, 225
HERO_MIN, HERO_MAX, HERO_BAR = 190, 420, 62      # the selected game's art, and the bar at its bottom
LIBRARY_MIN = 322                                # height for one whole row of covers
