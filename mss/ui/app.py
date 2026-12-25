"""The main window. Its features live in mixins: library, details, artwork, play and sync."""
from __future__ import annotations

import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import ttk

from .. import APP_TITLE, applog, instance, storage, updater
from ..core import folders, registry, scan
from ..core.diff import UNREADABLE, auto_direction, compute_diff
from ..core.playtime import aggregate_stats
from ..core.settings import Settings
from .. import launcher
from ..discord import DiscordPresence
from ..paths import ASSETS, PortableError, app_dir
from . import boxes as messagebox
from .artwork import ArtworkMixin
from .details import DetailsMixin
from .fullscreen import FullscreenMixin
from .history import HistoryMixin
from .dialogs.settings import SettingsDialog
from .info import InfoMixin
from .keysync import KeySyncMixin
from .library import LibraryMixin
from .mine import MineMixin
from .novel import NovelMixin
from .play import PlayMixin
from .savefind import SaveFindMixin
from .sync import CHECK_EVERY_MS, SyncMixin
from . import frameless, theme
from .theme import SMALL, UI, UIB, WIN, T
from .tray import TrayMixin
from .fs_add import FsAddMixin
from .fs_keyboard import FsKeyboardMixin
from .fs_settings import FsSettingsMixin
from .fs_stats import FsStatsMixin
from .fs_themes import FsThemesMixin
from .update import UpdateMixin
from .widgets import Btn, _mix, field_colors, load_photo, menu, open_in_explorer, sunken_label, window

try:
    from PIL import ImageTk
    from . import theme_art
except Exception:            # Pillow missing: plain gradient banner, no mascot resizing
    ImageTk = theme_art = None

TAGLINE = {"classic": "Your games, your saves, every PC — press Play and the dream picks up where you left off.",
           "novel": "Okaeri! Your saves are waiting.",
           "sakura": "Okaeri! ♥  Your games and your saves have been waiting for you, on every PC."}
RECONNECT_MS = 60 * 1000     # while offline, how often to try the cloud again


