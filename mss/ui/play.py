"""Playing games: launching, tracking playtime, syncing before and after."""
from __future__ import annotations

import datetime as dt
import threading
import time
from pathlib import Path
from tkinter import filedialog, simpledialog

from .. import APP_TITLE, launcher
from ..core import commands, emulators
from ..core.diff import UNREADABLE, auto_direction, emptied
from ..core.playtime import add_session, aggregate_stats, fmt_play_long, parse_duration, trim_days
from ..core.sync import make_plan


class PlayMixin:
    """Part of App (see ui/app.py)."""

    other_pcs: list = []                        # the other PCs' playtime docs ({"device_id", "device", "games"})

    def recent_games(self, n) -> list[str]:
        """The n most recently played games (then the rest by name), for the Start and tray menus."""
        return sorted(self.all_games, key=lambda g: (-(self.stats_all.get(g, {}).get("last_played") or 0),
                                                     g.lower()))[:n]

    def pc_stats(self) -> list[dict]:
        """Every PC's playtime, this one last: [{"device_id", "device", "games": {game: {seconds, last_played,
        days?}}, "me": bool}]."""
        d = self.settings.data
        mine = {"device_id": d["device_id"], "device": d.get("device_name") or "This PC",
                "games": d.get("my_stats", {}), "me": True}
        return [dict(f, me=False) for f in self.other_pcs] + [mine]

    def load_play_history(self, weeks, done):
        """Every PC's per-day playtime for the last `weeks` weeks, loaded in the background (the other PCs' is in
        their playtime files). done([(game, {date: seconds}), …], error or None) is called on the Tk thread."""
        first = dt.datetime.combine(dt.date.today() - dt.timedelta(weeks=weeks), dt.time()).timestamp()
        mine = [(g, st.get("days")) for g, st in self.settings.data.get("my_stats", {}).items() if st.get("days")]
        b, dev, result = self.backend, self.settings.data["device_id"], {}

        def work():
            try:
                others = b.read_play_history(first, dev) if b is not None else []
                result["h"] = mine + [(e["game"], e["days"]) for e in others]
            except Exception as ex:
                result.update(h=mine, error=ex)
                self.log_ts(f"Couldn't load the other PCs' playtime history: {ex}")
        threading.Thread(target=work, daemon=True).start()

        def check():
            if "h" in result:
                done(result["h"], result.get("error"))
            else:
                self.after(150, check)
        check()

    def _merge_stats(self, files):
        dev = self.settings.data["device_id"]
        mine = self.settings.data.setdefault("my_stats", {})
        cloud_mine = next((f.get("games", {}) for f in files if f.get("device_id") == dev), {})
        changed = False
        for g, st in cloud_mine.items():
            m = mine.setdefault(g, {"seconds": 0, "last_played": 0})
            if st.get("last_played", 0) > m.get("last_played", 0):
                m["last_played"] = st["last_played"]
            edited, mine_edited = st.get("edited", 0), m.get("edited", 0)
            if edited > mine_edited:            # set by hand since what's here: it replaces it
                m.update(seconds=st.get("seconds", 0), edited=edited)
                trim_days(m.get("days") or {}, m["seconds"])
            elif edited == mine_edited and st.get("seconds", 0) > m.get("seconds", 0):
                m["seconds"] = st["seconds"]    # (a total set by hand here is kept: the cloud's is from before)
        if mine != cloud_mine:
            changed = True
        others = [f for f in files if f.get("device_id") != dev]
        self.other_pcs = others                 # each PC's totals, for the stats window
        self.stats_all = aggregate_stats(others + [{"games": mine}])
        self.settings.save()
        self.resort()
        if changed:
            self.when_idle(self._push_stats)

    def _stats_doc(self):
        d = self.settings.data
        return {"device_id": d["device_id"], "device": d.get("device_name", ""), "updated": time.time(),
                "games": d.get("my_stats", {})}

    def _push_stats(self):
        if self.backend is None:
            return
        doc = self._stats_doc()
        self.run_bg("Saving playtime", lambda: self.backend.write_stats(doc["device_id"], doc),
                    lambda r: self.log("Playtime saved to the cloud"),
                    failed=lambda ex: self.log(f"Playtime will be uploaded later: {ex}"))

    def _add_playtime(self, g, seconds):
        now = time.time()
        m = self.settings.data.setdefault("my_stats", {}).setdefault(g, {"seconds": 0, "last_played": 0})
        m["seconds"] = m.get("seconds", 0) + seconds
        m["last_played"] = now
        add_session(m.setdefault("days", {}), now, seconds)
        a = self.stats_all.setdefault(g, {"seconds": 0, "last_played": 0})
        a["seconds"] += seconds
        a["last_played"] = now
        self.settings.save()
        self.resort()

    # ------------------------------------------------- desktop shortcuts
    def add_desktop_shortcut(self, g):
        """A desktop shortcut that starts the game's own .exe (or its emulator with the ROM) directly, with the
        launch options set in the app (launcher.create_game_shortcut)."""
        if g not in self.all_games:
            return
        cmd = self.launch_command(g)
        if cmd is None:
            problem = self._emulator_problem(g) or (f"Set {g}'s .exe on this PC first (its Game tab), "
                                                    "then add the shortcut.")
            self.tell(APP_TITLE, f"Couldn't add a desktop shortcut for {g}:\n{problem}", "warning")
            return
        program, args = cmd
        path = launcher.game_shortcut_path(g)
        if path.exists() and not self.confirm(APP_TITLE, f"The desktop already has a shortcut called "
                                              f"“{path.stem}”.\n\nReplace it?"):
            return
        self.run_bg(f"Adding a desktop shortcut for {g}", lambda: launcher.create_game_shortcut(g, program, args),
                    lambda p: self.note(f"{g}: shortcut added to the desktop"),
                    failed=lambda ex: self.tell(APP_TITLE, f"Couldn't add a desktop shortcut for {g}:\n{ex}",
                                                "error"))

    SHORTCUT_WAIT = 60      # seconds a shortcut waits for the library to load before saying the game isn't in it

    def play_from_shortcut(self, g, waited=0.0):
        """Started by a desktop shortcut (--play): play the game once the library has loaded and nothing else
        is running (connecting, a sync), like picking it in the tray menu."""
        if g in self.all_games:
            self.when_idle(lambda: self._shortcut_play(g))
        elif waited < self.SHORTCUT_WAIT:
            self.after(500, lambda: self.play_from_shortcut(g, waited + 0.5))
        else:
            self.show_window()
            self.tell(APP_TITLE, f"“{g}” isn't in the library" + (" (not connected to the cloud)."
                      if self.backend is None else ".\n\nIf it was renamed or removed, delete the old shortcut "
                      "and add a new one from the game's menu."), "warning")

    def _shortcut_play(self, g):
        if g in self.sessions:
            self.notify(f"{g} is already running.")
        elif g in self.all_games:
            self._tray_play(g)
    # ------------------------------------------------- playtime set by hand
    def set_playtime(self, g, total) -> float:
        """Set a game's playtime on all PCs together to `total` seconds. Only this PC's part can change (the
        others' is theirs to write), so the total can't go below theirs. Returns the total it is now."""
        m = self.settings.data.setdefault("my_stats", {}).setdefault(g, {"seconds": 0, "last_played": 0})
        a = self.stats_all.setdefault(g, {"seconds": 0, "last_played": 0})
        others = max(0.0, a.get("seconds", 0) - m.get("seconds", 0))
        m["seconds"] = max(0.0, float(total) - others)
        m["edited"] = time.time()               # so the larger total still in the cloud doesn't come back
        if m.get("days"):
            trim_days(m["days"], m["seconds"])
        a["seconds"] = others + m["seconds"]
        self.settings.save()
        self.log(f"{g}: playtime set by hand to {fmt_play_long(a['seconds'])}")
        self.resort()
        if self.game == g:
            self._render_header()
            self._draw_hero()
        self._layout_grid()
        self._fs_refresh()
        self.when_idle(self._push_stats)
        return a["seconds"]

    def edit_playtime(self, g):
        """Ask for a game's playtime and set it (desktop and fullscreen mode)."""
        if g not in self.all_games:
            return
        now = fmt_play_long(self.stats_all.get(g, {}).get("seconds", 0))
        hint = "For example 12h 30m, 90m, 12:30 or 12.5 (hours)."
        if self.fs_on:
            text = self.fs_type(f"Playtime — {g}", now, hint)
        else:
            text = simpledialog.askstring("Edit playtime", f"Playtime of {g} on all PCs together.\n{hint}",
                                          parent=self, initialvalue=now)
        if text is None or g not in self.all_games:
            return
        want = parse_duration(text)
        if want is None:
            self.tell("Edit playtime", f"“{text.strip()}” isn't a playtime.\n\n{hint}", "error")
            return
        got = self.set_playtime(g, want)
        if got >= want + 60:
            self.tell("Edit playtime", f"{g} has {fmt_play_long(got)} of playtime on your other PCs, which can "
                      "only be changed on those PCs.\n\nThis PC's playtime for it is now 0, so the total is "
                      f"{fmt_play_long(got)}.", "warning")
        else:
            self.note(f"{g}: playtime is now {fmt_play_long(got)}")

    def play_current(self):
        if self.game in self.sessions:
            if self.confirm(APP_TITLE, f"{self.game} is still being tracked.\n\nHas the game closed? "
                            "Choose Yes to stop tracking now (playtime is saved and saves are uploaded)."):
                self.sessions[self.game].stop_tracking()
            return
        self.play(self.game)

    def pick_exe(self, g):
        if not g:
            return None
        cur = self.settings.data["games"].get(g, {}).get("exe")
        p = filedialog.askopenfilename(parent=self, title=f"Executable for {g}",
                                       initialdir=str(Path(cur).parent) if cur else None,
                                       filetypes=[("Programs", "*.exe *.bat *.cmd *.lnk"), ("All files", "*.*")])
        if not p:
            return None
        self.settings.game(g)["exe"] = str(Path(p))
        self.settings.save()
        self.log(f"{g}: executable set to {p}")
        if self.game == g:
            self._render_header()
        self._debounce("grid", 50, self._layout_grid)
        return p

    def launch_command(self, g):
        """(program, arguments) that start the game on this PC, or None if what's needed isn't set or found.
        A game set to run with an emulator starts the emulator with its ROM (see core/emulators.py)."""
        gs = self.settings.data["games"].get(g, {})
        if gs.get("emulator"):
            prof = self.settings.data.get("emulators", {}).get(gs["emulator"])
            if not prof or not Path(prof.get("exe") or "").is_file() or not Path(gs.get("rom") or "").is_file():
                return None
            return prof["exe"], emulators.launch_args(prof, gs["rom"], gs.get("args", ""))
        exe = gs.get("exe")
        return (exe, gs.get("args", "")) if exe and Path(exe).exists() else None

    def _emulator_problem(self, g):
        """What's missing to start a game that runs with an emulator (None if it doesn't use one)."""
        gs = self.settings.data["games"].get(g, {})
        name = gs.get("emulator")
        if not name:
            return None
        prof = self.settings.data.get("emulators", {}).get(name)
        if not prof:
            return f"{g} is set to run with the emulator “{name}”, which isn't set up on this PC."
        if not Path(prof.get("exe") or "").is_file():
            return f"The emulator “{name}” wasn't found:\n{prof.get('exe') or '(no program set)'}"
        if not Path(gs.get("rom") or "").is_file():
            return (f"{g}'s ROM wasn't found:\n{gs['rom']}" if gs.get("rom")
                    else f"Choose {g}'s ROM first (its Game tab → ROM).")
        return None

    def play(self, g):
        if not g or self.busy or g in self.sessions:
            return
        gs = self.settings.game(g)
        problem = self._emulator_problem(g)
        if problem:
            self.tell(APP_TITLE, problem + "\n\nSet it on the game's Game tab (emulators: Settings → Emulators…).",
                      "warning")
            return
        exe = gs.get("exe")
        if not gs.get("emulator") and (not exe or not Path(exe).exists()):
            if exe:
                self.tell(APP_TITLE, f"The executable for {g} wasn't found:\n{exe}", "warning")
            if not self.pick_exe(g):
                return
        if not gs.get("local_path") and gs.get("auto_sync", True) and self.backend is not None \
                and not gs.get("find_declined") and not gs.get("emulator"):
            # no save folder here yet: find it first, so this PC starts from the saves in the cloud
            # (not for emulated games: Ludusavi's list is of PC games, and a PC port's saves aren't these)
            self.find_saves(g, lambda found: self.play(g) if found else self._launch(g))
            return
        if gs.get("local_path") and gs.get("auto_sync", True):
            if self.backend is None:
                if not self.confirm(APP_TITLE, "Not connected to the cloud, so saves can't be synced.\n\n"
                                    "Play anyway?"):
                    return
                self._launch(g)
            else:
                self.auto_sync(g, "before", lambda ok: self._launch(g) if ok else None)
        else:
            self._launch(g)

    def _launch(self, g):
        """Start the game, after its "before launching" command (if it has one) has run."""
        before = self.settings.data["games"].get(g, {}).get("before_cmd", "").strip()
        if not before:
            self._begin(g)
            return
        program, _ = self.launch_command(g) or (None, "")
        env, folder = commands.game_env(g, program), commands.start_folder(program)
        self.log(f"{g}: running its command before launching: {before}")
        self.when_idle(lambda: self.run_bg(f"Before launching {g}", lambda: commands.run(before, folder, env),
                                           lambda res: self._before_done(g, res)))

    def _before_done(self, g, res):
        if res.ok:
            self.log(f"{g}: the command before launching finished")
        else:
            self.log(f"{g}: the command before launching {res.problem()}")
            self.show_window()
            if not self.confirm(APP_TITLE, f"The command to run before {g} starts {res.problem()}\n\n"
                                           f"Command: {res.command}\n\nPlay anyway?"):
                return
        if g in self.all_games and g not in self.sessions:
            self._begin(g)

    def _begin(self, g):
        self._start_session(g)
        if not self.fs_on:          # fullscreen mode stays up behind the game, like a console's home screen
            self.after(400, self.minimize)

    def _run_after_command(self, g, seconds, program):
        """The game's "after it closes" command: in the background, so saving and syncing don't wait for it."""
        after = self.settings.data["games"].get(g, {}).get("after_cmd", "").strip()
        if not after:
            return
        env, folder = commands.game_env(g, program, seconds), commands.start_folder(program)
        self.log(f"{g}: running its command after the game: {after}")

        def work():
            res = commands.run(after, folder, env)
            self.log_ts(f"{g}: the command after the game finished" if res.ok
                        else f"{g}: the command after the game {res.problem()}")
        threading.Thread(target=work, daemon=True).start()

    def _start_session(self, g, attach_started=None):
        exe, args = self.launch_command(g)
        sess = launcher.GameSession(g, exe, args,
                                    lambda game, secs, err: self.q.put(("game_end", game, secs, err)),
                                    attach_started=attach_started)
        self.sessions[g] = sess
        self.refresh_tray_menu()
        sess.start()
        self.note(f"Playing {g}" if not attach_started else f"{g} was started outside the app — tracking it")
        self.task_game.configure(text=f"▶ {', '.join(self.sessions)}")
        self.task_game.pack(side="left", padx=4, pady=2)
        if self.game == g:
            self._render_header()
            self._draw_hero()
        self._layout_grid()
        self._update_controls()
        self.set_tray_text(f"playing {', '.join(self.sessions)}")
        self.update_discord()

    # ------------------------------------------------- Discord status
    def update_discord(self):
        """Show the game being played (the one started last, if several) in the Discord status, or nothing."""
        if self.discord.available:
            self.discord.set(self._discord_activity() if self.settings.data.get("discord_presence", True)
                             else None)

    def _discord_activity(self):
        if not self.sessions:
            return None
        g, sess = max(self.sessions.items(), key=lambda kv: kv[1].started)
        act = {"type": 0,                       # "Playing …"
               "details": g[:128],
               "status_display_type": 2,        # the member list says "Playing <game>", not "Playing Mare Save Sync"
               "timestamps": {"start": int(sess.started)}}
        total = self.stats_all.get(g, {}).get("seconds", 0)
        if total >= 60:
            act["state"] = f"{fmt_play_long(total)} played"
        cover = self.art_info(g).get("grid") or ""
        if cover.startswith("https://") and len(cover) <= 256:     # Discord shows images from public links
            act["assets"] = {"large_image": cover, "large_text": g[:128]}
        return act

    # ------------------------------------------------- games started elsewhere
    WATCH_EVERY = 5         # seconds between looks at the running processes

    def _watch_games(self):
        """Background: notice library games started outside the app (Steam, a shortcut, …) so their playtime
        is counted and their saves uploaded when they close, just like games started with Play."""
        while True:
            time.sleep(self.WATCH_EVERY)
            try:
                # not games run by an emulator: its program running doesn't say which game it is
                exes = {launcher.norm_exe(gs["exe"]): g
                        for g, gs in list(self.settings.data.get("games", {}).items())
                        if g in self.all_games and g not in self.sessions and not gs.get("emulator")
                        and str(gs.get("exe", "")).lower().endswith(".exe")}
                for g, started in launcher.find_running(exes).items():
                    self.q.put(("game_detected", g, started))
            except Exception as ex:
                self.log_ts(f"Watching for games failed: {ex}")

    def _on_game_detected(self, g, started):
        if g in self.sessions or g not in self.all_games:
            return              # already tracked (e.g. started with Play a moment ago) or removed meanwhile
        self._start_session(g, attach_started=started)
        if not self._syncs_itself(g):
            self.notify(f"{g[:80]} is running — playtime is being counted.")
        elif self.backend is None:              # checked once connected: see check_outside_games
            self.notify(f"{g[:80]} is running — playtime is being counted. There's no connection to the cloud now; "
                        "its saves will be synced later.")
        else:
            self._check_outside(g)

    def _syncs_itself(self, g) -> bool:
        gs = self.settings.data["games"].get(g, {})
        return bool(gs.get("local_path")) and gs.get("auto_sync", True)

    def check_outside_games(self):
        """Just connected: look at the cloud saves of games that were already running."""
        for g, sess in list(self.sessions.items()):
            if sess.attach_started and g in self.all_games and self._syncs_itself(g):
                self._check_outside(g)

    def _check_outside(self, g):
        """A game was started outside the app, so nothing was downloaded first: does the cloud have newer saves?
        Only looks (in the background, whatever else the app is doing): the game is using its files."""
        sess = self.sessions[g]

        def work():
            started = time.time()
            try:
                diff = self._diff(g, *self._scan(g))
                self.q.put(("state", g, self._state_from(diff), started))
                result = auto_direction(diff)
            except Exception as ex:
                self.log_ts(f"Checking the cloud saves of {g} failed: {ex}")
                result = "failed"
            self.q.put(("outside_checked", g, sess, result))
        threading.Thread(target=work, daemon=True).start()

    def _on_outside_checked(self, g, sess, result):
        if self.sessions.get(g) is not sess:
            return                              # closed meanwhile: it's being synced
        name = g[:80]                           # Windows notifications hold 255 characters
        if result == "down":
            self.note(f"{g}: the cloud has newer saves than the ones it's playing with")
            self.notify(f"⚠ The cloud has newer saves for {name}. Close the game without saving to get them, "
                        "then start it again.")
        elif result == "ask":
            self.note(f"{g}: its saves here and in the cloud are different")
            self.notify(f"⚠ {name} has different saves on this PC and in the cloud. Close the game before playing on "
                        "to choose which to keep.")
        elif result == "failed":
            self.notify(f"{name} is running — playtime is being counted, but its cloud saves couldn't be checked.")
        else:
            self.notify(f"{name} is running — playtime is being counted and saves will be synced when it closes.")

    def can_catch_up(self, g, diff) -> bool:
        """Whether saves changed while the app wasn't there to upload them (closed, or offline) can be uploaded now:
        only this PC's changed since the last sync, and the game isn't running. Called from a background thread."""
        gs = self.settings.data["games"].get(g, {})
        if not self._syncs_itself(g) or not gs.get("base") or auto_direction(diff) != "up":
            return False
        program = (self.launch_command(g) or (None,))[0]
        # not when it can't be told whether the game is running: its saves could be half-written
        return bool(program) and launcher.psutil is not None and not launcher.running_under(Path(program).parent)

    def _catch_up(self, g):
        def start():
            if self.backend is not None and g in self.all_games and g not in self.sessions:
                self.auto_snapshot(g, lambda: self.auto_sync(g, "catch_up", lambda ok: None))
        self.when_idle(start)

    def _on_game_end(self, g, seconds, err):
        sess = self.sessions.pop(g, None)
        if sess is not None and not sess.attach_started and g in self.all_games:     # only games Play started
            self._run_after_command(g, seconds, (self.launch_command(g) or (None,))[0])
        self.refresh_tray_menu()
        self.set_tray_text(f"playing {', '.join(self.sessions)}" if self.sessions else "")
        self.update_discord()
        if not self.sessions:
            self.task_game.pack_forget()
        else:
            self.task_game.configure(text=f"▶ {', '.join(self.sessions)}")
        if self.fs_on and not self.sessions:
            self.show_window()      # back to fullscreen mode when the game closes
        if err:
            self.show_window()
            self.tell(APP_TITLE, f"Couldn't start {g}:\n{err}", "error")
        else:
            self._add_playtime(g, seconds)
            self.note(f"{g} closed — played {fmt_play_long(seconds)}")
            self.when_idle(self._push_stats)
            gs = self.settings.game(g)
            if gs.get("local_path"):            # first a snapshot: the sync may replace the saves (a conflict)
                self.when_idle(lambda: self.auto_snapshot(g, lambda: self._sync_after(g)))
        if self.game == g:
            self._render_header()
            self._draw_hero()
        self._layout_grid()
        self._update_controls()

    def _sync_after(self, g):
        if self.settings.game(g).get("auto_sync", True) and self.backend is not None and g in self.all_games:
            self.auto_sync(g, "after", lambda ok: None)

    def auto_sync(self, g, moment, then):
        """moment "before": sync before launching (then(False) cancels launch). "after": upload after playing.
        "catch_up": upload what was played while the app was closed or offline; never asks or shows anything."""
        def failed(ex):
            if moment == "catch_up":
                self.log(f"Couldn't upload the saves for {g}: {ex}")      # tried again at the next check
                then(False)
            elif moment == "before":
                self.show_window()
                then(self.confirm(APP_TITLE, f"Couldn't check the cloud saves for {g}:\n{ex}\n\nPlay anyway?"))
            else:
                self.show_window()
                self.tell(APP_TITLE, f"Couldn't upload the saves for {g}:\n{ex}\n\n"
                          "Open the game and press Sync up when you're back online.", "warning")
                then(False)

        def forget_empty(diff):
            # Playing on with an empty save folder: what was synced before no longer says which side is newer, so
            # the game's fresh saves mustn't replace the cloud's without asking.
            gone = {e.path for e in emptied(diff, "up")}
            if gone:
                gs = self.settings.game(g)
                gs["base"] = {r: md5 for r, md5 in gs.get("base", {}).items() if r not in gone}
                self.settings.save()

        def checked(res):
            cfg, local, cloud = res
            self._remember_cfg(g, cfg)
            diff = self._diff(g, cfg, local, cloud)
            direction = auto_direction(diff)
            if self.game == g:
                self._apply_scan(g, res)
            unread = sum(1 for e in diff if e.status == UNREADABLE)
            if unread:
                self.note(f"{g}: {unread} save file(s) couldn't be read, so they weren't synced (see the log)")
            if direction is None:
                self._set_state(g, self._state_from(diff))
                if not unread:
                    self.log(f"{g}: saves already in sync")
                then(True)
                return
            if moment == "catch_up" and (direction != "up" or g in self.sessions):
                self._set_state(g, self._state_from(diff))      # changed since it was checked: left for Play
                then(False)
                return
            if direction == "ask":
                self._set_state(g, "conflict")
                self.show_window()
                choice = self.ask_conflict(g, diff, moment)
                if choice == "cancel":
                    then(False)
                    return
                if choice in (None, "skip"):
                    self.log(f"{g}: sync skipped")
                    if moment == "before":
                        forget_empty(diff)
                    then(True)
                    return
                direction = choice
            plan = make_plan(diff, direction, self.mirror_var.get())
            if plan.empty:                  # e.g. only deletions, with Mirror deletions off
                if moment == "before":
                    forget_empty(diff)
                then(True)
                return
            self.log(f"{g}: automatic sync {direction} ({len(plan.transfer)} file(s))")
            roots = self._roots(g, cfg)
            self.run_bg(f"Sync {direction}: {g}", lambda: self._do_sync(g, roots, plan),
                        lambda r: (self._after_sync(g, direction, r, quiet=True), then(True)), failed=failed)

        self.run_bg(f"Checking saves: {g}", lambda: self._scan(g), checked, failed=failed)
