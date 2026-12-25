"""A game's save history: snapshots after each session, and restoring them or a backup (core/history.py).
The window is dialogs/history_window.py; fullscreen mode asks with its own lists (⋯ More → Save history)."""
from __future__ import annotations

from copy import deepcopy

from ..core import history
from ..core.diff import EXCLUDED, SAME
from ..core.util import fmt_time, human_size


class HistoryMixin:
    """Part of App (see ui/app.py)."""

    # ------------------------------------------------- what a game's saves are, also while offline
    def _remember_cfg(self, g, cfg):
        """Keep what the cloud config says about the game's saves, to find them while offline."""
        kept = {k: deepcopy(cfg[k]) for k in ("excludes", "folders", "main_file", "registry") if cfg.get(k)}
        gs = self.settings.game(g)
        if gs.get("saves_cfg", {}) != kept:
            gs["saves_cfg"] = kept
            self.settings.save()

    def _known_cfg(self, g) -> dict:
        """The cloud config, or what's remembered of it. Called from background threads."""
        if self.backend is not None:
            try:
                return self.backend.get_game_config(g)
            except Exception as ex:
                self.log_ts(f"{g}: using the save settings from before, the cloud's couldn't be read: {ex}")
        return dict(self.settings.data["games"].get(g, {}).get("saves_cfg") or {})

    # ------------------------------------------------------------ snapshots
    def auto_snapshot(self, g, then):
        """After playing: keep the whole save as it is now, if it changed. then() afterwards, whatever happened."""
        if not self.settings.data.get("snapshots", True) or not self._local_path(g):
            then()
            return

        def work():
            cfg = self._known_cfg(g)
            return history.snapshot(g, self._roots(g, cfg), cfg.get("excludes", []), max_size=history.MAX_SIZE,
                                    log=self.log_ts)

        def failed(ex):
            self.log(f"{g}: no snapshot of its saves was made: {ex}")
            then()
        self.run_bg(f"Keeping a snapshot: {g}", work, lambda p: then(), failed=failed)

    def take_snapshot(self, g, label="", then=None):
        """Asked for by hand: always made, and never cleaned up."""
        def work():
            cfg = self._known_cfg(g)
            return history.snapshot(g, self._roots(g, cfg), cfg.get("excludes", []), label=label, keep=True,
                                    log=self.log_ts)

        def done(p):
            if p is None:
                self.tell("Save history", f"{g} has no save files on this PC yet.")
            else:
                self.note(f"{g}: snapshot made")
            if then:
                then()
        self.run_bg(f"Making a snapshot: {g}", work, done)

    # -------------------------------------------------------------- the list
    def load_history(self, g, done):
        """done([history.Entry, …]) with this PC's and the cloud's, newest first."""
        def work():
            cloud = {}
            if self.backend is not None:
                try:
                    cloud = self.backend.history_files(g)
                except Exception as ex:
                    self.log_ts(f"{g}: couldn't list its snapshots in the cloud: {ex}")
            return history.entries(g, cloud)
        self.run_bg(f"Loading the save history: {g}", work, done)

    def _fetch_entry(self, g, e):
        """The entry's zip on this PC, downloaded if it's only in the cloud. Called from background threads."""
        if e.path is None:
            dest = history.sync.backup_dir(g) / f"{e.key}.zip"
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".tmp")
            try:
                self.backend.download_history(g, e.cloud_name, tmp)
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
            e.path = dest
        return e.path

    # --------------------------------------------------------------- restoring
    def restore_entry(self, g, e, then=None):
        """Put a backup or snapshot back, after asking. The saves it replaces are backed up first."""
        then = then or (lambda: None)
        if g in self.sessions:
            self.tell("Restore", f"{g} is running. Close it first: it would overwrite the restored saves.", "warning")
            return

        def look():
            cfg = self._known_cfg(g)
            roots = self._roots(g, cfg)
            return roots, history.plan_restore(self._fetch_entry(g, e), roots, cfg.get("excludes", []))

        def looked(r):
            roots, plan = r
            if plan.empty:
                self.tell("Restore", "The saves on this PC are already like that — nothing to restore."
                          if plan.same else "None of its files can be restored on this PC: their save folder isn't "
                          "set here, or they're excluded now.")
                return
            if not self.confirm("Restore", self._restore_text(g, e, plan), warn=True):
                return
            if g in self.sessions:                      # started while the question was open
                self.tell("Restore", f"{g} is running now, so nothing was restored.", "warning")
                return
            self.run_bg(f"Restoring: {g}", lambda: work(roots, plan), lambda r: restored(plan, r), failed=failed)

        def work(roots, plan):
            history.restore(plan, g, roots, log=self.log_ts)
            try:
                return self._scan(g) if self.backend is not None else None
            except Exception as ex:                     # restored all the same; compared again later
                self.log_ts(f"{g}: couldn't compare the restored saves with the cloud: {ex}")
                return None

        def restored(plan, res):
            self.note(f"{g}: saves restored from {fmt_time(e.time)}")
            if res is None:
                self.tell("Restore", "The saves were restored on this PC. They'll be compared with the cloud when "
                          "you're connected again.")
                then()
                return
            cfg, local, cloud = res
            gs = self.settings.game(g)
            gs["base"] = history.fix_base(gs.get("base", {}), plan, local, cloud)
            self.settings.save()
            diff = self._diff(g, cfg, local, cloud)
            self._set_state(g, self._state_from(diff))
            self._apply_scan(g, res)
            if all(d.status in (SAME, EXCLUDED) for d in diff):
                self.tell("Restore", "The saves were restored on this PC.")
            elif gs.get("auto_sync", True):
                # so the other PCs get them; asks if there's a conflict. Before then(), which may start a task too.
                self.auto_sync(g, "after", lambda ok: None)
            else:
                self.tell("Restore", "The saves were restored on this PC. Press Sync up to put them in the cloud too.")
            then()

        def failed(ex):
            self.tell("Restore", f"The saves couldn't be restored completely:\n{ex}\n\nAnything that was replaced is "
                      "in the save history (“Before restoring”).", "error")
            then()
        self.run_bg(f"Looking at the backup: {g}", look, looked)

    def _restore_text(self, g, e, plan):
        n = lambda k: "1 file" if k == 1 else f"{k} files"  # noqa: E731
        lines = [f"{g}:  put the saves of {fmt_time(e.time)} back on this PC?", ""]
        if plan.write:
            lines.append(f"• Restore {n(len(plan.write))}")
            lines += [f"     {r}" for r in plan.write[:6]]
            if len(plan.write) > 6:
                lines.append(f"     …and {len(plan.write) - 6} more")
        if plan.delete:
            lines.append(f"• Remove {n(len(plan.delete))} that didn't exist then")
        if plan.skipped:
            lines.append(f"• Leave out {n(len(plan.skipped))} (excluded, or the save folder isn't set on this PC)")
        if not e.complete:
            lines += ["", "This backup only has the files that were replaced or deleted then, not the whole save."]
        lines += ["", "The saves you have now are backed up first."]
        if self.backend is not None and self.settings.data["games"].get(g, {}).get("auto_sync", True):
            lines.append("The restored saves are then uploaded, so your other PCs get them too.")
        return "\n".join(lines)

    # ------------------------------------------------- keeping, naming, deleting
    def label_entry(self, g, e, label, then=None):
        """Name an entry; a named one is kept."""
        label = " ".join(label.split())[:80]

        def work():
            history.set_note(self._fetch_entry(g, e), label=label, keep=True)
            e.label, e.keep = label, True
            if e.cloud_name:                            # the name is part of the file's name there
                old, new = e.cloud_name, history.cloud_file_name(e)
                self.backend.upload_history(g, new, e.path)
                if new != old:
                    self.backend.delete_history(g, old)
                e.cloud_name = new
        self.run_bg("Saving the name", work, lambda _: then and then())

    def keep_entry(self, g, e, keep, then=None):
        self.run_bg("Saving", lambda: history.set_note(e.path, keep=keep), lambda _: then and then())

    def upload_entry(self, g, e, then=None):
        """Keep an entry in the cloud, where every PC can restore it."""
        def work():
            history.set_note(e.path, keep=True)
            self.backend.upload_history(g, history.cloud_file_name(e), e.path)

        def done(_):
            self.note(f"{g}: snapshot of {fmt_time(e.time)} is in the cloud")
            if then:
                then()
        self.run_bg("Uploading the snapshot", work, done)

    def delete_entry(self, g, e, then=None):
        where = " and ".join(x for x in ("this PC" if e.path else "", "the cloud" if e.cloud_name else "") if x)
        if not self.confirm("Save history", f"Delete “{e.label or e.title}” of {fmt_time(e.time)} from {where}?\n\n"
                            "Your current saves aren't touched.", warn=True):
            return

        def work():
            if e.cloud_name:
                self.backend.delete_history(g, e.cloud_name)
            if e.path:
                e.path.unlink(missing_ok=True)
        self.run_bg("Deleting", work, lambda _: then and then())

    def open_history(self, g):
        from .dialogs.history_window import HistoryWindow
        if g not in self.all_games:
            return
        if getattr(self, "_history_win", None) is not None and self._history_win.winfo_exists():
            self._history_win.destroy()
        self._history_win = HistoryWindow(self, g)

    # ------------------------------------------------------------ fullscreen mode
    FS_PAGE = 6

    def fs_history(self, g):
        if self.busy:
            self._fs_toast("Please wait for the current task to finish.")
            return
        self.load_history(g, lambda es: self.after_idle(lambda: self._fs_history(g, es)))

    def _fs_history(self, g, es, first=0):
        again = lambda: self.when_idle(lambda: self.fs_history(g))  # noqa: E731
        while True:
            choices = [(f"{fmt_time(e.time)}  ·  {(e.label or e.title)[:44]}{'  ·  ☁' if e.cloud_name else ''}", e)
                       for e in es[first:first + self.FS_PAGE]]
            if first + self.FS_PAGE < len(es):
                choices.append(("Older…", "older"))
            if first:
                choices.append(("Newer…", "newer"))
            if not first:
                choices.append(("Take a snapshot now", "new"))
            choices.append(("Close", None))
            text = "Choose one to restore it." if es else "Nothing yet. A snapshot is made when the game closes."
            pick = self._fs_ask(f"Save history — {g}", text, choices, cancel=None)
            if pick == "older":
                first += self.FS_PAGE
            elif pick == "newer":
                first -= self.FS_PAGE
            else:
                break
        if pick == "new":
            label = self.fs_type(f"Snapshot — {g}", "", "A name for it, such as “before the last boss” (optional).")
            if label is not None:
                self.when_idle(lambda: self.take_snapshot(g, label, again))
        elif pick is not None:
            self._fs_history_entry(g, pick, again)

    def _fs_history_entry(self, g, e, again):
        text = "\n".join([e.title + (f"  ·  {len(e.files)} file(s)" if e.files else ""),
                          human_size(e.size) + ("  ·  in the cloud" if e.cloud_name else "")])
        choices = [("Restore…", "restore"), ("Name it" if not e.label else f"Name: {e.label[:40]}", "name")]
        if e.path and not e.cloud_name and self.backend is not None:
            choices.append(("Keep it in the cloud too", "cloud"))
        choices += [("Delete…", "delete"), ("Back", None)]
        pick = self._fs_ask(e.label or fmt_time(e.time), text, choices, cancel=None)
        if pick == "restore":
            self.when_idle(lambda: self.restore_entry(g, e))
        elif pick == "name":
            label = self.fs_type("Name", e.label, "Named ones are never cleaned up.")
            if label is not None:
                self.when_idle(lambda: self.label_entry(g, e, label, again))
        elif pick == "cloud":
            self.when_idle(lambda: self.upload_entry(g, e, again))
        elif pick == "delete":
            self.when_idle(lambda: self.delete_entry(g, e, again))
        else:
            again()
