"""Settings and a game's save files in fullscreen mode, so a handheld doesn't need desktop mode for them.

☰ → Settings is a list: A switches a setting on or off, or types it with the on-screen keyboard (fs_keyboard.py).
A game's page has "More": its own options and Show save files, the file comparison of the desktop Saves tab as a
list (differences first); A on a file shows both sides and can exclude it. Up / down move, LB / RB page, B goes back.
"""
from __future__ import annotations

from .. import launcher, updater
from ..art import sources as art_sources
from ..info import format as info_format
from ..info import sources as info_sources
from ..core import mine
from ..core.diff import CHANGED, CLOUD_ONLY, EXCLUDED, LOCAL_ONLY, SAME, UNREADABLE
from ..core.playtime import fmt_play_long
from ..core.util import escape_pattern, fmt_time, human_size
from ..storage import NAMES as STORAGE_NAMES
from .fs_themes import ART_FITS
from .fs_themes import NAMES as THEME_NAMES
from .theme import FS, LOOKS, look

STATUS = {CHANGED: ("Different", "amber"), LOCAL_ONLY: ("▲  Only on this PC", "blue"),
          CLOUD_ONLY: ("▼  Only in cloud", "blue"), SAME: ("Same", "button"),
          EXCLUDED: ("Excluded", "button"),
          UNREADABLE: ("Can't be read", "red")}
ORDER = {UNREADABLE: 0, CHANGED: 0, LOCAL_ONLY: 1, CLOUD_ONLY: 1, SAME: 2, EXCLUDED: 3}


def _short(text, n=34):
    """A command for a menu line: "none", or the start of it."""
    text = (text or "").strip()
    return "none" if not text else text if len(text) <= n else text[:n - 1] + "…"


