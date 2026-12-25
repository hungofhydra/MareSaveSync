"""The Visual novel look's window: a title screen (the menu, your games, and a text box about the chosen one), a page with
the whole library, and a page with a game's save data.

The window is one canvas (self.scene) with a picture as large as it, which the text, the buttons and the panels are put
on. The methods here come before those of the other mixins and pass on to them in the other looks.
"""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont

from .. import APP_TITLE
from ..core import mine
from ..core.playtime import MAX_HEARTS, fmt_ago, fmt_play_short, hearts
from . import frameless, theme
from .mine import CHIP
from .theme import SERIF, TILE_H, TILE_W, UI, T
from .widgets import Btn, load_photo, menu

try:
    from PIL import Image, ImageTk
    from . import novel_art, novel_kit, sakura_art, theme_art
    from .fs_themes import _fit, _lines
except Exception:                       # Pillow missing: theme.use() gives the classic look then
    Image = None

FOOT = "#4a1636"
CHIPS = {"#1d7a2e": ("#dff3e4", "#1c5c35"), "#1f4fbf": ("#dfe9ff", "#25408f"), "#8a5a00": ("#ffeccb", "#734600"),
         "#b3261e": ("#c4203f", "#ffffff")}             # a save state's colour elsewhere -> its label here
PLAIN_CHIP = ("#f1e3ea", "#5a2442")
DOTS = {"conflict": (196, 32, 63), "cloud_newer": (74, 118, 224), "changes": (236, 160, 40)}


