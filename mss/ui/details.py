"""The selected game: its art and the state of its saves on top, and its page (save folders, the file diff,
exclusions, its program), which shows in place of the library."""
from __future__ import annotations

import os
import tkinter as tk
from collections import Counter
from pathlib import Path
from tkinter import filedialog, ttk

from ..art import images
from ..art import sources as art_sources
from ..core import folders
from ..core.diff import CHANGED, CLOUD_ONLY, EXCLUDED, LOCAL_ONLY, SAME, UNREADABLE, auto_direction
from ..core.excludes import matching_patterns
from ..core.playtime import MAX_HEARTS, fmt_ago, fmt_play_long, hearts
from ..core.util import escape_pattern, fmt_time, human_size
from .dialogs.metadata import MetadataDialog
from .dialogs.diff_window import DiffWindow
from . import boxes as messagebox
from . import theme
from .theme import HERO_BAR, HERO_MAX, HERO_MIN, LIBRARY_MIN, MONO, UI, UIB, C, T
from .widgets import Btn, check, entry, label, menu, open_in_explorer, readout, well

try:
    from PIL import ImageTk
    from . import theme_art
except Exception:
    ImageTk = theme_art = None

STATUS_LABEL = {SAME: "Same", LOCAL_ONLY: "Only on this PC", CLOUD_ONLY: "Only in cloud",
                CHANGED: "Different", EXCLUDED: "Excluded",
                UNREADABLE: "Can't be read"}


