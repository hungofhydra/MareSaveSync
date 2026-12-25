"""Short questions and messages. The same functions as tkinter's messagebox and simpledialog, which they are, except in the
Visual novel look: there they're windows of its own."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog

from .theme import T, novel
from .widgets import Btn, TitleBar, entry, label


class _Box(tk.Toplevel):
    """Shows a text, waits, and leaves the answer in .result."""

    def __init__(self, parent, title, text, buttons, cancel=None, ask=False, value=""):
        super().__init__(parent)
        self.result = self.cancel = cancel
        self.title(title)
        self.resizable(False, False)
        if parent.winfo_viewable():             # one that belongs to a hidden window (in the tray) would be hidden too
            self.transient(parent)
        else:
            self.attributes("-topmost", True)
        TitleBar(self, title).pack(fill="x", padx=2, pady=(2, 0))
        f = tk.Frame(self, bg=T["face"], padx=22, pady=8)
        f.pack(fill="both", expand=True)
        label(f, text, justify="left", wraplength=460).pack(anchor="w")
        self.entry = None
        if ask:
            self.entry = entry(f, width=48)
            self.entry.insert(0, value)
            self.entry.selection_range(0, "end")
            self.entry.pack(fill="x", pady=(10, 0))
        b = tk.Frame(self, bg=T["face"], padx=20)
        b.pack(fill="x", pady=(10, 18))
        tk.Frame(b, bg=T["face"], width=300, height=1).pack()       # not too narrow for its title
        self.buttons = {}
        for name, answer, kind in reversed(buttons):
            self.buttons[name] = w = Btn(b, name, lambda a=answer: self._done(a), kind=kind)
            w.pack(side="right", padx=(8, 0))
            w.bind("<Return>", lambda e, a=answer: self._done(a) or "break")
        first = next(answer for _n, answer, kind in buttons if kind)
        self.bind("<Return>", lambda e: self._done(first))
        self.protocol("WM_DELETE_WINDOW", lambda: self._done(self.cancel))
        (self.entry or self.buttons[buttons[0][0]]).focus_set()
        self.update_idletasks()
        self.wait_visibility()
        self.grab_set()
        self.wait_window()

    def _done(self, answer):
        self.result = self.entry.get() if self.entry is not None and answer is True else answer
        self.destroy()


def _over(parent):
    """The window a question is about. While one is open, others can't be used, also after it closes."""
    held = parent.grab_current()
    return held.winfo_toplevel() if held is not None else None


def _show(parent, *a, **kw):
    held = _over(parent)
    got = _Box(parent, *a, **kw).result
    if held is not None and held.winfo_exists():
        held.grab_set()
    return got


def askyesno(title, message, icon="question", parent=None) -> bool:
    if not novel():
        return messagebox.askyesno(title, message, icon=icon, parent=parent)
    return bool(_show(parent, title, message, [("Yes", True, "default"), ("No", False, "")], cancel=False))


def _tell(kind, title, message, parent):
    if not novel():
        getattr(messagebox, kind)(title, message, parent=parent)
        return
    _show(parent, title, message, [("OK", None, "default")])


def showinfo(title, message, parent=None):
    _tell("showinfo", title, message, parent)


def showwarning(title, message, parent=None):
    _tell("showwarning", title, message, parent)


def showerror(title, message, parent=None):
    _tell("showerror", title, message, parent)


def askstring(title, prompt, parent=None, initialvalue=None) -> str | None:
    if not novel():
        return simpledialog.askstring(title, prompt, parent=parent, initialvalue=initialvalue)
    return _show(parent, title, prompt, [("OK", True, "default"), ("Cancel", None, "")], ask=True, value=initialvalue or "")
