"""Library page: the cover grid, adding and removing games."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .. import APP_TITLE
from ..core import mine
from ..core.playtime import fmt_play_short
from .dialogs.metadata import MetadataDialog
from .dialogs.remove import RemoveDialog
from . import boxes as messagebox
from . import theme
from .mine import CHIP
from .theme import TILE_H, TILE_W, UI, UIB, T
from .widgets import Btn, entry, label, menu

try:
    from PIL import ImageTk
    from . import sakura_art, theme_art
except Exception:            # Pillow missing: a plain background
    ImageTk = sakura_art = theme_art = None

WALLPAPER = 240              # size of the pattern's tile

# How the library can be sorted: {setting value: shown name}. Played and added games come newest/most first;
# games never played (or added before that was recorded) go last, by name.
SORTS = {"name": "Name", "last_played": "Last played", "playtime": "Most played", "added": "Recently added"}


class LibraryMixin:
    """Part of App (see ui/app.py)."""

    _wallpaper = None                   # the picture behind the covers, once it's made
    added: dict = {}                    # game -> when it was added to the library (from the backend)

    def _list_games(self, b):
        """Background part of loading the library: the game names, and when each was added."""
        games = b.list_games()
        self.added = b.added_times()
        return games

    def sort_key(self, how):
        """A key that sorts game names the way `how` (a SORTS key) says."""
        st = self.stats_all
        if how == "last_played":
            return lambda g: (-(st.get(g, {}).get("last_played") or 0), g.lower())
        if how == "playtime":
            return lambda g: (-(st.get(g, {}).get("seconds") or 0), g.lower())
        if how == "added":
            return lambda g: (-(self.added.get(g) or 0), g.lower())
        return str.lower

    def _set_sort(self, how):
        self.settings.data["library_sort"] = how
        self.settings.save()
        self._apply_filter()

    def resort(self):
        """Put the library back in order after playtime changed (a game closed, other PCs' playtime arrived)."""
        self.refresh_tray_menu()
        if self.settings.data.get("library_sort", "name") in ("last_played", "playtime"):
            self._debounce("resort", 150, lambda: self._apply_filter(keep_open=True))

    def _build_library_bar(self, tb):
        """In the menu's row: Add game, Refresh, and what the library shows (its filter, order and search)."""
        self.new_btn = Btn(tb, "Add game…", self.new_game, kind="default")
        self.new_btn.pack(side="left", padx=(10, 0))
        self.reload_btn = Btn(tb, "Refresh", self.reload_games)
        self.reload_btn.pack(side="left", padx=6)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self._apply_filter())
        e = self.search_box = entry(tb, textvariable=self.search_var, width=26)
        e.pack(side="right", ipady=0 if theme.novel() else 2, padx=(0, 2))
        e.bind("<Return>", lambda ev: self._apply_filter(open_first=True))
        label(tb, "Find:").pack(side="right", padx=(12, 4))
        how = self.settings.data.get("library_sort", "name")
        self.sort_var = tk.StringVar(value=SORTS.get(how, SORTS["name"]))
        sort = ttk.Combobox(tb, textvariable=self.sort_var, values=list(SORTS.values()), state="readonly", width=14,
                            font=UI)
        sort.pack(side="right")
        sort.bind("<<ComboboxSelected>>", lambda e: (
            self._set_sort(next(k for k, v in SORTS.items() if v == self.sort_var.get())), sort.selection_clear()))
        label(tb, "Sort:").pack(side="right", padx=(12, 4))
        self.show_var = tk.StringVar(value="All games")
        self.show_box = ttk.Combobox(tb, textvariable=self.show_var, values=["All games"], state="readonly",
                                     width=20, font=UI)
        self.show_box.pack(side="right")
        self.show_box.bind("<<ComboboxSelected>>", lambda e: self._set_show())
        label(tb, "Show:").pack(side="right", padx=(12, 4))

    def _build_library(self, parent):
        f = tk.Frame(parent, bg=T["face"])
        flat = theme.novel()                        # (it's in a panel already)
        gf = tk.Frame(f, relief="flat" if flat else "sunken", bd=0 if flat else 2, bg=T["grid"])
        gf.pack(fill="both", expand=True)
        self.grid_c = tk.Canvas(gf, bg=T["grid"], highlightthickness=0, bd=0, width=200, height=200)
        sb = ttk.Scrollbar(gf, orient="vertical", command=self.grid_c.yview)
        self.grid_c.configure(yscrollcommand=sb.set)
        self.grid_c.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.grid_c.bind("<Configure>", lambda e: self._debounce("grid", 60, self._layout_grid))
        self.grid_c.bind("<MouseWheel>", lambda e: self.grid_c.yview_scroll(int(-e.delta / 120), "units"))
        self.grid_c.bind("<Button-4>", lambda e: self.grid_c.yview_scroll(-2, "units"))
        self.grid_c.bind("<Button-5>", lambda e: self.grid_c.yview_scroll(2, "units"))
        return f

    def _layout_grid(self):
        c = self.grid_c
        c.delete("all")
        self._tile_games = {}
        w = max(c.winfo_width(), 200)
        pad, cap = 24, 44
        cw = TILE_W + pad
        cols = max(1, (w - pad) // cw)
        x0 = (w - cols * cw + pad) // 2
        items = self.games + [None]
        rows = (len(items) + cols - 1) // cols
        high = pad + rows * (TILE_H + cap + pad)
        self._draw_wallpaper(w, max(high, c.winfo_height()))
        for i, g in enumerate(items):
            r, k = divmod(i, cols)
            x, y = x0 + k * cw, pad + r * (TILE_H + cap + pad)
            self._draw_add_tile(x, y) if g is None else self._draw_tile(i, g, x, y)
        c.configure(scrollregion=(0, 0, w, high))

    def _draw_wallpaper(self, w, h):
        """The pattern behind the covers (the pink look only)."""
        if theme.look() != "sakura" or theme_art is None:
            return
        if self._wallpaper is None:
            self._wallpaper = ImageTk.PhotoImage(sakura_art.wallpaper(WALLPAPER, T["grid"]))
        for y in range(0, h, WALLPAPER):
            for x in range(0, w, WALLPAPER):
                self.grid_c.create_image(x, y, image=self._wallpaper, anchor="nw")

    def _chip(self, x, y, text, bg, fg="#ffffff", anchor="nw", tags=()):
        c = self.grid_c
        t = c.create_text(x + 6 if anchor == "nw" else x - 6, y + 3, text=text, fill=fg,
                          font=(UI[0], UI[1] - 1, "bold"), anchor=anchor, tags=tags)
        x1, y1, x2, y2 = c.bbox(t)
        r = c.create_rectangle(x1 - 4, y1 - 2, x2 + 4, y2 + 2, fill=bg, outline="#ffffff", tags=tags)
        c.tag_raise(t, r)

    def _draw_tile(self, i, g, x, y):
        c, tid = self.grid_c, f"tile{i}"
        self._tile_games[tid] = g
        c.create_rectangle(x - 4, y - 4, x + TILE_W + 3, y + TILE_H + 3, fill=T["face"], outline="", tags=tid)
        c.create_line(x - 4, y + TILE_H + 3, x - 4, y - 4, x + TILE_W + 3, y - 4, fill=T["hi"], tags=tid)
        c.create_line(x + TILE_W + 3, y - 4, x + TILE_W + 3, y + TILE_H + 3, x - 4, y + TILE_H + 3,
                      fill=T["dark"], tags=tid)
        if g == self.game and T["ring"]:
            c.create_rectangle(x - 6, y - 6, x + TILE_W + 5, y + TILE_H + 5, outline=T["ring"], width=3, tags=tid)
        c.create_image(x, y, image=self.cover_photo(g), anchor="nw", tags=tid)
        secs = self.stats_all.get(g, {}).get("seconds", 0)
        if g in self.sessions:
            self._chip(x + 4, y + 4, "▶ Playing", "#1d7a2e", tags=tid)
        elif secs:
            self._chip(x + 4, y + 4, ("♥ " if theme.pink() else "") + fmt_play_short(secs), T["navy"], tags=tid)
        state = self.settings.data["games"].get(g, {}).get("state")
        if state == "conflict":             # only saves that need something; "Synced" shows with the selected game
            self._chip(x + TILE_W - 4, y + 4, "⚠ Conflict", "#b3261e", anchor="ne", tags=tid)
        elif state == "cloud_newer":
            self._chip(x + TILE_W - 4, y + 4, "☁ Cloud is newer", "#1f4fbf", anchor="ne", tags=tid)
        elif state == "changes":
            self._chip(x + TILE_W - 4, y + 4, "▲ Not uploaded", "#8a5a00", anchor="ne", tags=tid)
        status = self.mine(g).get("status")
        if status:
            self._chip(x + 4, y + TILE_H - 26, mine.STATUSES[status], CHIP[status], tags=tid)
        gs = self.settings.data["games"].get(g, {})
        ready = gs.get("local_path") or gs.get("exe") or gs.get("rom")
        t = c.create_text(x + TILE_W / 2, y + TILE_H + 12, text=g, width=TILE_W + 14, justify="center",
                          fill=T["grid_ink"] if ready else T["grid_dim"], font=UI, anchor="n", tags=tid)
        if g == self.game:
            x1, y1, x2, y2 = c.bbox(t)
            r = c.create_rectangle(x1 - 3, y1 - 1, x2 + 3, y2 + 1, fill=T["grid_sel"], outline=T["hi"],
                                   dash=(1, 1), tags=tid)
            c.itemconfigure(t, fill=T["ink"])
            c.tag_raise(t, r)
        c.tag_bind(tid, "<Button-1>", lambda e, g=g: self._select_tile(g))
        c.tag_bind(tid, "<Double-1>", lambda e, g=g: self.show_details(g))
        c.tag_bind(tid, "<Button-3>", lambda e, g=g: self._tile_menu(e, g))
        c.tag_bind(tid, "<Button-2>", lambda e, g=g: self._tile_menu(e, g))

    def _draw_add_tile(self, x, y):
        c = self.grid_c
        c.create_rectangle(x, y, x + TILE_W, y + TILE_H, outline=T["grid_add"], dash=(4, 3), width=2, tags="add")
        c.create_text(x + TILE_W / 2, y + TILE_H / 2 - 12, text="+", fill=T["grid_add_ink"], font=(UI[0], 30), tags="add")
        c.create_text(x + TILE_W / 2, y + TILE_H / 2 + 22, text="Add game", fill=T["grid_add_ink"], font=UIB, tags="add")
        c.tag_bind("add", "<Button-1>", lambda e: self.new_game() if not self.busy else None)

    def _select_tile(self, g):
        self.grid_c.focus_set()                     # out of the search box
        self.select_game(g)

    def _tile_menu(self, ev, g):
        self._select_tile(g)
        m = menu(self)
        m.add_command(label="▶  Play", command=lambda: self.play(g))
        m.add_command(label="Saves and notes", command=lambda: self.show_details(g))
        m.add_separator()
        m.add_command(label="Set game executable…", command=lambda: self.pick_exe(g))
        m.add_command(label="Game info & artwork…", command=lambda: MetadataDialog(self, g))
        m.add_command(label="Add desktop shortcut", command=lambda: self.add_desktop_shortcut(g))
        sm = menu(m)
        for key, name in {None: "No status", **mine.STATUSES}.items():
            sm.add_command(label=("✓  " if self.mine(g).get("status") == key else "     ") + name,
                           command=lambda k=key: self.set_mine(g, status=k))
        m.add_cascade(label="Status", menu=sm)
        m.add_separator()
        m.add_command(label="Remove from library…", command=lambda: self.remove_game(g))
        m.tk_popup(ev.x_root, ev.y_root)

    def _show_saved_library(self):
        """The library as it was last loaded from the cloud, so it shows at once and works without internet."""
        saved = self.settings.data.get("library") or {}
        if saved.get("games"):
            self.added = dict(saved.get("added") or {})
            self._set_games(saved["games"])

    def _set_games(self, games, select=None):
        self.all_games = list(games)
        if self.backend is not None:            # the cloud's list: remember it for starting offline
            saved = {"games": self.all_games, "added": dict(self.added)}
            if self.settings.data.get("library") != saved:
                self.settings.data["library"] = saved
                self.settings.save()
        if select and select not in self.games:
            self.search_var.set("")
        self._refresh_show_box()
        self._apply_filter()
        if self.game not in self.all_games:         # removed, or nothing selected yet: the game played last
            self.show_library()
            recent = self.recent_games(1)
            self.select_game(recent[0] if recent else None)
        self._update_controls()
        self.refresh_tray_menu()

    def _apply_filter(self, open_first=False, keep_open=False):
        """Filter the library by the search box and sort it. keep_open: only re-sort; the open game stays open.
        open_first: select the first game found."""
        q = self.search_var.get().strip().lower()
        games = [g for g in self.all_games if q in g.lower() or mine.has_tag(self.mine(g), q)] if q \
            else list(self.all_games)
        if self.show_key:
            games = [g for g in games if mine.passes(self.mine(g), self.show_key)]
        self.games = sorted(games, key=self.sort_key(self.settings.data.get("library_sort", "name")))
        n, t = len(self.games), len(self.all_games)
        self.count_lbl.configure(text=f"{t} game{'s' if t != 1 else ''}" if n == t else f"{n} of {t} games")
        if self.details_open and q and not keep_open:
            self.show_library()
        self._layout_grid()
        if open_first and self.games:
            self.select_game(self.games[0])

    def reload_games(self):
        if self.backend is None:
            self.connect(announce=True)          # offline: says so if the cloud still can't be reached
            return

        def work():
            return self._list_games(self.backend), self.backend.read_all_stats()

        def done(r):
            games, stats = r
            self._merge_stats(stats)
            self._set_games(games)
            for g in games:
                self.fetch_meta(g)
            self.check_states()
        self.run_bg("Loading library", work, done)

    def new_game(self):
        if self.backend is None:
            messagebox.showinfo(APP_TITLE, "Connect to your storage first (Settings).", parent=self)
            return
        name = messagebox.askstring("Add game", "Game name (used to find its info and cover art):", parent=self)
        if not name or not name.strip():
            return
        name = name.strip()
        if name in self.all_games:
            messagebox.showinfo("Add game", f"“{name}” is already in the library.", parent=self)
            return
        meta = MetadataDialog(self, name, add=True).result
        if meta is None:
            return                               # cancelled
        if meta.get("name"):
            name = meta["name"]
            if name in self.all_games:
                messagebox.showinfo("Add game", f"“{name}” is already in the library.", parent=self)
                return
        art, info = meta.get("art"), meta.get("info")

        def work():
            self.backend.create_game(name)
            self._store_meta(name, art, info)
            return self._list_games(self.backend)

        def done(games):
            self.log(f"Added {name!r}")
            self._set_games(games, select=name)
            self._show_meta(name, art, info)
            if not (art and info):
                self.fetch_meta(name)            # whatever wasn't picked is looked up automatically
            self.show_details(name)
            # the .exe first: it shows where the game is installed, which some games keep their saves in
            if messagebox.askyesno("Game executable", f"Choose the .exe that starts {name}, so Play works?",
                                   parent=self):
                self.pick_exe(name)
            self.when_idle(lambda: self.find_saves(name, lambda found: found or self._choose_folder_yourself(name)))
        self.run_bg("Adding game", work, done)

    def _choose_folder_yourself(self, name):
        if self.game == name and messagebox.askyesno(
                "Save folder", f"Choose where {name} keeps its saves on this PC?\n\n"
                "• On the PC that has your saves: pick that folder.\n"
                "• On other PCs: pick where the saves should go.", parent=self):
            self.browse_folder()

    def remove_game(self, g):
        if not g or g in self.sessions:
            return
        purge = RemoveDialog(self, g).result
        if purge is None:
            return

        def work():
            self.backend.delete_game(g, purge=purge)
            return self._list_games(self.backend)

        def done(games):
            d = self.settings.data
            d["art_cache"].pop(g, None)
            d["info_cache"].pop(g, None)
            self.forget_mine(g)
            if purge:                     # keep this PC's folder/exe choice when only hiding, so re-adding restores it
                d.get("games", {}).pop(g, None)
                d.get("my_stats", {}).pop(g, None)
                self.stats_all.pop(g, None)
            self.settings.save()
            self.note(f"{g}: all cloud data deleted" if purge else f"Removed {g} from the library")
            if self.game == g:
                self.show_library()
            self._set_games(games)
        self.run_bg("Removing game", work, done)

    def clear_saves(self, g):
        if not g:
            return
        if not messagebox.askyesno("Delete cloud saves", f"Delete all cloud saves of “{g}”?\n\n"
                                   "The game stays in the library with its artwork, exclusions and playtime. "
                                   "Files on this PC are not touched.", icon="warning", parent=self):
            return

        def done(_):
            gs = self.settings.game(g)
            gs["base"] = {}
            gs.pop("state", None)
            self.settings.save()
            self.note(f"{g}: cloud saves deleted")
            if self.game == g:
                self.refresh_diff()
        self.run_bg("Deleting cloud saves", lambda: self.backend.clear_saves(g), done)