class FsSettingsMixin:
    """Part of App (see ui/app.py)."""

    _fs_row = 0                 # focused row of the settings / files list
    _fs_top = 0                 # first row shown

    # ------------------------------------------------------------ settings
    def fs_open_settings(self):
        self._fs_view, self._fs_row, self._fs_top = "settings", 0, 0
        self._fs_render()

    def _fs_settings_rows(self):
        """[(label, value shown, action or None)]."""
        d = self.settings.data
        on = lambda v: "On" if v else "Off"  # noqa: E731
        rows = [("Look of the whole app", LOOKS[look()], self._fs_next_look),
                ("Theme", THEME_NAMES[self.fs_theme_key()], self.fs_pick_theme),
                ("Game art", ART_FITS[self.fs_art_fit()], self._fs_next_art_fit),
                ("Animations", on(d.get("fs_motion", True)), self._fs_toggle("fs_motion", True)),
                ("Sounds in Fullscreen mode", on(d.get("fs_sounds", True)), self._fs_toggle("fs_sounds", True)),
                ("Controller vibration on errors and save conflicts", on(d.get("fs_rumble", True)),
                 self._fs_toggle_rumble),
                ("Start in Fullscreen mode", on(d.get("start_fullscreen")), self._fs_toggle("start_fullscreen")),
                ("Start with Windows (minimized)", on(launcher.get_startup()), self._fs_toggle_startup),
                ("Show the game I'm playing in Discord",
                 on(d.get("discord_presence", True)) if self.discord.available else "Not available in this build",
                 self._fs_toggle_discord if self.discord.available else None),
                ("Mirror deletions when syncing", on(self.mirror_var.get()), self._fs_toggle_mirror),
                ("Keep a snapshot of the saves after each session", on(d.get("snapshots", True)),
                 self._fs_toggle("snapshots", True)),
                ("Check for updates automatically", on(d.get("check_updates", True)),
                 self._fs_toggle("check_updates", True)),
                ("Check for updates now", updater.current_text(), self.check_updates_now),
                ("SteamGridDB API key", "Set" if d.get("sgdb_key") else "Not set — covers and game info need it",
                 self._fs_edit_key),
                ("IGDB key (client_id:client_secret)", "Set" if d.get("igdb_key") else "Not set — optional",
                 self._fs_edit_igdb_key),
                ("Sync up API keys", "this PC's keys to the cloud", self.keys_up),
                ("Sync down API keys", "the cloud's keys to this PC", self.keys_down),
                ("Covers and game info from", self.art_source().name, self._fs_toggle_art_source),
                ("This PC's name", d.get("device_name") or "—", self._fs_edit_name)]
        n = len(d.get("emulators", {}))
        rows.append(("Emulators", f"{n} set up" if n else "None", None))
        storage = STORAGE_NAMES[self.backend.kind] if self.backend else "Not connected"
        rows.append(("Storage", storage, None))
        return rows

    def _fs_toggle(self, key, default=False):
        def flip():
            self.settings.data[key] = not self.settings.data.get(key, default)
            self.settings.save()
        return flip

    def _fs_next_look(self):
        looks = list(LOOKS)
        self.set_look(looks[(looks.index(look()) + 1) % len(looks)])

    def _fs_next_art_fit(self):
        fits = list(ART_FITS)
        self.set_fs_art_fit(fits[(fits.index(self.fs_art_fit()) + 1) % len(fits)])

    def _fs_toggle_rumble(self):
        self._fs_toggle("fs_rumble", True)()
        self.fs_rumble([(0.45, 0.25)])          # switched on: this is what it feels like

    def _fs_toggle_discord(self):
        self._fs_toggle("discord_presence", True)()
        self.update_discord()

    def _fs_toggle_startup(self):
        try:
            launcher.set_startup(not launcher.get_startup())
        except OSError as ex:
            self.tell("Start with Windows", str(ex), "error")

    def _fs_toggle_mirror(self):
        self.mirror_var.set(not self.mirror_var.get())
        self._save_mirror()

    def _fs_edit_key(self):
        key = self.fs_type("SteamGridDB API key", self.settings.data.get("sgdb_key", ""),
                           "From steamgriddb.com → Preferences → API. Typing it is easier with a keyboard.")
        if key is not None:
            self.settings.data["sgdb_key"] = key
            self.settings.save()
            for g in self.all_games:
                self.fetch_meta(g)
            self.note("SteamGridDB key saved — fetching artwork and game info" if key else "SteamGridDB key removed")

    def _fs_edit_igdb_key(self):
        key = self.fs_type("IGDB key", self.settings.data.get("igdb_key", ""),
                           "client_id:client_secret from dev.twitch.tv/console → Register Your Application.")
        if key is not None:
            key = key.strip()
            if key and ":" not in key:
                self.tell("IGDB", "Enter it as  client_id:client_secret", "error")
                return
            self.settings.data["igdb_key"] = key
            self.settings.save()
            if self.art_source().name == "IGDB":
                for g in self.all_games:
                    self.fetch_meta(g)
            self.note("IGDB key saved" if key else "IGDB key removed")

    def _fs_toggle_art_source(self):
        """Switch between the sources (new games and reloads use it; existing covers stay)."""
        names = list(art_sources.SOURCES)
        nxt = names[(names.index(self.art_source().name) + 1) % len(names)]
        self.settings.data["art_source"] = nxt
        if nxt in info_sources.SOURCES:
            self.settings.data["info_source"] = nxt
        self.settings.save()

    def _fs_edit_name(self):
        name = self.fs_type("This PC's name", self.settings.data.get("device_name", ""),
                            "Shown in the playtime stats, so you can tell your PCs apart.")
        if name:
            self.settings.data["device_name"] = name
            self.settings.save()
            self.when_idle(self._push_stats)        # the other PCs see the new name with its playtime

    def _fs_settings_input(self, b):
        rows = self._fs_settings_rows()
        if b == "b":
            self._fs_view = "home"
        elif b in ("up", "down"):
            self._fs_row = (self._fs_row + (1 if b == "down" else -1)) % len(rows)
        elif b == "a":
            action = rows[min(self._fs_row, len(rows) - 1)][2]
            if action:
                self.after_idle(lambda: (action(), self._fs_render()))
            return
        self._fs_render()

    def _fs_settings_page(self, W, H):
        c, p = self._fs_c, self._fs_px
        self._fs_page_title("Settings", "More settings are in desktop mode (☰ → Desktop mode).", W)
        rows = self._fs_settings_rows()
        f, vf = self._fs_font(21, semi=True), self._fs_font(19)
        x1, x2, y = p(96), W - p(96), p(210)
        h = p(66)
        first, last = self._fs_scroll(len(rows), (H - p(84) - p(24) - y) // (h + p(10)))
        if len(rows) > last - first:
            c.create_text(x2, p(190), text=f"{first + 1}–{last} of {len(rows)}", anchor="e", fill=FS["dim"],
                          font=self._fs_font(15))
        for i in range(first, last):
            label, value, action = rows[i]
            focused = i == self._fs_row
            tag = f"set{i}"
            self._fs_rrect(x1, y, x2, y + h, p(12), tags=tag, outline="" if focused else FS["line"],
                           fill=FS["focus"] if focused else FS["card"])
            ink = FS["focus_ink"] if focused else FS["ink"] if action else FS["sub"]
            c.create_text(x1 + p(28), y + h // 2, text=label, anchor="w", fill=ink, font=f, tags=tag)
            c.create_text(x2 - p(28), y + h // 2, text=value, anchor="e", font=vf, tags=tag,
                          fill=FS["focus_ink"] if focused else FS["sub"] if action else FS["dim"])
            c.tag_bind(tag, "<Button-1>", lambda e, i=i: self._fs_tap_row(i))
            y += h + p(10)

    def _fs_scroll(self, count, fits):
        """(first, last + 1) rows of a list to show so the focused one is in view; keeps _fs_top."""
        n = max(1, fits)
        self._fs_rows_shown = n
        self._fs_row = max(0, min(self._fs_row, count - 1))
        self._fs_top = max(0, min(self._fs_top, self._fs_row, max(0, count - n)))
        if self._fs_row >= self._fs_top + n:
            self._fs_top = self._fs_row - n + 1
        return self._fs_top, min(count, self._fs_top + n)

    def _fs_tap_row(self, i):
        if not self._fs_prompts and self._fs_menu is None:
            self._fs_row = i
            self._fs_input("a")

    def _fs_page_title(self, title, sub, W):
        c, p = self._fs_c, self._fs_px
        scrim = self._fs_scrim(W, self._fs_c.winfo_height())
        if scrim is not None:
            c.create_image(0, 0, image=scrim, anchor="nw")
        t = c.create_text(p(96), p(118), text=title, anchor="nw", fill=FS["ink"], font=self._fs_font(44, bold=True))
        c.create_text(c.bbox(t)[2] + p(30), p(118) + p(30), text=sub, anchor="w", fill=FS["sub"],
                      font=self._fs_font(18), width=W - c.bbox(t)[2] - p(150))

    # ------------------------------------------------------------ a game's options
    def fs_game_more(self, g):
        gs = self.settings.data["games"].get(g, {})
        auto = gs.get("auto_sync", True)
        mi = self.mine(g)
        choices = [("About this game", "about"), ("Show save files", "files"), ("Save history", "history"),
                   (f"Status: {mine.status_name(mi) or 'none'}", "status"),
                   (f"Tags: {_short(mine.tags_text(mi))}", "tags"),
                   (f"My notes: {_short(mi.get('notes', '').replace(chr(10), ' '), 28)}", "notes"),
                   (f"Playtime: {fmt_play_long(self.stats_all.get(g, {}).get('seconds', 0))}", "playtime"),
                   (f"Sync automatically when playing: {'On' if auto else 'Off'}", "auto"),
                   (f"Launch options: {gs.get('args') or 'none'}", "args"),
                   (f"Before launching: {_short(gs.get('before_cmd'))}", "before_cmd"),
                   (f"After it closes: {_short(gs.get('after_cmd'))}", "after_cmd")]
        if gs.get("local_path") and self.backend is not None:
            choices.append(("Look for the save folder again", "find"))
        choices.append(("Close", None))
        pick = self._fs_ask(g, "", choices, cancel=None)
        if pick == "about":
            self._fs_about(g)
        elif pick == "files":
            self.fs_open_files(g)
        elif pick == "history":
            self.fs_history(g)
        elif pick == "status":
            choices = [(name, key) for key, name in mine.STATUSES.items()] + [("No status", ""), ("Cancel", None)]
            new = self._fs_ask(f"Status — {g}", "", choices, cancel=None)
            if new is not None:
                self.set_mine(g, status=new or None)
        elif pick == "tags":
            text = self.fs_type(f"Tags — {g}", mine.tags_text(mi), "Separate tags with commas (e.g. rpg, co-op).")
            if text is not None:
                self.set_mine(g, tags=mine.parse_tags(text))
        elif pick == "notes":
            self._fs_notes(g)
        elif pick == "playtime":
            self.edit_playtime(g)
        elif pick == "auto":
            self.settings.game(g)["auto_sync"] = not auto
            self.settings.save()
            if self.game == g:
                self.auto_var.set(not auto)
            self._fs_toast(f"{g}: sync automatically {'off' if auto else 'on'}")
        elif pick == "args":
            args = self.fs_type(f"Launch options — {g}", gs.get("args", ""),
                                "Added to the game's command line when it starts (e.g. -windowed).")
            if args is not None:
                self.settings.game(g)["args"] = args
                self.settings.save()
                if self.game == g:
                    self.args_var.set(args)
        elif pick in ("before_cmd", "after_cmd"):
            when = "before the game starts" if pick == "before_cmd" else "after the game closes"
            text = self.fs_type(f"Command {when} — {g}", gs.get(pick, ""),
                                f"Runs {when}. Leave it empty for none. Longer commands are easier to enter "
                                "on the desktop (the game's Game tab).")
            if text is not None:
                self.settings.game(g)[pick] = text
                self.settings.save()
                if self.game == g:
                    self.cmd_vars[pick].set(text)
        elif pick == "find":
            self.when_idle(lambda: self.find_saves(g, explicit=True))

    def _fs_about(self, g):
        """The game's description and details (most themes show only its art)."""
        info = self.game_info(g)
        if not info_format.found(info):
            self._fs_ask(g, "There's no information about this game.", [("Close", None)], cancel=None)
            return
        desc = info.get("description") or ""
        if len(desc) > 900:
            desc = desc[:900].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
        text = "\n".join([ln for ln in info_format.summary(info) if ln] + ["", desc])
        self._fs_ask(info.get("name") or g, text.strip(), [("Close", None)], cancel=None)

    def _fs_notes(self, g):
        """Read a game's notes. Writing is by adding a line with the on-screen keyboard (a long note can't be
        changed here: the keyboard holds one short line), so notes written on the desktop are never cut."""
        notes = self.mine(g).get("notes", "")
        choices = [("Add a line", "add"), ("Close", None)]
        if self._fs_ask(f"My notes — {g}", notes or "No notes yet.", choices, cancel=None) == "add":
            line = self.fs_type(f"Add to the notes — {g}", "", "One line, added at the end of the notes.")
            if line:
                self.set_mine(g, notes=(notes + "\n" if notes else "") + line)

    def fs_pick_show(self):
        """☰ → Show: only the games with one status."""
        choices = [("All games", "")] + [(name, key) for key, name in self._show_choices.items()
                                         if key.startswith("status:")] + [("Cancel", None)]
        new = self._fs_ask("Show", "", choices, cancel=None)
        if new is not None:
            self.fs_show = new
            self._fs_view = "home"
            self._fs_render()

    # ------------------------------------------------------------ save files
    def fs_open_files(self, g):
        if self.busy or not self._fs_select(g):
            self._fs_toast("Please wait for the current task to finish.")
            return
        self._fs_view, self._fs_row, self._fs_top = "files", 0, 0
        self.refresh_diff()                     # compare afresh; the list fills in when it's done
        self._fs_render()

    def _fs_files(self):
        return sorted(self.diff, key=lambda e: (ORDER.get(e.status, 4), e.path.lower())) if self.game else []

    def _fs_files_input(self, b):
        files = self._fs_files()
        if b == "b":
            self._fs_view = "game"
        elif files and b in ("up", "down", "lb", "rb"):
            step = {"up": -1, "down": 1, "lb": -self._fs_rows_shown, "rb": self._fs_rows_shown}[b]
            self._fs_row = max(0, min(len(files) - 1, self._fs_row + step))
        elif b == "x":
            self.after_idle(lambda: self._fs_sync(self.game, None))
        elif b == "a" and files:
            e = files[min(self._fs_row, len(files) - 1)]
            self.after_idle(lambda: self._fs_file_detail(e))
            return
        self._fs_render()

    def _fs_file_detail(self, e):
        def side(name, fi):
            return f"{name}:  {human_size(fi.size)},  changed {fmt_time(fi.mtime)}" if fi else f"{name}:  —"
        text = "\n".join([STATUS.get(e.status, (e.status,))[0] + (f"  ·  {e.hint}" if e.hint else ""), "",
                          side("This PC", e.local), side("Cloud", e.cloud)])
        choices = []
        if e.status != EXCLUDED:
            choices.append(("Exclude this file (never synced)", "file"))
            if "/" in e.path:
                choices.append((f"Exclude its folder  {e.path.rsplit('/', 1)[0]}/", "folder"))
        choices.append(("Close", None))
        pick = self._fs_ask(e.path, text, choices, cancel=None)
        if pick == "file":
            self.add_excludes(["/" + escape_pattern(e.path)])
        elif pick == "folder":
            self.add_excludes(["/" + escape_pattern(e.path.rsplit("/", 1)[0])])

    _fs_rows_shown = 8

    def _fs_files_page(self, W, H):
        c, p = self._fs_c, self._fs_px
        g = self.game
        files = self._fs_files()
        pending = [e for e in files if e.status not in (SAME, EXCLUDED)]
        if self.busy and not files:
            sub = "Comparing this PC with the cloud…"
        elif not files:
            sub = "No save files on either side yet."
        else:
            sub = (f"{len(pending)} difference{'s' if len(pending) != 1 else ''}" if pending else "In sync ✓") + \
                f"   ·   {len(files)} files"
        self._fs_page_title(g or "", sub, W)
        x1, x2, y, bottom = p(96), W - p(96), p(210), H - p(84) - p(24)
        h, gap = p(64), p(8)
        first, last = self._fs_scroll(len(files), (bottom - y) // (h + gap))
        n = last - first
        f, sf = self._fs_font(19, semi=True), self._fs_font(15)
        for i in range(first, last):
            e = files[i]
            focused = i == self._fs_row
            tag = f"file{i}"
            self._fs_rrect(x1, y, x2, y + h, p(12), tags=tag, outline="" if focused else FS["line"],
                           fill=FS["focus"] if focused else FS["card"])
            label, color = STATUS.get(e.status, (e.status, "button"))
            if e.changed_side == "both":
                label, color = "⚠  Changed on both sides", "red"
            right = self._fs_chip(x1 + p(20), y + h // 2, label, FS[color])
            c.create_text(right + p(20), y + h // 2, text=e.path, anchor="w", font=f, tags=tag,
                          fill=FS["focus_ink"] if focused else FS["ink"] if e.status != EXCLUDED else FS["dim"])
            meta = "   ".join(x for x in (
                f"PC {human_size(e.local.size)}" if e.local else "", f"cloud {human_size(e.cloud.size)}" if e.cloud
                else "") if x)
            c.create_text(x2 - p(24), y + h // 2, text=meta, anchor="e", font=sf, tags=tag,
                          fill=FS["focus_ink"] if focused else FS["dim"])
            c.tag_bind(tag, "<Button-1>", lambda e_, i=i: self._fs_tap_row(i))
            y += h + gap
        if len(files) > n:
            c.create_text(x2, p(190), text=f"{first + 1}–{last} of {len(files)}", anchor="e", fill=FS["dim"],
                          font=self._fs_font(15))