class App(NovelMixin, LibraryMixin, DetailsMixin, ArtworkMixin, InfoMixin, KeySyncMixin, MineMixin, PlayMixin, SyncMixin,
          SaveFindMixin, FullscreenMixin, FsKeyboardMixin, FsAddMixin, FsStatsMixin, FsSettingsMixin, FsThemesMixin,
          HistoryMixin, TrayMixin, UpdateMixin, tk.Tk):
    def __init__(self, start_minimized=False, start_fullscreen=False):
        super().__init__()
        self.settings = Settings()
        theme.use(self.settings.data.get("look"))
        self.title(APP_TITLE)
        self.geometry("1360x900")
        self.minsize(1080, 740)
        self.configure(bg=T["desk"])

        self._load_icons()
        self._apply_window_icon(None)

        scan.load_cache(app_dir() / "hashes.json")
        self.settings.data.setdefault("art_cache", {})
        self.settings.data.setdefault("info_cache", {})
        self.settings.data.setdefault("mine_cache", {})       # your status / tags / notes per game (core/mine.py)
        self.settings.data.setdefault("mine_unsent", [])      # games whose changes couldn't be saved to the cloud
        self.backend = None
        self.offline = False                    # the last try to connect failed for lack of internet
        self._reconnect_job = None
        self.all_games: list[str] = []
        self.games: list[str] = []
        self.game: str | None = None          # the selected game, shown on top (None only without any games)
        self.details_open = False             # its saves, notes and settings show instead of the library
        self._scanned = False                 # its saves were compared: cfg, the scans and diff below are its
        self.cfg: dict = {"excludes": []}
        self.local_scan: dict = {}
        self.cloud_scan: dict = {}
        self.diff: list = []
        self.entries: dict = {}
        self.stats_all: dict = aggregate_stats([{"games": self.settings.data.get("my_stats", {})}])
        self.sessions: dict = {}
        self.discord = DiscordPresence(log=self.log_ts)     # the game being played, in the Discord status
        self.busy = False
        self.q: queue.Queue = queue.Queue()
        self.art_q: queue.Queue = queue.Queue()
        self.info_q: queue.Queue = queue.Queue()
        self.state_q: queue.Queue = queue.Queue()
        self.mine_q: queue.Queue = queue.Queue()
        self._mine_pending: dict = {}           # game -> changes of its notes etc. not yet written to the cloud
        self._show_choices: dict = {"": "All games"}
        self._info_pending: set = set()         # games whose info is being reloaded
        self._state_times: dict = {}            # game -> when its sync state was last set
        self.photos: dict = {}
        self._tile_games: dict = {}
        self._jobs: dict = {}
        self._banner_img = self._mascot_img = self._hero_img = None
        self.fs_on = False                      # fullscreen mode (ui/fullscreen.py) is showing
        self._fs_prompts: list = []             # questions open in it, innermost last

        self._style()
        self._build()
        self.load_mascot()
        self._start_tray()
        self._show_saved_library()             # right away, and all there is while offline
        threading.Thread(target=self._art_worker, daemon=True).start()
        threading.Thread(target=self._info_worker, daemon=True).start()
        threading.Thread(target=self._mine_worker, daemon=True).start()
        threading.Thread(target=self._watch_games, daemon=True).start()
        threading.Thread(target=self._state_worker, daemon=True).start()
        self.after(CHECK_EVERY_MS, self._periodic_state_check)
        self.after(100, self._poll)
        self.after(300, self.connect)
        self.after(5000, self._auto_check_updates)
        self.bind("<F11>", lambda e: self.toggle_fullscreen())
        if start_fullscreen or self.settings.data.get("start_fullscreen"):
            self.enter_fullscreen()
        if start_minimized:
            self.minimize()

    def _load_icons(self):
        if theme.pink() and theme_art is not None:
            self.icon16, self.icon32 = (ImageTk.PhotoImage(theme_art.icon_image(n)) for n in (16, 32))
        else:
            self.icon16, self.icon32 = (tk.PhotoImage(file=str(ASSETS / f"icon{n}.png")) for n in (16, 32))

    def set_look(self, look):
        """Change the look of the whole app (a key of theme.LOOKS) at once: the window is built again in its
        colours, showing what it showed before. Other open windows of the app are closed."""
        if look == theme.look():
            return
        if self.busy:
            self.tell(APP_TITLE, "Please wait for the current task to finish.")
            return
        if self.game in self.all_games:         # what was typed but not saved yet is in widgets that go away now
            self._save_typed()
        self.settings.data["look"] = theme.use(look)
        self.settings.save()
        query, signin = self.search_var.get(), bool(self.signin_btn.winfo_manager())
        opened, scanned = self.details_open, self._scanned
        for job in [*self._jobs.values(), self._tick_job]:      # drawings waiting to happen on the old widgets
            self.after_cancel(job)
        self._jobs.clear()
        for w in self.winfo_children():
            if w is not self._fs_c:
                w.destroy()
        self.photos.clear()
        if not theme.novel():
            frameless.extend(self, False)
        self._hero_key = self._wallpaper = None
        self._fs_forget_pictures()
        self.details_open = False
        self.configure(bg=T["desk"])
        self._load_icons()
        self._style()
        self._build()
        self.load_mascot()
        self.refresh_tray_icon()
        self.refresh_tray_menu()
        self._set_backend_desc(self._backend_desc)
        if signin:
            self.signin_btn.pack(side="right", padx=(4, 0), before=self.settings_btn)
        if self.update_info:
            self.update_btn.configure(text=f"Update to {self.update_info['tag']}")
            self.update_btn.pack(side="right", padx=(4, 0), before=self.settings_btn)
        self._refresh_show_box()
        self.search_var.set(query)              # lays the covers out again
        self._render_header()
        if opened and self.game:
            self._open_details()
        if scanned:
            self._render_excludes()
            self.render_diff()
        self._size_hero()
        self._update_controls()
        if self.fs_on:
            tk.Misc.lift(self._fs_c)
            self._fs_c.focus_set()
            self._fs_refresh()

    def _apply_window_icon(self, photo):
        ico = ASSETS / ("icon_sakura.ico" if theme.pink() else "icon.ico")
        if WIN and ico.is_file():
            try:
                self.iconbitmap(default=str(ico))
            except tk.TclError:
                pass
        self.iconphoto(True, photo or self.icon32)

    def _style(self):
        self.option_clear()                     # what another look had set
        self.option_add("*Font", UI)
        if theme.novel():
            from . import novel_kit
            novel_kit.style(self)
            return
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=T["face"], foreground=T["ink"], font=UI, bordercolor=T["shadow"],
                    lightcolor=T["hi"], darkcolor=T["shadow"], troughcolor=T["trough"], focuscolor=T["face"])
        s.configure("Treeview", background=T["field"], fieldbackground=T["field"], foreground=T["ink"],
                    rowheight=22, borderwidth=0, font=UI)
        s.configure("Treeview.Heading", background=T["face"], foreground=T["ink"], relief="raised",
                    borderwidth=2, padding=(4, 2), font=UI)
        s.map("Treeview.Heading", background=[("active", T["hover"])])
        s.map("Treeview", background=[("selected", T["navy"])], foreground=[("selected", T["hi"])])
        s.configure("TNotebook", background=T["face"], borderwidth=0, tabmargins=(2, 4, 2, 0))
        s.configure("TNotebook.Tab", background=T["face"], foreground=T["ink"], padding=(12, 3),
                    borderwidth=2, lightcolor=T["hi"], bordercolor=T["shadow"], font=UI)
        s.map("TNotebook.Tab", background=[("selected", T["face"])], expand=[("selected", (2, 2, 2, 0))],
              font=[("selected", UIB)])
        s.configure("TCombobox", fieldbackground=T["field"], background=T["face"], arrowcolor=T["ink"])
        s.map("TCombobox", fieldbackground=[("readonly", T["field"])], foreground=[("readonly", T["ink"])],
              selectbackground=[("readonly", T["field"])], selectforeground=[("readonly", T["ink"])])
        for o in ("Vertical", "Horizontal"):
            s.configure(f"{o}.TScrollbar", background=T["face"], troughcolor=T["scroll"], arrowcolor=T["ink"],
                        bordercolor=T["shadow"], lightcolor=T["hi"], darkcolor=T["shadow"], arrowsize=15)
            s.map(f"{o}.TScrollbar", background=[("active", T["face"])])

    def _field(self, parent, **kw):
        return field_colors(**kw)

    def _debounce(self, key, ms, fn):
        if key in self._jobs:
            self.after_cancel(self._jobs[key])
        self._jobs[key] = self.after(ms, fn)

    def _build(self):
        if theme.novel():
            self._build_novel()
            return
        self._build_taskbar()
        self.desk = tk.Frame(self, bg=T["desk"])
        self.desk.pack(fill="both", expand=True)
        self.desk.columnconfigure(0, weight=1)
        self.desk.rowconfigure(0, weight=1)
        content = tk.Frame(self.desk, bg=T["desk"])
        content.grid(row=0, column=0, sticky="nsew", padx=16, pady=(14, 10))
        self.mascot_lbl = tk.Label(self.desk, bg=T["desk"], bd=0, cursor="hand2")
        self.mascot_lbl.bind("<Button-1>", lambda e: self.about())

        def toggle_max():
            try:
                self.state("normal" if self.state() == "zoomed" else "zoomed")
            except tk.TclError:
                self.attributes("-zoomed", not self.attributes("-zoomed"))
        top, _bar, body = window(content, APP_TITLE, self.icon16,
                                 [("_", self.minimize), ("□", toggle_max), ("×", self.destroy)])
        top.pack(fill="both", expand=True)

        mb = tk.Frame(body, bg=T["face"])
        mb.pack(fill="x")
        for name, items in (("File", [("Add game…", self.new_game), ("Settings…", self.open_settings),
                                      None, ("Exit", self.destroy)]),
                            ("View", [("Library", self.show_library), ("Refresh library", self.reload_games),
                                      ("Playtime stats…", self.open_stats),
                                      ("Fullscreen mode   F11", self.enter_fullscreen),
                                      None, ("Open backups folder", self.open_backups)]),
                            ("Help", [("Log…", self.open_log), ("Check for updates…", self.check_updates_now),
                                      ("About Mare Save Sync", self.about)])):
            m = menu(self)
            for it in items:
                if it is None:
                    m.add_separator()
                else:
                    m.add_command(label=it[0], command=lambda f=it[1]: f() if not self.busy else None)
            tk.Menubutton(mb, text=name, menu=m, bg=T["face"], fg=T["ink"], activebackground=T["navy"],
                          activeforeground=T["hi"], font=UI, padx=7, pady=1, relief="flat").pack(side="left")

        self._build_library_bar(mb)

        bf = tk.Frame(body, bg=T["face"], relief="sunken", bd=2)
        bf.pack(fill="x", pady=(4, 0))
        self.banner = tk.Canvas(bf, width=200, height=66, highlightthickness=0, bd=0, bg=T["t1"])
        self.banner.pack(fill="x")
        self.banner.bind("<Configure>", lambda e: self._debounce("banner", 120, self._draw_banner))

        st = tk.Frame(body, bg=T["face"])
        st.pack(side="bottom", fill="x", pady=(5, 0))
        self.status = sunken_label(st, "Ready", width=36)
        self.status.pack(side="left")
        self.count_lbl = sunken_label(st, "", width=12)
        self.count_lbl.pack(side="left", padx=3)
        self.settings_btn = Btn(st, "Settings…", self.open_settings)
        self.settings_btn.pack(side="right", padx=(4, 0))
        self.backend_lbl = sunken_label(st, "Not connected", width=1)      # a long folder name is cut, not the buttons
        self.backend_lbl.pack(side="left", fill="x", expand=True)
        self.signin_btn = Btn(st, "Sign in with Google", lambda: self.connect(interactive=True), kind="default")
        self.update_btn = Btn(st, "Update", self.install_update, kind="default")    # shown when one is found

        # the selected game on top; below it the library, or that game's saves, notes and settings
        self.main_area = tk.Frame(body, bg=T["face"])
        self.main_area.pack(fill="both", expand=True, pady=(4, 0))
        self.main_area.bind("<Configure>", lambda e: self._size_hero())
        self._build_hero(self.main_area)
        self.lib_view = self._build_library(self.main_area)
        self.det_view = self._build_details(self.main_area)
        self.lib_view.pack(fill="both", expand=True)
        self._render_strip()
        self._update_controls()

    def _build_taskbar(self):
        tb = tk.Frame(self, bg=T["face"], relief="raised", bd=2)
        tb.pack(side="bottom", fill="x")
        self.start_btn = Btn(tb, " Start", self._start_menu, image=self.icon16, compound="left",
                             font=UIB, padx=6)
        self.start_btn.pack(side="left", padx=2, pady=2)
        tk.Frame(tb, bg=T["shadow"], width=2).pack(side="left", fill="y", padx=4, pady=3)
        tk.Label(tb, text=" " + APP_TITLE, image=self.icon16, compound="left", bg=T["trough"], fg=T["ink"],
                 font=UIB, relief="sunken", bd=2, padx=8, anchor="w", width=180).pack(side="left", pady=2)
        self.task_game = tk.Label(tb, text="", bg=T["face"], fg=T["ink"], font=UI, relief="raised", bd=2,
                                  padx=8, anchor="w")
        self.clock = sunken_label(tb, "", padx=10)
        self.clock.pack(side="right", padx=2, pady=2)
        self._tick()

    def _tick(self):
        self.clock.configure(text=time.strftime("%I:%M %p").lstrip("0"))
        self._fs_refresh()
        self._tick_job = self.after(15000, self._tick)

    def _start_menu(self):
        m = menu(self)
        m.add_command(label="Add game…", command=self.new_game)
        recent = self.recent_games(6)
        if recent:
            m.add_separator()
            for g in recent:
                m.add_command(label=f"▶  {g}", command=lambda g=g: self.play(g))
        m.add_separator()
        m.add_command(label="Playtime stats…", command=self.open_stats)
        m.add_command(label="Fullscreen mode", command=self.enter_fullscreen)
        m.add_command(label="Settings…", command=self.open_settings)
        m.add_command(label="Open backups folder", command=self.open_backups)
        if self.update_info:
            m.add_command(label=f"Update to {self.update_info['tag']}…", command=self.install_update)
        m.add_command(label="About Mare Save Sync", command=self.about)
        m.add_separator()
        m.add_command(label="Exit", command=self.destroy)
        m.update_idletasks()
        m.tk_popup(self.start_btn.winfo_rootx(), self.start_btn.winfo_rooty() - m.winfo_reqheight())

    def _draw_banner(self):
        c = self.banner
        w, h = c.winfo_width(), c.winfo_height()
        c.delete("all")
        if theme_art is not None:
            self._banner_img = ImageTk.PhotoImage(theme_art.render_banner(w, h, APP_TITLE))
            c.create_image(0, 0, image=self._banner_img, anchor="nw")
        else:
            for i in range(48):
                c.create_rectangle(w * i / 48, 0, w * (i + 1) / 48 + 1, h, width=0,
                                   fill=_mix(T["banner1"], T["banner2"], i / 47))
            c.create_text(w // 2, int(h * 0.36), text=APP_TITLE, fill=T["hi"], font=(UI[0], 18, "bold"))
        c.create_text(w // 2, int(h * 0.78), fill=T["banner_ink"], font=SMALL,
                      text=TAGLINE[theme.look()])

    def load_mascot(self):
        if theme.novel():
            self._load_heroine()
            return
        s = self.settings.data
        p = s.get("mascot_path")
        self._mascot_img = None
        if p and Path(p).is_file():
            try:
                self._mascot_img = load_photo(p, 220, 440)
                self.mascot_lbl.configure(image=self._mascot_img)
                self.mascot_lbl.grid(row=0, column=1, sticky="se", padx=(0, 10), pady=(0, 4))
                if s.get("mascot_icon"):
                    self._mascot_icon = load_photo(p, square=64)
                    self._apply_window_icon(self._mascot_icon)
                else:
                    self._apply_window_icon(None)
                return
            except Exception as ex:
                self.log(f"Could not load mascot image: {ex}")
        self.mascot_lbl.grid_remove()
        self._apply_window_icon(None)

    def open_backups(self):
        d = app_dir() / "backups"
        d.mkdir(exist_ok=True)
        open_in_explorer(d)

    def open_stats(self):
        from .dialogs.stats_window import StatsWindow
        if getattr(self, "_stats_win", None) is not None and self._stats_win.winfo_exists():
            self._stats_win.destroy()               # open afresh: the numbers may have changed
        self._stats_win = StatsWindow(self)

    def open_log(self):
        from .dialogs.log_window import LogWindow
        if getattr(self, "_log_win", None) is not None and self._log_win.winfo_exists():
            self._log_win.reload()
            self._log_win.lift()
        else:
            self._log_win = LogWindow(self)

    def about(self):
        messagebox.showinfo(f"About {APP_TITLE}", f"{APP_TITLE}  {updater.current_text()}\n\n"
                            "A small game launcher that keeps your saves and playtime in sync across PCs "
                            "through Google Drive.\n\nCover art: SteamGridDB.\n"
                            "Fonts: Pixelify Sans, Zen Maru Gothic, Kaisei Decol (SIL Open Font License).", parent=self)

    _backend_desc = "Not connected"

    def log(self, msg: str):
        applog.log.info(msg)

    def report_callback_exception(self, exc, val, tb):
        """An error in a Tk callback (a button, a timer, …): to the log file, which the windowed exe can show."""
        applog.log.error("Unexpected error", exc_info=(exc, val, tb))
        self.status.configure(text="Unexpected error (see Help → Log…)")
        super().report_callback_exception(exc, val, tb)

    def log_ts(self, msg: str):
        self.q.put(("log", msg))

    def note(self, msg):
        self.log(msg)
        self.status.configure(text=msg if len(msg) < 60 else msg[:57] + "…")
        if self.fs_on:
            self._fs_toast(msg)
        self.after(6000, lambda: self.status.configure(text="Ready") if not self.busy else None)

    def run_bg(self, label_, fn, done=None, failed=None):
        if self.busy:
            self.tell(APP_TITLE, "Please wait for the current task to finish.")
            return
        self._set_busy(True, label_)

        def worker():
            try:
                self.q.put(("done", done, fn()))
            except Exception as ex:
                self.q.put(("error", label_, ex, traceback.format_exc(), failed))
        threading.Thread(target=worker, daemon=True).start()

    def when_idle(self, fn):
        if self.busy:
            self.after(700, lambda: self.when_idle(fn))
        else:
            fn()

    def _poll(self):
        # Scheduled first: a handler may wait for an answer to a fullscreen question, and the controller's
        # presses that answer it arrive through this queue (they'd never be read if this waited for it).
        self.after(100, self._poll)
        try:
            while True:
                item = self.q.get_nowait()
                kind = item[0]
                if kind == "log":
                    self.log(item[1])
                elif kind == "art":
                    self._remember_art(item[1], item[2])
                elif kind == "info":
                    self._remember_info(item[1], item[2])
                elif kind == "mine":
                    self._remember_mine(item[1], item[2])
                elif kind == "mine_saved":
                    self._mine_saved(item[1], item[2])
                elif kind == "tray":
                    self._tray_event(item[1])
                elif kind == "game_detected":
                    self._on_game_detected(item[1], item[2])
                elif kind == "outside_checked":
                    self._on_outside_checked(*item[1:])
                elif kind == "catch_up":
                    self._catch_up(item[1])
                elif kind == "game_end":
                    self._on_game_end(*item[1:])
                elif kind == "folders_found":
                    self._adopt_folders(item[1], item[2])
                elif kind == "update":
                    self._on_update_info(item[1])
                elif kind == "state":
                    self._set_state(item[1], item[2], since=item[3])
                elif kind == "cloud_newer":
                    self._announce_cloud_newer(item[1])
                elif kind == "status":
                    if self.busy:
                        self.status.configure(text=item[1])
                    continue
                elif kind == "pad":
                    self._fs_input(item[1])
                    continue                    # fullscreen mode has redrawn already
                elif kind == "fsbg":
                    self._fs_bg_ready(item[1], item[2])
                elif kind == "instance":
                    self._on_instance(item[1])
                elif kind == "done":
                    self._set_busy(False)
                    if item[1]:
                        try:
                            item[1](item[2])
                        except Exception as ex:
                            self.log(f"Error: {ex}")
                            applog.log.error("Error after a background task", exc_info=True)
                else:
                    _, label_, ex, tb, failed = item
                    self._set_busy(False)
                    if label_ == "Connecting" and storage.is_offline_error(ex):
                        applog.log.info(f"Offline: {ex}")    # tried again every minute: keep the log short
                    else:
                        print(tb, file=sys.stderr)
                        applog.log.error(f"{label_} failed:\n{tb.rstrip()}")
                    if failed:
                        failed(ex)
                    else:
                        self.tell(f"{label_} failed", str(ex), "error")
                if kind != "log":
                    self._fs_refresh()
        except queue.Empty:
            pass

    def _set_busy(self, busy, label_=""):
        self.busy = busy
        self.status.configure(text=f"{label_}…" if busy else "Ready")
        self.configure(cursor="watch" if busy else "")
        self._update_controls()
        self._fs_refresh()

    def _update_controls(self):
        connected = self.backend is not None and not self.busy
        g = self.game
        has_game = connected and g is not None
        has_path = has_game and bool(self._local_path())
        on = lambda b, ok: b.state(["!disabled"] if ok else ["disabled"])  # noqa: E731
        on(self.new_btn, connected)
        on(self.reload_btn, connected or (self.offline and not self.busy))   # offline: tries to reconnect
        on(self.play_btn, g is not None and not self.busy)
        for b in (self.refresh_btn, self.clear_btn):
            on(b, has_game)
        for b in (self.up_btn, self.down_btn):
            on(b, has_path and g not in self.sessions)
        for b, ok in self.folder_btns:
            on(b, has_game and ok)
        self._render_strip()
        on(self.excl_btns[0], has_path)
        on(self.excl_btns[1], has_path)
        on(self.excl_btns[2], has_game)
        on(self.excl_btns[3], has_game)
        self._update_novel()

    def _local_path(self, g=None):
        g = g or self.game
        if not g:
            return None
        return self.settings.data.get("games", {}).get(g, {}).get("local_path")

    def _roots(self, g, cfg) -> dict:
        """{folder id: path on this PC or None} of every save folder of the game (see core/folders.py)."""
        roots = folders.local_roots(self.settings.data.get("games", {}).get(g, {}), cfg)
        if registry.WIN:
            roots.update({fid: registry.RegRoot(g, fid, keys) for fid in roots
                          if (keys := folders.registry_keys(cfg, fid))})
        return roots

    def _diff(self, g, cfg, local, cloud):
        gs = self.settings.data.get("games", {}).get(g, {})
        roots = self._roots(g, cfg)
        stray = folders.stray_in_file_roots(cloud, roots)
        if stray:
            cloud = {r: f for r, f in cloud.items() if r not in stray}
        return compute_diff(local, cloud, cfg.get("excludes", []), gs.get("base", {}),
                            {p: name for p, name in folders.unset_prefixes(gs, cfg).items()
                             if not roots.get(p[1:-1])})

    def _save_mirror(self):
        self.settings.data["mirror_deletes"] = self.mirror_var.get()
        self.settings.save()

    def _save_args(self):
        if self.game:
            text = self.args_var.get().strip()
            if text != self.settings.data["games"].get(self.game, {}).get("args", ""):
                self.settings.game(self.game)["args"] = text
                self.settings.save()

    def _save_cmd(self, key):
        """key: "before_cmd" or "after_cmd" (see core/commands.py)."""
        if self.game:
            text = self.cmd_vars[key].get().strip()
            if text != self.settings.data["games"].get(self.game, {}).get(key, ""):
                self.settings.game(self.game)[key] = text
                self.settings.save()

    def _save_auto(self):
        if self.game:
            self.settings.game(self.game)["auto_sync"] = self.auto_var.get()
            self.settings.save()

    def _set_state(self, g, state, since=None):
        """since: when a background check of the game started; its result is dropped if the state was set
        after that (e.g. by a sync that finished meanwhile)."""
        if since is not None and (self._state_times.get(g, 0) > since or g not in self.all_games):
            return
        self._state_times[g] = time.time()
        gs = self.settings.game(g)
        if gs.get("state") != state:
            gs["state"] = state
            self.settings.save()
        if self.game == g:
            self._render_strip()
        self._debounce("grid", 100, self._layout_grid)

    @staticmethod
    def _state_from(diff):
        """"synced", "cloud_newer" (only the cloud changed: Sync down / Play gets it), "changes" (only this PC
        changed: not uploaded yet, or files couldn't be read) or "conflict" (both, or unknown)."""
        quiet = "changes" if any(e.status == UNREADABLE for e in diff) else "synced"
        return {None: quiet, "down": "cloud_newer", "up": "changes"}.get(auto_direction(diff), "conflict")

    def _set_backend_desc(self, text):
        self._backend_desc = text
        self.backend_lbl.configure(text=text)

    def connect(self, interactive=False, announce=False):
        """interactive: may open Google sign-in in the browser. announce: tell the user if there's no internet
        (otherwise being offline only shows in the status bar, and it's tried again every minute)."""
        s = self.settings.data
        if s.get("backend") not in storage.NAMES:
            self.open_settings(first_run=True)
            return
        self.signin_btn.pack_forget()

        def work():
            if s["backend"] == "gdrive":
                b = storage.DriveBackend(storage.find_client_config(), app_dir() / "token.json",
                                          interactive=interactive)
            elif s["backend"] == "webdav":
                b = storage.DavBackend(s.get("webdav_url", ""), s.get("webdav_user", ""), s.get("webdav_password", ""))
            else:
                b = storage.FolderBackend(s.get("folder_root", ""))
            b = storage.Locked(b)
            return b, b.describe(), self._list_games(b), b.read_all_stats()

        def done(res):
            self.backend, desc, games, stats = res
            self.offline = False
            self._set_backend_desc(f"Connected  ·  {desc}")
            self.log(f"Connected to {desc}")
            self._merge_stats(stats)
            self._set_games(games)
            for g in games:
                self.fetch_meta(g)
            self.check_states()
            self.check_outside_games()

        def failed(ex):
            if self.backend is not None:
                return
            if storage.is_offline_error(ex):
                # no internet: keep going with this PC's library (shown from the last time it loaded) and try
                # again now and then. Games still play; their saves sync once the cloud is back.
                was_offline, self.offline = self.offline, True
                self._set_backend_desc("Offline  ·  saves will sync when you're back online")
                if not was_offline:
                    self.log("Offline: playing from this PC. Mare Save Sync will reconnect by itself.")
                if interactive or announce:
                    self.tell(APP_TITLE, "Couldn't reach the cloud. Check your internet connection.", "warning")
                self._schedule_reconnect()
                return
            self.tell("Connecting failed", str(ex), "error")
            if s.get("backend") == "gdrive":
                self._show_signed_out()
            else:
                self._set_backend_desc("Not connected")

        if s["backend"] == "gdrive" and not interactive and not (app_dir() / "token.json").is_file():
            self._show_signed_out()
            return
        if not self.offline:
            self._set_backend_desc("Waiting for Google sign-in in your browser…"
                                   if interactive and s["backend"] == "gdrive" else "Connecting…")
        self.run_bg("Connecting", work, done, failed)

    def _schedule_reconnect(self):
        if self._reconnect_job:
            self.after_cancel(self._reconnect_job)

        def retry():
            self._reconnect_job = None
            if self.backend is None and self.offline:
                self.when_idle(lambda: self.connect() if self.backend is None and self.offline else None)
        self._reconnect_job = self.after(RECONNECT_MS, retry)

    def _show_signed_out(self):
        self.backend = None
        self._set_backend_desc("Not signed in")
        self.signin_btn.pack(side="right", padx=(4, 0), before=self.settings_btn)
        self._update_controls()

    def open_settings(self, first_run=False):
        SettingsDialog(self, first_run)

    def _on_instance(self, msg):
        """Mare Save Sync was started again (see instance.py): show this one instead."""
        if msg.startswith("play "):           # a game's desktop shortcut
            self.play_from_shortcut(msg[5:])
        if msg in ("show", "fullscreen"):
            self.show_window()
        if msg == "fullscreen":
            self.enter_fullscreen()


def main():
    if updater.FINISH in sys.argv:             # this is a new version finishing its own update (see updater.py)
        i = sys.argv.index(updater.FINISH)
        updater.finish(sys.argv[i + 1:])
        return
    if WIN:
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MareSaveSync")
        except Exception:
            pass
    try:
        app_dir()                              # the portable exe refuses to keep data anywhere but its folder
    except PortableError as ex:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP_TITLE, str(ex), parent=root)
        root.destroy()
        return
    fullscreen = "--fullscreen" in sys.argv   # e.g. started by AnyFSE as the full screen experience's home app
    minimized = "--minimized" in sys.argv and not fullscreen
    i = sys.argv.index(launcher.PLAY_ARG) + 1 if launcher.PLAY_ARG in sys.argv else 0
    play = sys.argv[i].strip() if 0 < i < len(sys.argv) else ""   # a game's desktop shortcut
    minimized = minimized or (bool(play) and not fullscreen)       # the app waits in the tray while it plays
    if instance.send(f"play {play}" if play else "fullscreen" if fullscreen else "" if minimized else "show"):
        return                                 # it's already running and has been asked to show itself
    applog.setup()                             # only the running copy writes the log file
    launcher.refresh_startup()                # the folder may have moved since "Start with Windows" was set
    threading.Timer(15, updater.cleanup).start()   # after an update: the updater may still be closing
    app = App(start_minimized=minimized, start_fullscreen=fullscreen)
    instance.serve(lambda msg: app.q.put(("instance", msg)))
    if play:
        app.play_from_shortcut(play)
    app.mainloop()
