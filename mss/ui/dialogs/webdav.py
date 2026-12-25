"""Signing in to a WebDAV server (Nextcloud, ownCloud, a NAS, …) to keep the saves there."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING

from ..theme import T
from ..widgets import Btn, TitleBar, center_modal, label

if TYPE_CHECKING:
    from ..app import App


class WebDavDialog(tk.Toplevel):
    """result: {"webdav_url", "webdav_user", "webdav_password"}, or None if cancelled."""

    def __init__(self, app: App, parent):
        super().__init__(parent)
        self.result = None
        self.title("WebDAV storage")
        self.configure(bg=T["face"])
        self.resizable(False, False)
        self.transient(parent)
        TitleBar(self, "WebDAV storage", app.icon16).pack(fill="x", padx=2, pady=2)
        f = tk.Frame(self, bg=T["face"], padx=14, pady=10)
        f.pack(fill="both", expand=True)
        label(f, "Saves go to a MareSaveSync folder at this address. For Nextcloud it's\n"
                 "https://<server>/remote.php/dav/files/<user name>", justify="left").pack(anchor="w", pady=(0, 8))
        s = app.settings.data
        self.vars = {}
        for key, text in (("webdav_url", "Address:"), ("webdav_user", "User name:"), ("webdav_password", "Password:")):
            r = tk.Frame(f, bg=T["face"])
            r.pack(fill="x", pady=(0, 6))
            label(r, text, width=11, anchor="w").pack(side="left")
            self.vars[key] = tk.StringVar(value=s.get(key, ""))
            tk.Entry(r, textvariable=self.vars[key], width=52, show="•" if key == "webdav_password" else "",
                     **app._field(r)).pack(side="left", fill="x", expand=True)
        label(f, "The password is saved on this PC as plain text (data\\config.json). Use an app password if your\n"
                 "server has them (Nextcloud: Settings → Security), so you can take it back at any time.",
              muted=True, justify="left").pack(anchor="w", pady=(2, 0))
        b = tk.Frame(f, bg=T["face"])
        b.pack(fill="x", pady=(12, 0))
        Btn(b, "Cancel", self.destroy).pack(side="right")
        Btn(b, "Use", self._done, kind="default", padx=18).pack(side="right", padx=6)
        center_modal(self, parent)

    def _done(self):
        got = {k: v.get() if k == "webdav_password" else v.get().strip() for k, v in self.vars.items()}
        url = got["webdav_url"].lower()
        if not url.startswith(("https://", "http://")):
            messagebox.showerror("WebDAV", "The address must start with https:// (or http://).", parent=self)
            return
        if url.startswith("http://") and got["webdav_password"] and not messagebox.askyesno(
                "WebDAV", "This address isn't encrypted (http://): others on the network can read the password and "
                "your saves.\n\nUse it anyway?", icon="warning", parent=self):
            return
        self.result = got
        self.destroy()