class DetailsMixin:
    """Part of App (see ui/app.py)."""

    _hero_key = None                    # what the picture on top was made for

    # ------------------------------------------------- the selected game, on top
    def _build_hero(self, parent):
        hf = tk.Frame(parent, relief="sunken", bd=2, bg=T["dark"])
        hf.pack(fill="x")
        self.hero_c = tk.Canvas(hf, width=200, height=HERO_MIN, highlightthickness=0, bd=0, bg=T["t1"])
        self.hero_c.pack(fill="x")
        self.hero_c.bind("<Configure>", lambda e: self._debounce("hero", 60, self._draw_hero))
        self.hero_c.bind("<Button-3>", lambda e: self._options_menu() if self.game else None)
        self.play_btn = Btn(self.hero_c, "▶  Play", self.play_current, kind="default", padx=22, pady=4)
        self.page_btn = Btn(self.hero_c, "Saves and notes", self._toggle_details, padx=12, pady=4)
        self.opt_btn = Btn(self.hero_c, "Options ▾", self._options_menu, pady=4)

        # how its saves are doing, and what to do about it
        sf = tk.Frame(parent, bg=T["face"], relief="sunken", bd=1)
        sf.pack(fill="x", pady=4)
        self.strip_mark = tk.Frame(sf, width=12, height=12, bg=T["shadow"])
        self.strip_mark.pack(side="left", padx=(8, 8))
        self.strip_name = label(sf, "", bold=True)
        self.strip_name.pack(side="left")
        self.strip_btn = Btn(sf, "", lambda: self._strip_do())
        self.strip_btn.pack(side="right", padx=4, pady=3)
        self.strip_text = label(sf, "", anchor="w")
        self.strip_text.pack(side="left", fill="x", expand=True, padx=8)

    def _size_hero(self):
        """The art gets what a row of covers leaves; less of it while the saves and notes show."""
        free = self.main_area.winfo_height() - self.strip_btn.winfo_reqheight() - 20
        h = HERO_MIN if self.details_open else max(HERO_MIN, min(HERO_MAX, free - LIBRARY_MIN))
        if int(self.hero_c.cget("height")) != h:
            self.hero_c.configure(height=h)

    def _toggle_details(self):
        self.show_library() if self.details_open else self.show_details(self.game)

    def _save_state(self) -> tuple:
        """The state of the selected game's saves: (colour, name, in words, the next step), the last being None or
        (its button's text, what it does)."""
        g = self.game
        gs = self.settings.data["games"].get(g, {}) if g else {}
        check = ("Check again", self.refresh_diff)
        if not g:
            mark, name, text, act = T["shadow"], "No games yet", "Add a game to start your library.", None
        elif g in self.sessions:
            mark, name, act = "#1d7a2e", "Playing now", None
            text = ("Its saves are synced when it closes." if gs.get("auto_sync", True) and gs.get("local_path")
                    else "Its saves aren't synced automatically.")
        elif not gs.get("local_path"):
            mark, name, text = T["shadow"], "No save folder", "Its saves aren't synced on this PC yet."
            act = ("Find saves…", lambda: self.find_saves(self.game, explicit=True))
        else:
            mark, name, text, act = {
                "synced": ("#1d7a2e", "Synced", "This PC and the cloud have the same saves.", check),
                "cloud_newer": ("#1f4fbf", "Cloud is newer", "Another PC has newer saves. Play gets them first."
                                if gs.get("auto_sync", True) else "Another PC has newer saves.",
                                ("Get newer saves…", lambda: self.sync("down"))),
                "changes": ("#8a5a00", "Not uploaded", "This PC has saves that the cloud doesn't.",
                            ("Upload saves…", lambda: self.sync("up"))),
                "conflict": ("#b3261e", "Conflict", "This PC and the cloud have different saves.",
                             ("Choose which to keep…", lambda: self.auto_sync(self.game, "after", lambda ok: None))),
            }.get(gs.get("state"), (T["shadow"], "Not checked yet", "Its saves haven't been compared with the cloud.",
                                    ("Check now", self.refresh_diff)))
            ls = gs.get("last_sync")
            if ls:
                text += f"   Last synced {'up' if ls['direction'] == 'up' else 'down'} {fmt_time(ls['time'])}."
        return mark, name, text, act

    def _render_strip(self):
        """The line under the art: the state of the game's saves in words, with a button for the next step."""
        mark, name, text, act = self._save_state()
        self.strip_mark.configure(bg=mark)
        self.strip_name.configure(text=name)
        self.strip_text.configure(text=text)
        self._strip_do = act[1] if act else (lambda: None)
        self.strip_btn.configure(text=act[0] if act else "Check again")
        self.strip_btn.state(["!disabled"] if act and self.backend is not None and not self.busy else ["disabled"])

    # ------------------------------------------------- its saves, notes and settings
    def _build_details(self, parent):
        f = tk.Frame(parent, bg=T["face"])
        nb = ttk.Notebook(f)
        nb.pack(fill="both", expand=True)

        # saves tab
        dt = tk.Frame(nb, bg=T["face"], padx=6, pady=6)
        nb.add(dt, text="Saves")
        self.folders_frame = tk.Frame(dt, bg=T["face"])
        self.folders_frame.pack(fill="x")
        self.folder_btns = []
        sides = tk.Frame(dt, bg=T["face"])
        sides.pack(fill="x", pady=(6, 0))
        self.side_lbls = []
        for i, name in enumerate(("This PC", "Cloud")):
            sides.columnconfigure(i * 2, weight=1, uniform="side")
            lb = readout(sides, name)
            if not theme.novel():
                lb.configure(padx=8, pady=3)
            lb.grid(row=0, column=i * 2, sticky="ew")
            self.side_lbls.append(lb)
        self.side_mark = tk.Label(sides, text="", width=3, bg=T["face"], fg=T["hi"], font=(UI[0], UI[1] + 3, "bold"))
        self.side_mark.grid(row=0, column=1, padx=6)
        ft = tk.Frame(dt, bg=T["face"])
        ft.pack(fill="x", pady=6)
        self.down_btn = Btn(ft, "▼ Sync down", lambda: self.sync("down"))
        self.down_btn.pack(side="left")
        self.up_btn = Btn(ft, "▲ Sync up", lambda: self.sync("up"))
        self.up_btn.pack(side="left", padx=(4, 0))
        self.excl_btn = Btn(ft, "Exclusions…", self._toggle_exclusions)
        self.excl_btn.pack(side="left", padx=(4, 0))
        self.hist_btn = Btn(ft, "Save history…", lambda: self.open_history(self.game))
        self.hist_btn.pack(side="left", padx=(4, 14))
        self.mirror_var = tk.BooleanVar(value=self.settings.data.get("mirror_deletes", True))
        check(ft, "Mirror deletions", self.mirror_var, self._save_mirror).pack(side="left")
        self.show_same = tk.BooleanVar(value=True)
        self.show_excl = tk.BooleanVar(value=True)
        check(ft, "Show unchanged", self.show_same, self.render_diff).pack(side="left", padx=(10, 0))
        check(ft, "Show excluded", self.show_excl, self.render_diff).pack(side="left", padx=10)
        self.refresh_btn = Btn(ft, "Compare again", self.refresh_diff)
        self.refresh_btn.pack(side="right")
        self.files_view = fv = tk.Frame(dt, bg=T["face"])
        fv.pack(fill="both", expand=True)
        bot = tk.Frame(fv, bg=T["face"])
        bot.pack(side="bottom", fill="x", pady=(4, 0))
        self.summary_lbl = label(bot, "", anchor="w")
        self.summary_lbl.pack(side="left")
        label(bot, "Double-click: compare  ·  Right-click: exclude", muted=True).pack(side="right")
        tf = well(fv)
        tf.pack(fill="both", expand=True)
        cols = ("status", "lsize", "ltime", "csize", "ctime", "hint")
        self.tree = ttk.Treeview(tf, columns=cols, show="tree headings", selectmode="browse", height=5)
        self.tree.heading("#0", text="File", anchor="w")
        self.tree.column("#0", width=200, minwidth=120, anchor="w", stretch=True)
        for col, title, w, anchor in [("status", "Status", 98, "w"), ("lsize", "This PC", 62, "e"),
                                      ("ltime", "PC modified", 120, "w"), ("csize", "Cloud", 62, "e"),
                                      ("ctime", "Cloud modified", 120, "w"), ("hint", "Note", 150, "w")]:
            self.tree.heading(col, text=title, anchor=anchor)
            self.tree.column(col, width=w, minwidth=40, anchor=anchor, stretch=col == "hint")
        vs = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        for tag, color in ((SAME, "#7a7a7a"), (LOCAL_ONLY, "#1d7a2e"), (CLOUD_ONLY, "#1f4fbf"),
                           (CHANGED, "#a35400"), (EXCLUDED, "#a8a8a8"),
                           (UNREADABLE, "#c0182b"), ("conflict", "#c0182b")):
            self.tree.tag_configure(tag, foreground=color)
        self.tree.bind("<Double-1>", self.on_tree_double)
        self.tree.bind("<Button-3>", self.on_tree_menu)
        self.tree.bind("<Button-2>", self.on_tree_menu)
        self.menu = menu(self)

        # exclusions: shown in place of the files
        self.excl_view = et = tk.Frame(dt, bg=T["face"])
        label(et, "Excluded files and folders are never uploaded, downloaded or deleted. The list is stored "
                  "with the game in the cloud, so every PC uses it.", justify="left",
              wraplength=760).pack(anchor="w", pady=(0, 6))
        ef = tk.Frame(et, bg=T["face"])
        ef.pack(fill="both", expand=True)
        self.excl_list = tk.Listbox(ef, selectmode="extended", activestyle="none", height=5,
                                    **self._field(ef, font=MONO))
        self.excl_list.pack(side="left", fill="both", expand=True)
        eb = tk.Frame(ef, bg=T["face"], padx=8)
        eb.pack(side="left", fill="y")
        self.excl_btns = [Btn(eb, "Add file…", self.exclude_pick_file),
                          Btn(eb, "Add folder…", self.exclude_pick_folder),
                          Btn(eb, "Add pattern…", self.exclude_pattern),
                          Btn(eb, "Remove", self.exclude_remove, kind="danger")]
        for b in self.excl_btns:
            b.pack(fill="x", pady=(0, 4))
        label(et, "/Player.log  /Screenshots → relative to the save folder     *.log  Cache → that name anywhere"
                  "     * ? → wildcards", muted=True).pack(anchor="w", pady=(6, 0))

        self._build_mine_tab(nb)
        self._build_about_tab(nb)

        # game tab
        gt = tk.Frame(nb, bg=T["face"], padx=10, pady=8)
        nb.add(gt, text="Game")
        r = tk.Frame(gt, bg=T["face"])
        r.pack(fill="x", pady=(0, 6))
        label(r, "Run with:", width=24, anchor="w").pack(side="left")
        self.runner_var = tk.StringVar()
        self.runner_box = ttk.Combobox(r, textvariable=self.runner_var, state="readonly", width=34, font=UI)
        self.runner_box.pack(side="left", padx=6)
        self.runner_box.bind("<<ComboboxSelected>>", lambda e: self._pick_runner())
        label(r, "an emulator starts the game's ROM", muted=True).pack(side="left", padx=4)
        self.rom_row = r = tk.Frame(gt, bg=T["face"])
        label(r, "ROM on this PC:", width=24, anchor="w").pack(side="left")
        self.rom_lbl = readout(r, "—")
        self.rom_lbl.pack(side="left", fill="x", expand=True, padx=6, ipady=1)
        Btn(r, "Browse…", lambda: self.pick_rom(self.game)).pack(side="left")
        self.exe_row = r = tk.Frame(gt, bg=T["face"])
        r.pack(fill="x")
        label(r, "Game executable on this PC:", width=24, anchor="w").pack(side="left")
        self.exe_lbl = readout(r, "—")
        self.exe_lbl.pack(side="left", fill="x", expand=True, padx=6, ipady=1)
        self.exe_btn = Btn(r, "Browse…", lambda: self.pick_exe(self.game))
        self.exe_btn.pack(side="left")
        r = tk.Frame(gt, bg=T["face"])
        r.pack(fill="x", pady=(6, 0))
        label(r, "Launch options:", width=24, anchor="w").pack(side="left")
        self.args_var = tk.StringVar()
        ae = entry(r, textvariable=self.args_var)
        ae.pack(side="left", fill="x", expand=True, padx=6)
        ae.bind("<FocusOut>", lambda e: self._save_args())
        ae.bind("<Return>", lambda e: self._save_args())
        self.cmd_vars = {}
        for key, text in (("before_cmd", "Command before launching:"), ("after_cmd", "Command after it closes:")):
            r = tk.Frame(gt, bg=T["face"])
            r.pack(fill="x", pady=(6, 0))
            label(r, text, width=24, anchor="w").pack(side="left")
            self.cmd_vars[key] = tk.StringVar()
            ce = entry(r, textvariable=self.cmd_vars[key])
            ce.pack(side="left", fill="x", expand=True, padx=6)
            ce.bind("<FocusOut>", lambda e, k=key: self._save_cmd(k))
            ce.bind("<Return>", lambda e, k=key: self._save_cmd(k))
        label(gt, "Run on this PC in the game's folder; to start a program that stays open use  start \"\" app.exe.  "
                  "Variables: %MSS_GAME%  %MSS_PROGRAM%  %MSS_SECONDS%",
              muted=True, justify="left").pack(anchor="w", pady=(2, 0))
        self.auto_var = tk.BooleanVar(value=True)
        check(gt, "Sync automatically: download saves before playing, upload them after the game closes",
              self.auto_var, self._save_auto).pack(anchor="w", pady=(8, 0))
        r = tk.Frame(gt, bg=T["face"])
        r.pack(fill="x", pady=(8, 0))
        self.play_info = label(r, "", muted=True, justify="left")
        self.play_info.pack(side="left")
        Btn(r, "Edit playtime…", lambda: self.edit_playtime(self.game)).pack(side="right", anchor="n")
        r = tk.Frame(gt, bg=T["face"])
        r.pack(fill="x", pady=(10, 0))
        Btn(r, "Game info & artwork…", lambda: MetadataDialog(self, self.game)).pack(side="left")
        self.art_lbl = label(r, "", muted=True)
        self.art_lbl.pack(side="left", padx=8)
        Btn(r, "Remove from library…", lambda: self.remove_game(self.game), kind="danger").pack(side="right")
        self.clear_btn = Btn(r, "Delete cloud saves…", lambda: self.clear_saves(self.game), kind="danger")
        self.clear_btn.pack(side="right", padx=6)

        return f

    def _toggle_exclusions(self, show=None):
        show = not self.excl_view.winfo_manager() if show is None else show
        (self.files_view if show else self.excl_view).pack_forget()
        (self.excl_view if show else self.files_view).pack(fill="both", expand=True)
        self._render_excl_btn()

    def _render_excl_btn(self):
        n = len(self.cfg.get("excludes", []))
        self.excl_btn.configure(text="◀ Files" if self.excl_view.winfo_manager()
                                else f"Exclusions ({n})…" if n else "Exclusions…")

    def _draw_hero(self):
        c, g = self.hero_c, self.game
        c.delete("all")
        w, h = max(c.winfo_width(), 300), int(c.cget("height"))
        art = self.art_info(g) if g else {}
        hero, logo = self._art_file(art.get("hero")), self._art_file(art.get("logo"))
        if theme_art is not None:
            key = (str(hero), str(logo), w, h, g, theme.look())
            if self._hero_key != key:                   # only the text changed otherwise
                self._hero_img = ImageTk.PhotoImage(theme_art.hero_image(hero, logo, w, h, g or "Add your first game",
                                                                         HERO_BAR))
                self._hero_key = key
            c.create_image(0, 0, image=self._hero_img, anchor="nw")
        if not g:
            return
        st = self.stats_all.get(g, {})
        y = h - HERO_BAR // 2
        c.create_text(18, y - 9, text=f"Played for {fmt_play_long(st.get('seconds', 0))}", fill="#ffffff", font=UIB,
                      anchor="w", tags="played")
        c.create_text(18, y + 10, text=f"Last played {fmt_ago(st.get('last_played'))}",
                      fill=T["hero_sub"], font=UI, anchor="w", tags="played")
        if theme.pink():                    # like the affection meter of a visual novel
            x = max(c.bbox("played")[2], 170) + 18
            for i in range(MAX_HEARTS):
                c.create_text(x + i * 19, y, text="♥",          # (Tahoma has no ♡)
                              fill="#ff9cc8" if i < hearts(st.get("seconds", 0)) else "#8d5273",
                              font=(UI[0], UI[1] + 5), anchor="w")
        x = w - 14
        for b in (self.opt_btn, self.page_btn, self.play_btn):
            c.create_window(x, y, window=b, anchor="e")
            x -= b.winfo_reqwidth() + 6

    def _options_menu(self):
        g = self.game
        m = menu(self)
        m.add_command(label="Set game executable…", command=lambda: self.pick_exe(g))
        m.add_command(label="Choose save folder…", command=lambda: self._choose_folder_of(g))
        m.add_command(label="Save history…", command=lambda: self.open_history(g))
        m.add_command(label="Game info & artwork…", command=lambda: MetadataDialog(self, g))
        m.add_command(label="Reload artwork", command=lambda: self.art_q.put((g, True)))
        m.add_command(label="Reload game info", command=lambda: self.reload_info(g))
        m.add_command(label="Add desktop shortcut", command=lambda: self.add_desktop_shortcut(g))
        m.add_command(label="Edit playtime…", command=lambda: self.edit_playtime(g))
        if g in self.sessions:
            m.add_separator()
            m.add_command(label="Game has closed (stop tracking)", command=lambda: self.sessions[g].stop_tracking())
        m.add_separator()
        m.add_command(label="Delete cloud saves…", command=lambda: self.clear_saves(g))
        m.add_command(label="Remove from library…", command=lambda: self.remove_game(g))
        m.tk_popup(self.opt_btn.winfo_rootx(), self.opt_btn.winfo_rooty() + self.opt_btn.winfo_height())

    def show_library(self):
        """Back to the covers; the game stays selected."""
        if not self.details_open:
            return
        self.details_open = False
        self.page_btn.configure(text="Saves and notes")
        self.det_view.pack_forget()
        self.lib_view.pack(fill="both", expand=True)
        self._size_hero()
        self._draw_hero()
        self._layout_grid()

    def _open_details(self):
        """Put its page in place of the covers."""
        self.details_open = True
        self.page_btn.configure(text="◀  Library")
        self.lib_view.pack_forget()
        self.det_view.pack(fill="both", expand=True)

    def show_details(self, g):
        """Show the game's saves, notes and settings in place of the covers."""
        if g not in self.all_games:
            return
        self.select_game(g)
        if not self.details_open:
            self._open_details()
            self._size_hero()
            self._draw_hero()
        if not self._scanned:
            self.when_idle(lambda: self.refresh_diff() if self.game == g and not self._scanned else None)

    def select_game(self, g):
        """Show the game on top. Its saves are only compared when its page opens (or on Sync, Play, Check)."""
        if g != self.game:
            self._open_game(g)
        self._layout_grid()

    def _open_game(self, name):
        if self.game in self.all_games:         # what was typed but not saved yet belongs to the game shown until now
            self._save_typed()
        self.game = name
        self.cfg, self.local_scan, self.cloud_scan, self.diff = {"excludes": []}, {}, {}, []
        self._scanned = False
        self.tree.delete(*self.tree.get_children())
        self.entries = {}
        self.excl_list.delete(0, "end")
        self.summary_lbl.configure(text="")
        self._toggle_exclusions(False)
        self._render_sides()
        self._render_header()
        self._update_controls()
        self._draw_hero()

    def _save_typed(self):
        self._save_args()
        for key in self.cmd_vars:
            self._save_cmd(key)
        self._save_mine_tags()
        self._save_mine_notes()

    def _render_header(self):
        g = self.game
        if not g:
            return
        gs = self.settings.data["games"].get(g, {})
        self._render_folders()
        exe = gs.get("exe")
        self.exe_lbl.configure(text=exe if exe else "Not set — choose the game's .exe to use Play")
        self._render_runner(gs)
        self.args_var.set(gs.get("args", ""))
        for key, var in self.cmd_vars.items():
            var.set(gs.get(key, ""))
        self.auto_var.set(gs.get("auto_sync", True))
        allp = self.stats_all.get(g, {}).get("seconds", 0)
        per_pc = [(pc.get("device") or "PC") + (" (this PC)" if pc["me"] else "") + f": {fmt_play_long(s)}"
                  for pc in self.pc_stats() if (s := pc["games"].get(g, {}).get("seconds", 0))]
        self.play_info.configure(text=f"Playtime on all PCs: {fmt_play_long(allp)}"
                                      + (f"     ({',   '.join(per_pc)})" if len(per_pc) > 1 else "") + "\n"
                                      "Playtime is kept separately from saves: deleting saves or removing the "
                                      "game doesn't erase it (only “Purge all data” does).")
        art = self.art_info(g)
        matched = next((f"{s.name}: {art[s.prefix + '_name']}" for s in art_sources.SOURCES.values()
                        if art.get(s.prefix + "_name")), "")
        self.art_lbl.configure(text="Custom cover" if images.is_custom(art.get("grid", ""))
                               else matched if matched
                               else "No artwork yet" if not self.art_source().key(self.settings.data)
                               else "Artwork: searching…" if not art else "No artwork found")
        self.play_btn.configure(text="■  Playing…" if g in self.sessions else "▶  Play")
        self._render_about()
        self._render_mine()

    # -------------------------------------------------------- run with an emulator
    OWN_PROGRAM, SET_UP = "Its own program (.exe)", "Set up emulators…"

    def _render_runner(self, gs):
        names = sorted(self.settings.data.get("emulators", {}), key=str.lower)
        emu = gs.get("emulator")
        self.runner_box.configure(values=[self.OWN_PROGRAM] + names + [self.SET_UP])
        self.runner_var.set(emu if emu else self.OWN_PROGRAM)
        if emu:
            rom = gs.get("rom")
            self.rom_lbl.configure(text=rom if rom else "Not set — choose the game's ROM to use Play")
            self.exe_row.pack_forget()
            self.rom_row.pack(fill="x", after=self.runner_box.master)
        else:
            self.rom_row.pack_forget()
            self.exe_row.pack(fill="x", after=self.runner_box.master)

    def _pick_runner(self):
        g, choice = self.game, self.runner_var.get()
        if not g:
            return
        if choice == self.SET_UP:
            self.open_emulators()
            self._render_runner(self.settings.data["games"].get(g, {}))
            return
        gs = self.settings.game(g)
        if choice == self.OWN_PROGRAM:
            gs.pop("emulator", None)
        else:
            gs["emulator"] = choice
        self.settings.save()
        self.log(f"{g}: runs with " + (choice if gs.get("emulator") else "its own program"))
        self._render_header()
        if gs.get("emulator") and not gs.get("rom"):
            self.pick_rom(g)

    def pick_rom(self, g):
        if not g:
            return None
        cur = self.settings.data["games"].get(g, {}).get("rom")
        p = filedialog.askopenfilename(parent=self, title=f"ROM for {g}",
                                       initialdir=str(Path(cur).parent) if cur else None)
        if not p:
            return None
        self.settings.game(g)["rom"] = str(Path(p))
        self.settings.save()
        self.log(f"{g}: ROM set to {p}")
        if self.game == g:
            self._render_header()
        self._debounce("grid", 50, self._layout_grid)
        return p

    def open_emulators(self):
        from .dialogs.emulators import EmulatorsDialog
        d = EmulatorsDialog(self, on_close=lambda: self.game and self._render_header())
        self.wait_window(d)

    # -------------------------------------------------------- save folders
    def _render_folders(self):
        """One row per save folder: the main one, then the extra ones listed in the game's cloud config."""
        f = self.folders_frame
        for w in f.winfo_children():
            w.destroy()
        self.folder_btns = []
        roots = self._roots(self.game, self.cfg)
        main = "Saves on this PC:" if folders.registry_keys(self.cfg, folders.MAIN) else "Save file on this PC:" if folders.file_name(self.cfg, folders.MAIN) else "Save folder on this PC:"
        rows = [(folders.MAIN, main, roots.get(folders.MAIN))]
        rows += [(x["id"], f"{x.get('name') or x['id']}:", roots.get(x["id"]))
                 for x in folders.extra_folders(self.cfg)]
        for fid, name, p in rows:
            r = tk.Frame(f, bg=T["face"])
            r.pack(fill="x", pady=(0, 4))
            label(r, name, width=22, anchor="w").pack(side="left")
            kind = "file" if folders.is_file_root(p) else "folder"
            text = (p if folders.root_exists(p) else f"{p}   ({kind} not found — Sync down will create it)" if p
                    else "Not set on this PC — Choose… → Find automatically, or pick the folder yourself" if not fid
                    else "Not set on this PC — its files aren't synced here")
            made_up = folders.is_file_root(p) and p.made_up
            if made_up:
                text = "Windows registry:  " + ",  ".join(p.keys)
            elif folders.is_file_root(p) and Path(p).name != p.cloud_name:
                text += f"   (in the cloud as {p.cloud_name})"
            readout(r, text).pack(side="left", fill="x", expand=True, padx=6, ipady=1)
            choose = Btn(r, "Choose…", None)
            choose.configure(command=lambda fid=fid, b=choose: self.choose_folder_menu(fid, b))
            choose.pack(side="left")
            opn = Btn(r, "Open", lambda p=p: open_in_explorer(Path(p)))
            opn.pack(side="left", padx=(4, 0))
            self.folder_btns += [(choose, not (made_up and fid)), (opn, bool(p) and not made_up)]
            if fid:
                rm = Btn(r, "Remove", lambda fid=fid, name=name.rstrip(":"): self.remove_folder(fid, name),
                         kind="danger")
                rm.pack(side="left", padx=(4, 0))
                self.folder_btns.append((rm, self.game not in self.sessions))
        r = tk.Frame(f, bg=T["face"])
        r.pack(fill="x")
        add = Btn(r, "Add folder…", self.add_folder)
        add.pack(side="left")
        label(r, "Games that keep saves in more than one place can sync each of them.", muted=True).pack(
            side="left", padx=8)
        self.folder_btns.append((add, bool(self._local_path())))
        self._update_controls()

    def choose_folder_menu(self, fid, btn):
        m = menu(self) if theme.novel() else tk.Menu(self, tearoff=0, bg=C["panel2"], fg=C["fg"],
                                                    activebackground=C["sel"], activeforeground=C["fg"])
        if not fid:
            m.add_command(label="Find automatically", command=lambda: self.find_saves(self.game, explicit=True))
        m.add_command(label="Browse…", command=lambda: self.browse_folder(fid))
        m.add_command(label="Type or paste a path…  (supports %USERPROFILE% etc.)",
                      command=lambda: self.type_folder(fid))
        m.add_separator()
        m.add_command(label="Choose a single file…  (e.g. an emulator's .srm in a shared saves folder)",
                      command=lambda: self.choose_file(fid))
        m.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())

    def _choose_folder_of(self, g):
        """From the Options menu: its page first, since choosing needs the game's cloud settings."""
        self.show_details(g)
        self.when_idle(lambda: self.browse_folder() if self.game == g else None)

    def _ask_folder(self, fid, title):
        cur = self._roots(self.game, self.cfg).get(fid)
        if folders.is_file_root(cur):
            cur = None if cur.made_up else str(Path(cur).parent)
        return filedialog.askdirectory(parent=self, title=title,
                                       initialdir=cur if cur and Path(cur).is_dir() else str(Path.home()))

    def browse_folder(self, fid=folders.MAIN):
        d = self._ask_folder(fid, f"Save folder for {self.game} on this PC")
        if d:
            self._as_folder(fid, lambda: self._set_local_path(d, fid))

    def type_folder(self, fid=folders.MAIN):
        cur = self._roots(self.game, self.cfg).get(fid)
        d = messagebox.askstring(
            "Save folder", "Full path of the save folder on this PC, e.g.\n"
            r"%USERPROFILE%\AppData\LocalLow\Studio\Game", parent=self,
            initialvalue="" if not cur or folders.is_file_root(cur) and cur.made_up else cur)
        if d and d.strip():
            p = os.path.expanduser(os.path.expandvars(d.strip().strip('"')))
            self._as_folder(fid, lambda: self._set_local_path(p, fid))

    # ------------------------------------------------- a save location that's one file
    def choose_file(self, fid=folders.MAIN):
        game, cfg = self.game, self.cfg
        cur = self._roots(game, cfg).get(fid)
        p = filedialog.askopenfilename(parent=self, title=f"Save file for {game} on this PC",
                                       initialdir=str(Path(cur).parent) if cur else str(Path.home()))
        if not p:
            return
        name = None if folders.registry_keys(cfg, fid) else folders.file_name(cfg, fid)
        if name:                                   # already a single file: just where it is on this PC
            self._set_local_path(p, fid)
            return
        name = Path(p).name
        ids = {x["id"] for x in folders.extra_folders(cfg)}
        others = [r for r in self.cloud_scan if folders.folder_of(r, ids) == fid
                  and r != folders.cloud_prefix(fid) + name]
        if others:
            self.tell("Save file", f"The cloud already has {len(others)} file(s) saved from this folder, so it "
                      "can't become a single file. Use Add folder… for the file instead, or delete the cloud "
                      "saves first.", "warning")
            return
        self._set_kind(fid, name, lambda: self._set_local_path(p, fid))

    def _as_folder(self, fid, then):
        """Choosing a folder for a save location that was a single file makes it a folder again."""
        if folders.file_name(self.cfg, fid):
            self._set_kind(fid, None, then)
        else:
            then()

    def _set_kind(self, fid, name, then):
        """Make a save location a single file (its cloud name) or a folder (None), for every PC."""
        game = self.game

        def work():
            cfg = self.backend.get_game_config(game)
            folders.set_file_name(cfg, fid, name)
            self.backend.set_game_config(game, cfg)
            return cfg

        def done(cfg):
            self.log(f"{game}: save location is now " + (f"a single file ({name})" if name else "a folder"))
            if game == self.game:
                self.cfg = cfg
                then()
        self.run_bg("Saving the save location", work, done)

    def _overlapping(self, d, fid):
        """Another save folder of this game that is, contains or is inside `d` (they'd sync the same files)."""
        return next((p for f, p in self._roots(self.game, self.cfg).items()
                     if f != fid and p and folders.overlaps(p, d)), None)

    def _set_local_path(self, d, fid=folders.MAIN):
        d = str(Path(d))
        other = self._overlapping(d, fid)
        if other:
            messagebox.showerror("Save folder", f"{d}\noverlaps another save folder of this game:\n{other}",
                                 parent=self)
            return
        g = self.settings.game(self.game)
        if fid:
            paths = g.setdefault("folders", {})
            if paths.get(fid) != d:     # new folder → forget its part of the previous sync baseline
                pre = folders.cloud_prefix(fid)
                g["base"] = {k: v for k, v in g.get("base", {}).items() if not k.startswith(pre)}
            paths[fid] = d
        else:
            if g.get("local_path") != d:
                g["base"] = {}            # new folder → forget the previous sync baseline
            g["local_path"] = d
        g.pop("find_declined", None)
        self.settings.save()
        self.log(f"{self.game}: save folder on this PC set to {d}")
        self._layout_grid()
        self._render_header()
        self._update_controls()
        self.refresh_diff(share={fid: d})

    def add_folder(self):
        game = self.game
        d = self._ask_folder(None, f"Another save folder for {game} on this PC")
        if not d:
            return
        d = str(Path(d))
        other = self._overlapping(d, None)
        if other:
            messagebox.showerror("Add folder", f"{d}\noverlaps another save folder of this game:\n{other}",
                                 parent=self)
            return
        name = messagebox.askstring("Add folder", "Name for this folder (every PC sees it under this name):",
                                      parent=self, initialvalue=Path(d).name)
        if not name or not name.strip():
            return

        def work():
            cfg = self.backend.get_game_config(game)
            fid = folders.new_id(cfg)
            cfg["folders"] = folders.extra_folders(cfg) + [{"id": fid, "name": name.strip()}]
            self.backend.set_game_config(game, cfg)
            return cfg, fid

        def done(r):
            cfg, fid = r
            self.log(f"{game}: added save folder “{name.strip()}”")
            if game == self.game:
                self.cfg = cfg
                self._set_local_path(d, fid)
        self.run_bg("Adding folder", work, done)

    def remove_folder(self, fid, name):
        game = self.game
        pre = folders.cloud_prefix(fid)
        n = sum(1 for r in self.cloud_scan if r.startswith(pre))
        if not messagebox.askyesno(
                "Remove folder", f"Stop syncing “{name}” for {game} on every PC?\n\n"
                f"Its {n} cloud file(s) are deleted"
                + (" (to the Google Drive trash)" if self.backend.kind == "gdrive" else "")
                + ". Files on this PC are not touched.", icon="warning", parent=self):
            return

        def work():
            cfg = self.backend.get_game_config(game)
            cfg["folders"] = [x for x in folders.extra_folders(cfg) if x["id"] != fid]
            self.backend.set_game_config(game, cfg)
            for rel in self.backend.list_files(game):
                if rel.startswith(pre):
                    self.backend.delete(game, rel)

        def done(_):
            gs = self.settings.game(game)
            (gs.get("folders") or {}).pop(fid, None)
            gs["base"] = {k: v for k, v in gs.get("base", {}).items() if not k.startswith(pre)}
            self.settings.save()
            self.log(f"{game}: removed save folder “{name}”")
            if game == self.game:
                self.refresh_diff()
        self.run_bg("Removing folder", work, done)

    def _scan(self, game, share=None):
        """(cloud config, this PC's files, cloud files). Also shares where this PC's save folders are (`share`:
        {folder id: path} just chosen here), and uses the places other PCs shared for folders not set here."""
        cfg = self.backend.get_game_config(game)
        roots = self._roots(game, cfg)
        found = self._shared_folders(game, cfg)
        if found:
            self.q.put(("folders_found", game, found))    # handled before this scan's result
            roots.update(found)
        changed = self._share_where(cfg, share or {})
        changed = self._share_where(cfg, {f: p for f, p in roots.items() if p}, replace=False) or changed
        if changed:                                       # also when set up before folders were shared
            try:
                self.backend.set_game_config(game, cfg)
            except Exception as ex:
                self.log_ts(f"{game}: couldn't share where the save folder is: {ex}")
        errors: list = []
        local = folders.scan_local(roots, errors)
        for e in errors:
            self.log_ts(f"Could not read {e}  (is the game still running?)")
        cloud = self.backend.list_files(game)
        return cfg, local, cloud

    def refresh_diff(self, share=None):
        if not self.game:
            return
        game = self.game
        if self.backend is None:                # offline: nothing to compare with
            self.summary_lbl.configure(text="Not connected to the cloud, so the saves can't be compared now.")
            return
        self.run_bg(f"Comparing {game}", lambda: self._scan(game, share),
                    lambda r: self._apply_scan(game, r))

    def _apply_scan(self, game, res):
        self._remember_mine(game, res[0].get("mine"))
        self._remember_cfg(game, res[0])
        if game != self.game:
            return
        self.cfg, self.local_scan, self.cloud_scan = res
        self._scanned = True
        self.cfg.setdefault("excludes", [])
        self._render_folders()
        self._render_excludes()
        self.render_diff()

    def render_diff(self):
        if not self.game or not self._scanned:      # not compared yet: no files doesn't mean there are none
            return
        self.diff = self._diff(self.game, self.cfg, self.local_scan, self.cloud_scan)
        if self._local_path():
            self._set_state(self.game, self._state_from(self.diff))
        self.tree.delete(*self.tree.get_children())
        self.entries = {}
        names = {folders.cloud_prefix(x["id"]): x.get("name") or x["id"] for x in folders.extra_folders(self.cfg)}
        for e in self.diff:
            if (e.status == SAME and not self.show_same.get()) or \
               (e.status == EXCLUDED and not self.show_excl.get()):
                continue
            l, c = e.local, e.cloud
            tags = [e.status]
            hint = e.hint
            if e.changed_side == "both":
                tags.append("conflict")
                hint = "⚠ " + hint
            pre = next((p for p in names if e.path.startswith(p)), "")
            shown = f"[{names[pre]}]  {e.path[len(pre):]}" if pre else e.path
            self.tree.insert("", "end", iid=e.path, text="  " + shown, tags=tags, values=(
                STATUS_LABEL[e.status], human_size(l.size) if l else "—", fmt_time(l.mtime) if l else "",
                human_size(c.size) if c else "—", fmt_time(c.mtime) if c else "", hint))
            self.entries[e.path] = e
        cnt = Counter(e.status for e in self.diff)
        inc = [e for e in self.diff if e.status != EXCLUDED]
        lsum = sum(e.local.size for e in inc if e.local)
        csum = sum(e.cloud.size for e in inc if e.cloud)
        ndiff = cnt[CHANGED] + cnt[LOCAL_ONLY] + cnt[CLOUD_ONLY] + cnt[UNREADABLE]
        state = "In sync ✓" if ndiff == 0 and inc else (f"{ndiff} difference(s)" if inc else "No files yet")
        self.summary_lbl.configure(text=(
            f"This PC {sum(1 for e in inc if e.local)} files, {human_size(lsum)}   ·   "
            f"Cloud {sum(1 for e in inc if e.cloud)} files, {human_size(csum)}   ·   "
            f"{cnt[EXCLUDED]} excluded   ·   {state}"))
        self._render_sides()

    def _render_sides(self):
        """This PC's and the cloud's saves side by side: when each was last changed, and which is ahead."""
        for lb, name, side in zip(self.side_lbls, ("This PC", "Cloud"), ("local", "cloud")):
            found = [f for e in self.diff if e.status != EXCLUDED and (f := getattr(e, side))]
            newest = max((f.mtime for f in found), default=0)
            lb.configure(text=f"{name}:   " + (f"{fmt_time(newest)}" if newest else "no saves" if self._scanned else "…"))
        way = auto_direction(self.diff) if self._scanned else None
        text, color = {"up": ("▶", "#8a5a00"), "down": ("◀", "#1f4fbf"), "ask": ("≠", "#b3261e")}.get(
            way, ("=", "#1d7a2e"))
        self.side_mark.configure(text=text if self._scanned else "", bg=color if self._scanned else T["face"])

    def on_tree_double(self, ev):
        iid = self.tree.identify_row(ev.y)
        if iid in self.entries:
            self.show_file_diff(self.entries[iid])

    def on_tree_menu(self, ev):
        iid = self.tree.identify_row(ev.y)
        if iid not in self.entries or self.busy:
            return
        self.tree.selection_set(iid)
        e = self.entries[iid]
        m = self.menu
        m.delete(0, "end")
        m.add_command(label="Compare contents…", command=lambda: self.show_file_diff(e))
        m.add_separator()
        hits = matching_patterns(e.path, self.cfg.get("excludes", []))
        if e.status == EXCLUDED:
            if hits:                # else: its folder isn't set on this PC
                m.add_command(label=f"Stop excluding (remove {', '.join(hits)})",
                              command=lambda: self._save_excludes(
                                  [p for p in self.cfg["excludes"] if p not in hits]))
        else:
            m.add_command(label="Exclude this file", command=lambda: self.add_excludes(
                ["/" + escape_pattern(e.path)]))
            if "/" in e.path:
                parent = e.path.rsplit("/", 1)[0]
                m.add_command(label=f"Exclude folder  {parent}/", command=lambda: self.add_excludes(
                    ["/" + escape_pattern(parent)]))
            ext = Path(e.path).suffix
            if ext:
                m.add_command(label=f"Exclude all *{ext} files",
                              command=lambda: self.add_excludes(["*" + escape_pattern(ext)]))
        root = folders.folder_root(self._roots(self.game, self.cfg), e.path)
        if e.local and not (folders.is_file_root(root) and root.made_up):
            m.add_separator()
            m.add_command(label="Show in folder",
                          command=lambda: open_in_explorer(folders.local_file(self._roots(self.game, self.cfg),
                                                                              e.path)[1]))
        m.tk_popup(ev.x_root, ev.y_root)

    def show_file_diff(self, e):
        game, roots = self.game, self._roots(self.game, self.cfg)

        def work():
            cloud = self.backend.read_bytes(game, e.path) if e.cloud else None
            local = folders.local_file(roots, e.path)[1].read_bytes() if e.local else None
            return cloud, local
        self.run_bg(f"Loading {e.path}", work, lambda r: DiffWindow(self, e, r[0], r[1]))

    def _render_excludes(self):
        self.excl_list.delete(0, "end")
        for p in self.cfg.get("excludes", []):
            self.excl_list.insert("end", f"  {p}")
        self._render_excl_btn()

    def add_excludes(self, pats):
        ex = list(self.cfg.get("excludes", []))
        new = [p for p in pats if p and p not in ex]
        if new:
            self._save_excludes(ex + new)

    def _save_excludes(self, ex):
        game = self.game
        def work():
            cfg = self.backend.get_game_config(game)
            cfg["excludes"] = ex
            self.backend.set_game_config(game, cfg)
            return cfg

        def done(c):
            self.log(f"{game}: exclusions saved ({len(ex)} rule(s))")
            if game == self.game:
                self.cfg = c
                self._render_excludes()
                self.render_diff()
        self.run_bg("Saving exclusions", work, done)

    def _rel_to_root(self, p):
        roots = self._roots(self.game, self.cfg)
        rel = folders.to_cloud_rel(roots, p)
        if rel is None:
            messagebox.showerror("Exclusions", f"{p}\nis not inside a save folder of this game:\n"
                                 + "\n".join(r for r in roots.values() if r), parent=self)
        return rel or None

    def exclude_pick_file(self):
        files = filedialog.askopenfilenames(parent=self, title="Files to exclude",
                                            initialdir=self._local_path())
        rels = [r for r in (self._rel_to_root(f) for f in files) if r]
        self.add_excludes(["/" + escape_pattern(r) for r in rels])

    def exclude_pick_folder(self):
        d = filedialog.askdirectory(parent=self, title="Folder to exclude", initialdir=self._local_path())
        if d:
            rel = self._rel_to_root(d)
            if rel:
                self.add_excludes(["/" + escape_pattern(rel)])

    def exclude_pattern(self):
        p = messagebox.askstring("Add pattern", "Pattern to exclude, e.g.  *.log   Cache   /Screenshots",
                                   parent=self)
        if p and p.strip():
            self.add_excludes([p.strip()])

    def exclude_remove(self):
        sel = set(self.excl_list.curselection())
        if sel:
            self._save_excludes([p for i, p in enumerate(self.cfg.get("excludes", [])) if i not in sel])