class NovelMixin:
    """Part of App (see ui/app.py)."""

    page = "home"                       # "home", "library" or "details"
    _back_to = "home"                   # where the save data page goes back to
    _heroine = None                     # your own picture for the title screen
    _shelf_at = 0                       # the first game on the title screen's shelf
    _scene_key = _scene_pil = None

    # ------------------------------------------------------------ building it
    def _build_novel(self):
        self._px = self.winfo_fpixels("1i") / 96
        self._scene_key = self._scene_pil = self._sheet = None
        self._pics: dict = {}
        self._windows: dict = {}            # widget -> (its canvas item, where it is or None)
        self._fonts = {k: tkfont.Font(self, font=[fam, -self._s(size), *w]) for k, (fam, size, *w) in dict(
            brand=(SERIF, 36, "bold"), brand2=(SERIF, 18, "bold"), menu=(SERIF, 21, "bold"), plate=(SERIF, 24, "bold"),
            title=(SERIF, 30, "bold"), story=(UI[0], 19), text=(UI[0], 15), small=(UI[0], 13), chip=("Zen Maru Gothic", 13, "bold"),
            tile=("Zen Maru Gothic", 14, "bold")).items()}
        self.page = "home"
        self._build_foot()
        c = self.scene = self.main_area = self.hero_c = tk.Canvas(self, highlightthickness=0, bd=0, bg="#ffeef5", width=400,
                                                                  height=300)
        c.pack(fill="both", expand=True)
        c.bind("<Configure>", lambda e: self._debounce("scene", 40, self._paint))
        c.bind("<Button-1>", self._scene_press)
        c.bind("<Double-Button-1>", self._scene_double)
        c.bind("<Button-3>", lambda e: self._options_menu() if self.game and self.page == "home" else None)
        c.bind("<MouseWheel>", lambda e: self._shelf_turn(-1 if e.delta > 0 else 1))
        c.bind("<Left>", lambda e: self._shelf_step(-1))
        c.bind("<Right>", lambda e: self._shelf_step(1))

        self.play_btn = Btn(c, "Start", self.play_current, kind="default", size="big")
        self.page_btn = Btn(c, "Save data", lambda: self.show_details(self.game))
        self.opt_btn = Btn(c, "Options", self._options_menu)
        self.strip_btn = Btn(c, "Check again", lambda: self._strip_do())
        self.back_btn = Btn(c, "◀", lambda: self._go(self._back_to if self.page == "details" else "home"))
        self.home_add = Btn(c, "＋  Add game", self.new_game)
        self.home_full = Btn(c, "⛶", self.enter_fullscreen)
        self.home_more = Btn(c, "⋯", self._more_menu)
        self._scene_btns = (self.play_btn, self.page_btn, self.opt_btn, self.strip_btn, self.back_btn, self.home_add,
                            self.home_full, self.home_more)

        self.lib_view = novel_kit.Panel(c, fill=T["face"], padx=12, pady=12, r=18)
        bar = tk.Frame(self.lib_view, bg=T["face"])
        bar.pack(fill="x", pady=(0, 6))
        self._build_library_bar(bar)
        self._build_library(self.lib_view).pack(fill="both", expand=True)
        self.det_view = novel_kit.Panel(c, fill=T["face"], padx=14, pady=12, r=18)
        self._build_details(self.det_view).pack(fill="both", expand=True)
        for ev in ("<Map>", "<Configure>"):
            self.bind(ev, self._keep_frameless, add="+")
        self._keep_frameless()
        self._render_strip()
        self._update_controls()

    def _build_foot(self):
        """The line at the bottom: what the app is doing, where the saves go, and the time."""
        f = tk.Frame(self, bg=FOOT, height=self._s(36))
        f.pack(side="bottom", fill="x")
        f.pack_propagate(False)
        lb = lambda text="", fg="#ffd9e8": tk.Label(f, text=text, bg=FOOT, fg=fg, font=UI, anchor="w")  # noqa: E731
        self.status = lb("Ready", "#ffffff")
        self.status.pack(side="left", padx=(16, 10))
        self.count_lbl = lb()
        self.count_lbl.pack(side="left", padx=10)
        self.task_game = lb(fg="#ffffff")
        self.clock = lb()
        self.clock.pack(side="right", padx=(10, 16))
        self.settings_btn = tk.Frame(f, bg=FOOT, width=1)       # what the two buttons below are put next to
        self.settings_btn.pack(side="right")
        self.backend_lbl = lb("Not connected")
        self.backend_lbl.configure(width=1)                     # a long folder name is cut, not the buttons
        self.backend_lbl.pack(side="left", fill="x", expand=True, padx=10)
        self.signin_btn = Btn(f, "Sign in with Google", lambda: self.connect(interactive=True), kind="default", size="small")
        self.update_btn = Btn(f, "Update", self.install_update, kind="default", size="small")
        self._tick()

    def _s(self, n) -> int:
        return round(n * self._px)

    def _keep_frameless(self, _e=None):
        if theme.novel() and not self.fs_on:
            frameless.extend(self)

    def _load_heroine(self):
        """The mascot image of the settings stands on the title screen in this look."""
        s = self.settings.data
        p = s.get("mascot_path")
        self._heroine = p if p and Path(p).is_file() else None
        icon = None
        if self._heroine and s.get("mascot_icon"):
            try:
                icon = self._mascot_icon = load_photo(p, square=64)
            except Exception as ex:
                self.log(f"Could not load mascot image: {ex}")
        self._apply_window_icon(icon)
        self._soon()

    # ------------------------------------------------------------ going around
    def _go(self, page):
        self.page = page
        self.details_open = page == "details"
        self.scene.focus_set()
        if page == "library":
            self._layout_grid()
        self._paint()
        if page == "library":
            self.after_idle(lambda: self.search_box.focus_set() if theme.novel() and self.page == "library" else None)

    def _open_details(self):
        if not theme.novel():
            return super()._open_details()
        if self.page != "details":
            self._back_to = self.page
        self._go("details")

    def show_library(self):
        if not theme.novel():
            return super().show_library()
        if self.page == "details":
            self._go(self._back_to)

    def _toggle_details(self):
        if not theme.novel():
            return super()._toggle_details()
        self._go(self._back_to) if self.page == "details" else self.show_details(self.game)

    def _size_hero(self):
        self._soon() if theme.novel() else super()._size_hero()

    def _draw_hero(self):
        self._soon() if theme.novel() else super()._draw_hero()

    def _render_strip(self):
        self._soon() if theme.novel() else super()._render_strip()

    def _soon(self):
        self._debounce("scene", 15, self._paint)

    def _render_header(self):
        super()._render_header()
        if theme.novel() and self.game:
            played = self.stats_all.get(self.game, {}).get("seconds")
            self.play_btn.configure(text="Playing…" if self.game in self.sessions else "▶  Continue" if played else "▶  Start")
            self._soon()

    def _render_sides(self):
        super()._render_sides()
        if theme.novel():               # an arrow between the two, not a coloured box
            self.side_mark.configure(fg=self.side_mark.cget("bg"), bg=T["face"])

    def _open_game(self, name):
        self._shelf_follow = True
        super()._open_game(name)

    def _apply_filter(self, *a, **kw):
        super()._apply_filter(*a, **kw)
        if theme.novel():
            self._soon()

    def _update_novel(self):
        """After App._update_controls()."""
        if theme.novel():
            self.home_add.state(["!disabled"] if self.backend is not None and not self.busy else ["disabled"])

    def _shelf_games(self):
        """Every game, the ones played last first."""
        return self.recent_games(len(self.all_games))

    def _shelf_turn(self, by):
        if self.page == "home":
            self._shelf_at = max(0, self._shelf_at + by)
            self._paint()

    def _shelf_step(self, by):
        games = self._shelf_games()
        if self.page == "home" and self.game in games:
            self._pick(games[max(0, min(len(games) - 1, games.index(self.game) + by))])

    def _pick(self, g):
        self.scene.focus_set()
        self.select_game(g)
        self._soon()

    def _continue(self):
        """The menu's first line: go on with the game chosen in the text box."""
        self.play_current() if self.game and not self.busy else self.new_game() if not self.all_games else None

    def _more_menu(self):
        m = menu(self)
        m.add_command(label="Refresh library", command=self.reload_games)
        m.add_command(label="Open backups folder", command=self.open_backups)
        m.add_command(label="Fullscreen mode   F11", command=self.enter_fullscreen)
        m.add_separator()
        m.add_command(label="Log…", command=self.open_log)
        m.add_command(label="Check for updates…", command=self.check_updates_now)
        m.add_command(label=f"About {APP_TITLE}", command=self.about)
        m.add_separator()
        m.add_command(label="Exit", command=self.destroy)
        b = self.home_more
        m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    # ------------------------------------------------------------ the window itself
    def _scene_press(self, e):
        self.scene.focus_set()
        if self.scene.find_withtag("current") and "hot" in self.scene.gettags("current"):
            return
        if e.y < 5 and self.state() != "zoomed":
            frameless.drag(self, frameless.TOP)
        elif e.y < self._s(52):
            frameless.drag(self)

    def _scene_double(self, e):
        if e.y < self._s(52) and "hot" not in self.scene.gettags("current"):
            self._maximize()

    def _maximize(self):
        self.state("normal" if self.state() == "zoomed" else "zoomed")

    def _draw_window_buttons(self, w):
        c, s = self.scene, self._s
        dark = self.page != "home"
        ink = "#a02463" if dark else "#ffffff"
        if not dark:                            # they have to be seen on any banner
            self._put("winback", w - s(8), s(8), novel_kit.shape(s(116), s(34), s(17), (74, 22, 54, 130)), "ne")
        for i, (name, do) in enumerate((("close", self.destroy), ("max", self._maximize), ("min", self.minimize))):
            x, y, r, tag = w - s(27) - i * s(38), s(25), s(5), f"win_{name}"
            self._put(tag + "_on", x, y, novel_kit.shape(s(34), s(28), s(14), (224, 80, 142)), "center", (tag, tag + "_on", "hot"))
            c.itemconfigure(tag + "_on", state="hidden")
            c.create_rectangle(x - s(19), y - s(17), x + s(19), y + s(17), fill="", outline="", tags=(tag, "hot"))
            line = dict(fill=ink, width=2, capstyle="round", tags=(tag, tag + "_line", "hot"), state="normal")
            if name == "close":
                c.create_line(x - r, y - r, x + r, y + r, **line)
                c.create_line(x - r, y + r, x + r, y - r, **line)
            elif name == "min":
                c.create_line(x - r, y + r - 1, x + r, y + r - 1, **line)
            else:
                c.create_line(x - r, y - r, x + r, y - r, x + r, y + r, x - r, y + r, x - r, y - r, **line)

            def over(on, tag=tag):
                c.itemconfigure(tag + "_on", state="disabled" if on else "hidden")
                c.itemconfigure(tag + "_line", fill="#ffffff" if on else ink)
            c.tag_bind(tag, "<Enter>", lambda e, over=over: over(True))
            c.tag_bind(tag, "<Leave>", lambda e, over=over: over(False))
            c.tag_bind(tag, "<ButtonRelease-1>", lambda e, do=do: self.after_idle(do))

    # ------------------------------------------------------------ drawing
    def _put(self, name, x, y, im, anchor="nw", tags=()):
        """A Pillow picture on the scene. It's kept under `name` until another one takes its place."""
        self._pics[name] = ph = ImageTk.PhotoImage(im, master=self)
        self.scene.create_image(x, y, image=ph, anchor=anchor, tags=tags)
        return ph

    def _place_btn(self, b, x, y, anchor="nw"):
        """A button on the scene, with the scene behind its corners."""
        w, h = b.natural()
        x -= {"w": 0, "nw": 0, "e": w, "ne": w}[anchor]
        y -= h // 2 if anchor in ("w", "e") else 0
        b.set_behind(self._sheet.crop((x, y, x + w, y + h)))
        self._window(b, x, y, w, h)
        return w

    def _window(self, widget, x, y, w, h):
        """Put a widget on the scene. It stays there between paintings: taking it off and back on would make it draw
        itself again each time."""
        self._placed.add(widget)
        spot = (x, y, w, h)
        item, was = self._windows.get(widget, (None, None))
        if item is None:
            item = self.scene.create_window(x, y, window=widget, anchor="nw", width=w, height=h)
        elif was != spot:
            self.scene.coords(item, x, y)
            self.scene.itemconfigure(item, width=w, height=h, state="normal")
        self._windows[widget] = item, spot

    def _place_panel(self, p, x, y, w, h):
        p.set_behind(self._sheet.crop((x, y, x + w, y + h)))
        self._window(p, x, y, w, h)

    def _paint(self):
        if not theme.novel():
            return
        c = self.scene
        w, h = c.winfo_width(), c.winfo_height()
        if w < 200 or h < 200:
            return
        kept = {item for item, _spot in self._windows.values()}
        c.delete(*[i for i in c.find_all() if i not in kept])
        self._placed = set()
        self._measure(w, h)
        self._make_sheet(w, h)
        self._put("sheet", 0, 0, self._sheet) if self._sheet_new else c.create_image(0, 0, image=self._pics["sheet"], anchor="nw")
        {"home": self._paint_home, "library": self._paint_library, "details": self._paint_details}[self.page](w, h)
        self._draw_window_buttons(w)
        for widget, (item, spot) in self._windows.items():
            if widget not in self._placed and spot:
                c.itemconfigure(item, state="hidden")
                self._windows[widget] = item, None

    def _measure(self, w, h):
        """Where the text box is: (left, top, right, bottom)."""
        s = self._s
        if self.page == "home":
            high = min(s(264), max(s(212), int(h * 0.305)))
            self._box = s(30), h - s(20) - high, w - s(30), h - s(20)
        elif self.page == "library":
            self._box = s(24), h - s(16) - s(92), w - s(24), h - s(16)
        else:
            self._box = None

    def _make_sheet(self, w, h):
        """The picture everything lies on: the scene, the menu's panel and the text box."""
        g = self.game
        art = self.art_info(g) if g else {}
        hero, logo = self._art_file(art.get("hero")), self._art_file(art.get("logo"))
        floor = self._box[1] if self.page == "home" else int(h * 0.66)
        key = (w, h, floor, str(hero), str(logo), self._heroine)
        self._sheet_new = (key, self.page) != self._scene_key
        if not self._sheet_new:
            return
        if self._scene_key is None or self._scene_key[0] != key:
            self._scene_pil = novel_art.scene(w, h, floor, hero, self._heroine, logo)
        self._scene_key = key, self.page
        img = self._scene_pil.copy() if self.page == "home" else novel_art.pale(self._scene_pil)
        if self.page == "home":
            novel_art.side(img, self._s(310), self._box[1] - self._s(14))
        if self._box:
            x1, y1, x2, y2 = self._box
            box = novel_kit.text_box(x2 - x1, y2 - y1)
            img.paste(box, (x1, y1), box)
        self._sheet = img

    def _text(self, x, y, text, font, fill, anchor="w", tags=()):
        return self.scene.create_text(x, y, text=text, font=self._fonts[font], fill=fill, anchor=anchor, tags=tags)

    def _hearts(self, x, y, secs, size=20, on=(255, 156, 200), off=(141, 82, 115)):
        size = self._s(size)
        for i in range(MAX_HEARTS):
            color = on if i < hearts(secs) else off
            name = f"heart{color}{size}"
            if name not in self._pics:
                self._pics[name] = ImageTk.PhotoImage(sakura_art.heart(size, color), master=self)
            self.scene.create_image(x + i * (size + 2), y, image=self._pics[name], anchor="w")
        return x + MAX_HEARTS * (size + 2)

    def _label_chip(self, x, y, text, fill, ink, font="chip", canvas=None, anchor="w", tags=()):
        """A small round label. Returns its right edge."""
        c = canvas or self.scene
        w, h = self._fonts[font].measure(text) + self._s(20), self._fonts[font].metrics("linespace") + self._s(5)
        name = ("chip", w, h, fill)
        if name not in self._pics:
            self._pics[name] = ImageTk.PhotoImage(novel_kit.shape(w, h, h / 2, theme.rgb(fill)), master=self)
        x = x - w if anchor.endswith("e") else x
        y = y - h // 2 if anchor in ("w", "e") else y
        c.create_image(x, y, image=self._pics[name], anchor="nw", tags=tags)
        c.create_text(x + w / 2, y + h / 2, text=text, font=self._fonts[font], fill=ink, tags=tags)
        return x + w

    def _played_text(self, g):
        st = self.stats_all.get(g, {})
        secs = st.get("seconds", 0)
        if not secs:
            return "A new story"
        n, unit = fmt_play_short(secs)[:-1], fmt_play_short(secs)[-1]
        ago = f", last played {fmt_ago(st['last_played'])}" if st.get("last_played") else ""
        return f"{n} {'min' if unit == 'm' else 'h'} together{ago}"

    def _next_step(self):
        """The state of the saves; the button for what to do about it is set up too. (label's colours, name, in words,
        whether something should be done)"""
        mark, name, text, act = self._save_state()
        self._strip_do = act[1] if act else (lambda: None)
        self.strip_btn.configure(text=act[0] if act else "Check again")
        self.strip_btn.state(["!disabled"] if act and self.backend is not None and not self.busy else ["disabled"])
        return (*CHIPS.get(mark, PLAIN_CHIP), name, text, bool(act) and act[0] != "Check again")

    # ------------------------------------------------------------ the title screen
    def _paint_home(self, w, h):
        c, s, f = self.scene, self._s, self._fonts
        x1, y1, x2, y2 = self._box
        room = y1 - s(14)                                       # the menu's panel ends there
        tight = room < s(500)
        top = s(26) if tight else s(38)
        c.create_text(s(34), top, text="Mare\nSave Sync", font=f["title" if tight else "brand"], fill="#b32a6b", anchor="nw")
        y = top + f["title" if tight else "brand"].metrics("linespace") * 2 + s(4)
        self._text(s(34), y, "Okaeri! Your saves are waiting.", "small", "#8a4a6b", "nw")
        y += s(30 if tight else 42)
        foot = room - s(26)
        lines = (("Continue", self._continue), ("Library", lambda: self._go("library")),
                 ("Save data", lambda: self.show_details(self.game) if self.game else None),
                 ("Memories", self.open_stats), ("Config", self.open_settings))
        step = min(s(52), (foot - s(44) - y) // len(lines))
        for i, (name, do) in enumerate(lines):
            self._menu_line(i, name, do, y + i * step, step)
        x = s(34)
        for b in (self.home_add, self.home_full, self.home_more):
            x += self._place_btn(b, x, foot - s(18), "w") + s(8)

        g = self.game
        self._paint_shelf(s(346), y1 - s(40), int(w * (0.70 if not self._has_banner() or self._heroine else 0.95)))
        plate = _fit(g or "Welcome", f["plate"], w - s(260))
        pw = f["plate"].measure(plate) + s(68)
        self._put("plate", x1 + s(34), y1 - s(26), novel_kit.shape(pw, s(52), s(26), (198, 47, 116), (255, 255, 255), 2.5,
                                                                   (224, 96, 154)))
        c.create_text(x1 + s(34) + pw / 2, y1, text=plate, font=f["plate"], fill="#ffffff")
        left, right, y = x1 + s(40), x2 - s(36), y1 + s(52)
        by = y2 - s(48)                                         # the row of buttons
        if not g:
            for i, line in enumerate(("Your library is empty.", "Add your first game, and its saves will follow you to every PC.")):
                self._text(left, y + i * s(32), line, "story", "#ffffff")
            return
        back, ink, name, text, todo = self._next_step()
        secs = self.stats_all.get(g, {}).get("seconds", 0)
        x = self._hearts(left, y, secs) + s(12)
        played = self._text(x, y, self._played_text(g), "text", "#ffffff")
        self._label_chip(c.bbox(played)[2] + s(16), y, name, back, ink)
        words = self.game_info(g).get("description") or ("The story continues where you left off." if secs
                                                         else "Your story hasn't started yet.")
        lh = s(30)
        y += s(38)
        rows = max(1, int((by - s(26) - y + lh * 0.45) // lh))
        for i, line in enumerate(_lines(words, f["story"], min(right - left, s(980)), min(3, rows))):
            self._text(left, y + i * lh, line, "story", "#ffffff")
        x = right
        for b in (self.play_btn, self.page_btn, self.opt_btn, *([self.strip_btn] if todo else [])):
            x -= self._place_btn(b, x, by, "e") + s(12)
        for i, line in enumerate(_lines(text, f["small"], x - left - s(10), 2) if todo else []):
            self._text(left, by + (i - 0.5) * s(19), line, "small", "#ffc9dd")

    def _has_banner(self):
        return bool(self.game and self._art_file(self.art_info(self.game).get("hero")))

    def _menu_line(self, i, name, do, y, high):
        """A line of the menu. The first one is lit until the mouse is on another."""
        c, s, tag = self.scene, self._s, f"menu{i}"
        bar = ("menubar", high)
        if bar not in self._pics:
            self._pics[bar] = ImageTk.PhotoImage(novel_art.menu_bar(s(290), high), master=self)
        c.create_rectangle(0, y, s(300), y + high, fill="", outline="", tags=(tag, "hot"))
        c.create_image(0, y, image=self._pics[bar], anchor="nw", tags=(tag, tag + "_bar", "hot"))
        self._text(s(34), y + high // 2, name, "menu", "#5a2442", tags=(tag, tag + "_text", "hot"))

        def light(which):
            for k in range(5):
                c.itemconfigure(f"menu{k}_bar", state="normal" if k == which else "hidden")
                c.itemconfigure(f"menu{k}_text", fill="#ffffff" if k == which else "#5a2442")
        c.tag_bind(tag, "<Enter>", lambda e: (light(i), c.configure(cursor="hand2")))
        c.tag_bind(tag, "<Leave>", lambda e: (light(0), c.configure(cursor="")))
        c.tag_bind(tag, "<ButtonRelease-1>", lambda e: self.after_idle(do) and None)
        if i == 4:
            light(0)

    _shelf_follow = True                # keep the chosen game in sight

    def _paint_shelf(self, x, bottom, right):
        """Your games over the text box, the chosen one larger."""
        c, s, games = self.scene, self._s, self._shelf_games()
        if not games:
            return
        tw, big, gap = s(76), s(104), s(14)
        fits = max(1, (right - x - big - s(60)) // (tw + gap) + 1)
        if self._shelf_follow and self.game in games:
            i = games.index(self.game)
            self._shelf_at = min(max(self._shelf_at, i - fits + 1), i)
            self._shelf_follow = False
        self._shelf_at = max(0, min(self._shelf_at, len(games) - fits))
        if self._shelf_at:
            self._shelf_arrow(x - s(20), bottom - s(57), "◀", -1)
        for i, g in enumerate(games[self._shelf_at:self._shelf_at + fits]):
            sel, tag = g == self.game, f"shelf{i}"
            cw = big if sel else tw
            c.create_image(x, bottom, image=self._cover(g, cw, sel), anchor="sw", tags=(tag, "hot"))
            state = self.settings.data["games"].get(g, {}).get("state")
            if state in DOTS and not sel:                       # (the chosen one's is in the text box)
                name = ("dot", state)
                if name not in self._pics:
                    self._pics[name] = ImageTk.PhotoImage(novel_kit.shape(s(16), s(16), s(8), DOTS[state], (255, 255, 255), 2.5), master=self)
                c.create_image(x + cw, bottom - cw * 3 // 2, image=self._pics[name], tags=(tag, "hot"))
            c.tag_bind(tag, "<Button-1>", lambda e, g=g: self._pick(g))
            c.tag_bind(tag, "<Double-Button-1>", lambda e, g=g: self.show_details(g))
            c.tag_bind(tag, "<Button-3>", lambda e, g=g: self._tile_menu(e, g) or "break")
            c.tag_bind(tag, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(tag, "<Leave>", lambda e: c.configure(cursor=""))
            x += cw + gap
        if self._shelf_at + fits < len(games):
            self._shelf_arrow(x + s(10), bottom - s(57), "▶", 1)

    def _shelf_arrow(self, x, y, text, by):
        tag = f"turn{by}"
        self._put(tag, x, y, novel_kit.shape(self._s(30), self._s(30), self._s(15), (255, 255, 255), (239, 157, 192)), "center",
                  (tag, "hot"))
        self._text(x, y, text, "small", "#a02463", "center", (tag, "hot"))
        self.scene.tag_bind(tag, "<ButtonRelease-1>", lambda e: self._shelf_turn(by * 3))

    def _cover(self, g, w, sel):
        """A cover with round corners, w wide."""
        url = self.art_info(g).get("grid") or ""
        f = self._art_file(url)
        key = ("round", g, url, bool(f), w, sel)
        if key not in self.photos:
            im = novel_art.rounded(theme_art.cover_tile(f, w, w * 3 // 2, g), self._s(11), theme.rgb(T["ring"]) if sel else None)
            self.photos[key] = ImageTk.PhotoImage(im, master=self)
        return self.photos[key]

    # ------------------------------------------------------------ the other pages
    def _page_top(self, title, x):
        s = self._s
        self._text(s(28), s(25), APP_TITLE, "brand2", "#b32a6b")
        self.back_btn.configure(text="◀")
        self._place_btn(self.back_btn, s(26), s(82), "w")
        return x

    def _paint_library(self, w, h):
        s, f = self._s, self._fonts
        x1, y1, x2, y2 = self._box
        self._page_top("Library", 0)
        t = self._text(s(76), s(80), "Library", "title", "#8c1d55")
        self._text(self.scene.bbox(t)[2] + s(16), s(84), self.count_lbl.cget("text"), "text", "#8a4a6b")
        self._place_panel(self.lib_view, s(24), s(116), w - s(48), y1 - s(42) - s(116))
        g = self.game
        if not g:
            return
        plate = _fit(g, f["plate"], w // 2)
        pw = f["plate"].measure(plate) + s(56)
        self._put("plate", x1 + s(26), y1 - s(26), novel_kit.shape(pw, s(48), s(24), (198, 47, 116), (255, 255, 255), 2.5,
                                                                   (224, 96, 154)))
        self.scene.create_text(x1 + s(26) + pw / 2, y1 - s(2), text=plate, font=f["plate"], fill="#ffffff")
        back, ink, name, _text, todo = self._next_step()
        y, x = (y1 + y2) // 2 + s(7), x2 - s(28)
        for b in (self.play_btn, self.page_btn, self.opt_btn, *([self.strip_btn] if todo and w > s(1240) else [])):
            x -= self._place_btn(b, x, y, "e") + s(10)
        left = self._hearts(x1 + s(32), y, self.stats_all.get(g, {}).get("seconds", 0)) + s(10)
        chip = f["chip"].measure(name) + s(20)
        played = _fit(self._played_text(g), f["text"], max(s(60), x - left - chip - s(30)))
        t = self._text(left, y, played, "text", "#ffffff")
        self._label_chip(self.scene.bbox(t)[2] + s(14), y, name, back, ink)

    def _paint_details(self, w, h):
        s, f, g = self._s, self._fonts, self.game
        self._page_top(g, 0)
        self._place_panel(self.det_view, s(24), s(130), w - s(48), h - s(146))
        if not g:
            return
        self.scene.create_image(s(76), s(86), image=self._thumb(g, s(60)), anchor="w")
        back, ink, name, text, _todo = self._next_step()
        x = w - s(28)
        for b in (self.play_btn, self.opt_btn, self.strip_btn):
            x -= self._place_btn(b, x, s(90), "e") + s(10)
        left = s(152)
        self._text(left, s(72), _fit(g, f["title"], x - left - s(10)), "title", "#8c1d55")
        y = s(104)
        left = self._hearts(left, y, self.stats_all.get(g, {}).get("seconds", 0), 16, (224, 80, 142), (236, 200, 216)) + s(10)
        chip = f["chip"].measure(name) + s(20)
        t = self._text(left, y, _fit(self._played_text(g), f["text"], max(s(60), x - left - chip - s(30))), "text", "#5a2442")
        end = self._label_chip(self.scene.bbox(t)[2] + s(12), y, name, back, ink)
        if x - end > s(160):
            self._text(end + s(10), y, _fit(text, f["small"], x - end - s(20)), "small", "#8a4a6b")

    def _thumb(self, g, size):
        url = self.art_info(g).get("grid") or ""
        f = self._art_file(url)
        key = ("thumb", g, url, bool(f), size)
        if key not in self.photos:
            im = theme_art.cover_tile(f, size, size * 3 // 2, g).crop((0, size // 10, size, size // 10 + size))
            self.photos[key] = ImageTk.PhotoImage(novel_art.rounded(im, self._s(14), None), master=self)
        return self.photos[key]

    # ------------------------------------------------------------ the library's covers
    def _layout_grid(self):
        if not theme.novel() or self.page == "library":
            super()._layout_grid()
        else:
            self._soon()                    # the shelf shows the same

    def _draw_wallpaper(self, w, h):
        if not theme.novel():
            super()._draw_wallpaper(w, h)

    def _draw_tile(self, i, g, x, y):
        if not theme.novel():
            return super()._draw_tile(i, g, x, y)
        c, tid, sel = self.grid_c, f"tile{i}", g == self.game
        self._tile_games[tid] = g
        c.create_image(x + TILE_W // 2, y + TILE_H // 2, image=self._cover(g, TILE_W, sel), tags=tid)
        gs = self.settings.data["games"].get(g, {})
        secs, state, status = self.stats_all.get(g, {}).get("seconds", 0), gs.get("state"), self.mine(g).get("status")
        chip = lambda *a, **kw: self._label_chip(*a, canvas=c, tags=tid, **kw)  # noqa: E731
        name = {"conflict": ("Conflict", *CHIPS["#b3261e"]), "cloud_newer": ("Cloud is newer", *CHIPS["#1f4fbf"]),
                "changes": ("Not uploaded", *CHIPS["#8a5a00"])}.get(state)
        left = x
        if g in self.sessions:
            left = chip(x + 6, y + 6, "Playing", "#1d7a2e", "#ffffff", anchor="nw")
        elif secs:
            left = chip(x + 6, y + 6, "♥ " + fmt_play_short(secs), T["navy"], "#ffffff", anchor="nw")
        if name:                        # under the other one, when both don't fit in a row
            fits = x + TILE_W - 6 - self._fonts["chip"].measure(name[0]) - self._s(20) > left + 4
            chip(x + TILE_W - 6 if fits else x + 6, y + (6 if fits or left == x else 34), *name, anchor="ne" if fits else "nw")
        if status:
            chip(x + 6, y + TILE_H - 28, mine.STATUSES[status], CHIP[status], "#ffffff", anchor="nw")
        ready = gs.get("local_path") or gs.get("exe") or gs.get("rom")
        lines = _lines(g, self._fonts["tile"], TILE_W + 14, 2)
        c.create_text(x + TILE_W / 2, y + TILE_H + 10, text="\n".join(lines), justify="center", anchor="n", tags=tid,
                      font=self._fonts["tile"], fill=T["ring"] if sel else T["grid_ink"] if ready else T["grid_dim"])
        for ev, do in (("<Button-1>", lambda e: self._select_tile(g)), ("<Double-1>", lambda e: self.show_details(g)),
                       ("<Button-3>", lambda e: self._tile_menu(e, g)), ("<Button-2>", lambda e: self._tile_menu(e, g)),
                       ("<Enter>", lambda e: c.configure(cursor="hand2")), ("<Leave>", lambda e: c.configure(cursor=""))):
            c.tag_bind(tid, ev, do)

    def _draw_add_tile(self, x, y):
        if not theme.novel():
            return super()._draw_add_tile(x, y)
        c = self.grid_c
        if "add" not in self._pics:
            self._pics["add"] = ImageTk.PhotoImage(novel_kit.shape(TILE_W, TILE_H, 12, (255, 240, 246), (239, 157, 192), 2), master=self)
        c.create_image(x, y, image=self._pics["add"], anchor="nw", tags="add")
        c.create_text(x + TILE_W / 2, y + TILE_H / 2 - 12, text="＋", fill=T["grid_add"], font=[UI[0], 26], tags="add")
        c.create_text(x + TILE_W / 2, y + TILE_H / 2 + 24, text="Add game", fill=T["grid_add_ink"], font=self._fonts["tile"], tags="add")
        c.tag_bind("add", "<Button-1>", lambda e: self.new_game() if not self.busy else None)
