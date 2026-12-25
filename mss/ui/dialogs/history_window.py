"""A game's save history: its snapshots and backups, to restore, name, keep in the cloud or delete."""
from __future__ import annotations

import tkinter as tk
from tkinter import simpledialog, ttk
from typing import TYPE_CHECKING

from ...core import history
from ...core.util import fmt_time, human_size
from ..theme import T
from ..widgets import Btn, check, label, window

if TYPE_CHECKING:
    from ..app import App


class HistoryWindow(tk.Toplevel):
    def __init__(self, app: App, game: str):
        super().__init__(app)
        self.app, self.game = app, game
        self.items: dict[str, history.Entry] = {}
        self.title(f"Save history — {game}")
        self.geometry("900x560")
        self.minsize(760, 420)
        self.configure(bg=T["desk"])
        self.transient(app)
        outer, _bar, body = window(self, f"Save history  {game}", app.icon16)
        outer.pack(fill="both", expand=True, padx=10, pady=10)

        top = tk.Frame(body, bg=T["face"])
        top.pack(fill="x", pady=(2, 6))
        Btn(top, "Take a snapshot now…", self._new).pack(side="right")
        self.auto = tk.BooleanVar(value=app.settings.data.get("snapshots", True))
        check(top, f"Keep a snapshot after each session (all games on this PC, the last {history.KEEP} of each)",
              self.auto, self._save_auto).pack(side="left")

        bottom = tk.Frame(body, bg=T["face"])
        bottom.pack(side="bottom", fill="x", pady=(8, 0))
        self.restore_btn = Btn(bottom, "Restore…", self._restore, kind="default", padx=18)
        self.name_btn = Btn(bottom, "Name…", self._name)
        self.keep_btn = Btn(bottom, "Always keep", self._keep)
        self.cloud_btn = Btn(bottom, "Keep in the cloud", self._cloud)
        self.del_btn = Btn(bottom, "Delete…", self._delete, kind="danger")
        for b in (self.restore_btn, self.name_btn, self.keep_btn, self.cloud_btn, self.del_btn):
            b.pack(side="left", padx=(0, 6))
        Btn(bottom, "Close", self.destroy, padx=18).pack(side="right")

        self.about = label(body, "Loading…", muted=True, anchor="w", justify="left", wraplength=840)
        self.about.pack(side="bottom", fill="x", pady=(6, 0))
        ff = tk.Frame(body, bg=T["face"])
        ff.pack(side="bottom", fill="x", pady=(6, 0))
        self.files = tk.Listbox(ff, height=6, activestyle="none", **app._field(ff))
        fs = ttk.Scrollbar(ff, orient="vertical", command=self.files.yview)
        self.files.configure(yscrollcommand=fs.set)
        self.files.pack(side="left", fill="x", expand=True)
        fs.pack(side="right", fill="y")

        tf = tk.Frame(body, bg=T["face"], relief="sunken", bd=2)
        tf.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tf, columns=("what", "name", "files", "size", "where"), show="tree headings",
                                 selectmode="browse", height=8)
        for col, title, w, anchor in (("#0", "Date", 140, "w"), ("what", "What", 210, "w"), ("name", "Name", 180, "w"),
                                      ("files", "Files", 50, "e"), ("size", "Size", 70, "e"),
                                      ("where", "Where", 130, "w")):
            self.tree.heading(col, text=title, anchor=anchor)
            self.tree.column(col, width=w, minwidth=40, anchor=anchor, stretch=col == "name")
        vs = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show())
        self.tree.bind("<Double-1>", lambda e: self._restore() if self.tree.identify_row(e.y) else None)
        self._show()
        self.reload()

    def reload(self):
        self.app.when_idle(lambda: self.app.load_history(self.game, self._loaded) if self.winfo_exists() else None)

    def _loaded(self, entries):
        if not self.winfo_exists():
            return
        sel = self.tree.selection()
        self.items = {e.key: e for e in entries}
        self.tree.delete(*self.tree.get_children())
        for e in entries:
            where = "This PC and cloud" if e.path and e.cloud_name else "Cloud" if e.cloud_name else \
                "This PC (kept)" if e.keep else "This PC"
            self.tree.insert("", "end", iid=e.key, text=fmt_time(e.time), values=(
                e.title, e.label, len(e.files) or "", human_size(e.size), where))
        keep = sel[0] if sel and sel[0] in self.items else next(iter(self.items), None)
        if keep:
            self.tree.selection_set(keep)
            self.tree.see(keep)
        self._show()

    @property
    def entry(self) -> history.Entry | None:
        sel = self.tree.selection()
        return self.items.get(sel[0]) if sel else None

    def _show(self):
        e = self.entry
        self.files.delete(0, "end")
        for r in e.files if e else []:
            self.files.insert("end", f"  {r}")
        on = lambda b, ok: b.state(["!disabled"] if ok else ["disabled"])  # noqa: E731
        connected = self.app.backend is not None
        for b in (self.restore_btn, self.name_btn, self.del_btn):
            on(b, e is not None and (e.path is not None or connected))
        on(self.keep_btn, bool(e and e.path and not e.cloud_name))
        self.keep_btn.configure(text="Don't keep" if e and e.keep and not e.cloud_name else "Always keep")
        on(self.cloud_btn, bool(e and e.path and not e.cloud_name and connected))
        if e is None:
            text = "Nothing yet. A snapshot is made when the game closes, and a backup before a sync replaces saves."
        elif e.complete:
            text = "The whole save as it was then. Restoring makes the saves on this PC exactly like it."
        elif not e.path:
            text = "It's in the cloud, and is downloaded when you restore it."
        else:
            text = "Only the files that were replaced or deleted then. Restoring puts those back and leaves the rest."
        self.about.configure(text=text)

    def _idle(self) -> bool:
        if self.app.busy:
            self.app.tell("Save history", "Please wait for the current task to finish.")
        return not self.app.busy

    def _save_auto(self):
        self.app.settings.data["snapshots"] = self.auto.get()
        self.app.settings.save()

    def _new(self):
        if self._idle():
            name = simpledialog.askstring("Snapshot", "A name for it, such as “before the last boss” (optional):",
                                          parent=self)
            if name is not None and self._idle():
                self.app.take_snapshot(self.game, " ".join(name.split())[:80], self.reload)

    def _restore(self):
        if self.entry and self._idle():
            self.app.restore_entry(self.game, self.entry, self.reload)

    def _name(self):
        e = self.entry
        if e and self._idle():
            name = simpledialog.askstring("Name", "Name (named ones are never cleaned up):", parent=self,
                                          initialvalue=e.label)
            if name is not None and self._idle():
                self.app.label_entry(self.game, e, name, self.reload)

    def _keep(self):
        if self.entry and self._idle():
            self.app.keep_entry(self.game, self.entry, not self.entry.keep, self.reload)

    def _cloud(self):
        if self.entry and self._idle():
            self.app.upload_entry(self.game, self.entry, self.reload)

    def _delete(self):
        if self.entry and self._idle():
            self.app.delete_entry(self.game, self.entry, self.reload)
