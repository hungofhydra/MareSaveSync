"""The Visual novel look's controls: round buttons, switches, fields, panels and title bars, all drawn with Pillow.

widgets.py hands these out instead of the classic ones while that look is on, so the rest of the app doesn't need to know.
"""
from __future__ import annotations

import tkinter as tk
from functools import lru_cache
from tkinter import font as tkfont
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from . import frameless, sakura_art
from .theme import SERIF, UI, UIB, T, rgb
from .widgets import Btn, TitleBar

ROSE, DEEP, EDGE, PALE = (224, 80, 142), (198, 47, 116), (239, 157, 192), (255, 211, 228)
PLUM, PLUM_EDGE = (92, 24, 63), (255, 179, 208)
WHITE = (255, 255, 255)
K = 3                                   # shapes are drawn this many times larger, for smooth edges


# --------------------------------------------------------------------------- pictures
def _mask(w, h, r):
    m = Image.new("L", (w * K, h * K), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * K - 1, h * K - 1), r * K, fill=255)
    return m.resize((w, h), Image.LANCZOS)


@lru_cache(maxsize=512)
def shape(w: int, h: int, r: float, fill: tuple, edge: tuple | None = None, line: float = 1.5, low: tuple | None = None,
          ring: tuple | None = None) -> Image.Image:
    """A rounded box, see-through around it. low: the colour at its bottom (a gradient). ring: a second line around."""
    big = Image.new("RGBA", (w * K, h * K), (ring or edge or fill)[:3] + (0,))
    d = ImageDraw.Draw(big)
    x = 0.0
    for color, width in ((ring, line), (edge, line)):
        if color:
            d.rounded_rectangle((x * K, x * K, (w - x) * K - 1, (h - x) * K - 1), max(1, (r - x) * K), fill=color)
            x += width
    if low:
        inner = Image.new("L", big.size, 0)
        ImageDraw.Draw(inner).rounded_rectangle((x * K, x * K, (w - x) * K - 1, (h - x) * K - 1), max(1, (r - x) * K), fill=255)
        ramp = Image.linear_gradient("L").resize(big.size)
        big.paste(Image.composite(Image.new("RGB", big.size, low), Image.new("RGB", big.size, fill), ramp), (0, 0), inner)
    else:
        d.rounded_rectangle((x * K, x * K, (w - x) * K - 1, (h - x) * K - 1), max(1, (r - x) * K), fill=fill)
    return big.resize((w, h), Image.LANCZOS)


def stretch(im: Image.Image, w: int, h: int, b: int) -> Image.Image:
    """A small picture made larger without changing its corners (b pixels)."""
    out = Image.new("RGBA", (w, h))
    sw, sh = im.size
    for sx, sxe, x, xe in ((0, b, 0, b), (b, sw - b, b, w - b), (sw - b, sw, w - b, w)):
        for sy, sye, y, ye in ((0, b, 0, b), (b, sh - b, b, h - b), (sh - b, sh, h - b, h)):
            if xe > x and ye > y:
                part = im.crop((sx, sy, sxe, sye))
                out.paste(part if part.size == (xe - x, ye - y) else part.resize((xe - x, ye - y)), (x, y))
    return out


def panel_picture(w, h, r=16, fill=WHITE, edge=(243, 179, 207), line=1.5) -> Image.Image:
    s = 2 * r + 6
    return stretch(shape(s, s, r, fill, edge, line), max(w, s), max(h, s), r + 2)


def text_box(w: int, h: int) -> Image.Image:
    """A visual novel's text box."""
    r, s = 24, 72
    im = Image.new("RGBA", (s * K, s * K), PLUM_EDGE + (0,))
    d = ImageDraw.Draw(im)
    body = PLUM + (242,)
    for x, color in ((0, PLUM_EDGE + (255,)), (3, body), (9, (169, 85, 127, 255)), (10.5, body)):
        d.rounded_rectangle((x * K, x * K, (s - x) * K - 1, (s - x) * K - 1), (r - x * 0.8) * K, fill=color)
    return stretch(im.resize((s, s), Image.LANCZOS), max(w, s), max(h, s), 30)


def onto(back: Image.Image | None, im: Image.Image, color: str) -> Image.Image:
    """im on what is behind it: a picture of its size, else a plain colour."""
    out = back.convert("RGB") if back is not None and back.size == im.size else Image.new("RGB", im.size, color)
    out.paste(im, (0, 0), im)
    return out


# --------------------------------------------------------------------------- buttons
KINDS = {   # kind: (fill, its colour at the bottom, edge, ring, text), then the same under the mouse
    "": ((WHITE, None, EDGE, None, "#a02463"), ((255, 236, 244), None, ROSE, None, "#8c1d55")),
    "default": ((ROSE, DEEP, PALE, DEEP, "#ffffff"), ((236, 104, 160), (212, 60, 130), WHITE, DEEP, "#ffffff")),
    "danger": ((WHITE, None, (168, 18, 63), None, "#a8123f"), ((255, 228, 234), None, (168, 18, 63), None, "#8a0c32")),
    "tab": (((255, 246, 250), None, None, None, "#8a3a63"), ((255, 227, 238), None, None, None, "#8c1d55")),
    "tab on": (((206, 54, 121), None, None, None, "#ffffff"), ((206, 54, 121), None, None, None, "#ffffff")),
}
OFF = ((250, 238, 244), None, (240, 217, 227), None, "#a78597")
FOCUS = (140, 29, 85)


class PillBtn(Btn):
    """Btn, drawn as a pill. size: "" | "big" | "small". It has the classic button's options that the app uses; padding,
    relief and borders don't apply to it. set_behind() gives it the picture it lies on."""

    def __init__(self, master, text="", command=None, kind="", size="", **kw):
        self._kind, self._size, self._cmd = kind, size, command
        self._off = self._over = self._focus = False
        self._behind, self._drawn, self._pic = None, None, None
        scale = {"big": 5, "small": -1}.get(size, 0)
        self._f = tkfont.Font(master, font=[UIB[0], UIB[1] + scale, "bold"])
        back = master.cget("bg")
        tk.Button.__init__(self, master, text=text, command=self._press, bg=back, activebackground=back, relief="flat",
                           overrelief="flat", bd=0, highlightthickness=0, compound="center", font=self._f, padx=0, pady=0,
                           cursor="hand2")
        self.bind("<Enter>", lambda e: self._set(_over=True), add="+")
        self.bind("<Leave>", lambda e: self._set(_over=False), add="+")
        self.bind("<FocusIn>", lambda e: self._set(_focus=True), add="+")
        self.bind("<FocusOut>", lambda e: self._set(_focus=False), add="+")
        self.bind("<Configure>", lambda e: self._paint(), add="+")
        self._paint()

    def _press(self):
        if not self._off and self._cmd:
            self._cmd()

    def _set(self, **kw):
        self.__dict__.update(kw)
        self._paint()

    def natural(self) -> tuple:
        text = str(self.cget("text"))
        h = self._f.metrics("linespace") + {"big": 24, "small": 7}.get(self._size, 14)
        return max(h, self._f.measure(text) + {"big": 60, "small": 24}.get(self._size, 32)) if len(text) > 1 else h, h

    def _look(self):
        kind = self._kind if self._kind in KINDS else ""
        return OFF if self._off else KINDS[kind][self._over]

    def _paint(self):
        w, h = self.natural()
        real = self.winfo_width()
        if self._behind is None and real > w:           # packed to fill its row
            w = real
        fill, low, edge, ring, ink = self._look()
        if self._focus and not self._off:
            ring = FOCUS
        key = (w, h, fill, low, edge, ring, ink, id(self._behind))
        if key == self._drawn:
            return
        self._drawn = key
        im = shape(w, h, h / 2, fill, edge, 1.5, low, ring)
        self._pic = ImageTk.PhotoImage(onto(self._behind, im, str(self.cget("bg"))), master=self)
        tk.Button.configure(self, image=self._pic, fg=ink, activeforeground=ink, width=self.natural()[0], height=h)

    def set_behind(self, picture):
        self._behind = picture
        self._paint()

    def configure(self, cnf=None, **kw):
        kw = {**(cnf or {}), **kw}
        if not kw:
            return tk.Button.configure(self)
        if "command" in kw:
            self._cmd = kw.pop("command")
        if "state" in kw:                               # (Tk would draw a grid of dots over a picture)
            self._off = str(kw.pop("state")) == "disabled"
            tk.Button.configure(self, cursor="arrow" if self._off else "hand2", takefocus=0 if self._off else 1)
        if "text" in kw:
            tk.Button.configure(self, text=kw.pop("text"))
        for k in ("padx", "pady", "relief", "bd", "font", "width"):
            kw.pop(k, None)
        if kw:
            tk.Button.configure(self, **kw)
        self._paint()

    config = configure

    def cget(self, key):
        return ("disabled" if self._off else "normal") if key == "state" else tk.Button.cget(self, key)

    def state(self, spec):
        self.configure(state="disabled" if "disabled" in spec else "normal")


class PillTab(PillBtn):
    """One of a row of choices sharing a variable (a radio button)."""

    def __init__(self, master, text, var, value, command=None):
        self._var, self._value = var, value
        super().__init__(master, text, kind="tab on" if var.get() == value else "tab")
        self._then = command
        self._cmd = self._choose
        self._trace = var.trace_add("write", lambda *a: self._set(_kind="tab on" if var.get() == value else "tab"))
        self.bind("<Destroy>", lambda e: self._forget(), add="+")

    def _choose(self):
        self._var.set(self._value)
        if self._then:
            self._then()

    def _forget(self):
        if self._trace:
            self._var.trace_remove("write", self._trace)
            self._trace = None


@lru_cache(maxsize=8)
def _switch(on: bool, off: bool) -> Image.Image:
    im = Image.new("RGBA", (46, 22), (255, 255, 255, 0))
    back = (232, 206, 218) if off else (206, 54, 121) if on else (185, 139, 161)
    im.paste(shape(36, 20, 10, back), (0, 1))
    im.alpha_composite(shape(14, 14, 7, WHITE), (19 if on else 3, 4))
    return im


class Switch(tk.Checkbutton):
    """A check box, drawn as a switch."""

    def __init__(self, master, text, var, command=None):
        back = master.cget("bg")
        self._pics = {(on, off): ImageTk.PhotoImage(onto(None, _switch(on, off), str(back)), master=master)
                      for on in (False, True) for off in (False, True)}
        super().__init__(master, text=text, variable=var, command=command, bg=back, activebackground=back, selectcolor=back,
                         fg=T["ink"], activeforeground=T["dark"], font=UI, bd=0, highlightthickness=0, indicatoron=False,
                         relief="flat", offrelief="flat", overrelief="flat", compound="left", cursor="hand2", padx=0, pady=3,
                         image=self._pics[False, False], selectimage=self._pics[True, False])

    def configure(self, cnf=None, **kw):
        kw = {**(cnf or {}), **kw}
        if "state" in kw:
            off = str(kw.pop("state")) == "disabled"
            tags = [t for t in self.bindtags() if t != "Checkbutton"]
            self.bindtags(tags if off else [tags[0], "Checkbutton", *tags[1:]])
            kw.update(image=self._pics[False, off], selectimage=self._pics[True, off], takefocus=0 if off else 1,
                      fg="#a78597" if off else T["ink"], cursor="arrow" if off else "hand2")
        return super().configure(**kw)

    config = configure


# --------------------------------------------------------------------------- panels
class Panel(tk.Frame):
    """A white box with round corners. Pack things in it like in any frame."""

    def __init__(self, master, fill=None, pad=8, r=16, edge=(243, 179, 207), padx=None, pady=None):
        fill = fill or T["field"]
        super().__init__(master, bg=fill, padx=pad if padx is None else padx, pady=pad if pady is None else pady)
        self._r, self._fill, self._edge, self._behind, self._drawn = r, rgb(fill), edge, None, None
        self._back = tk.Label(self, bd=0, highlightthickness=0, padx=0, pady=0, bg=master.cget("bg"))
        self._back.place(x=0, y=0, relwidth=1, relheight=1, bordermode="outside")
        self.bind("<Configure>", lambda e: self._paint())

    def set_behind(self, picture):
        """picture: what is behind it, of its size."""
        self._behind, self._drawn = picture, None
        self._paint()

    def _paint(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8 or (w, h) == self._drawn:
            return
        self._drawn = (w, h)
        im = panel_picture(w, h, self._r, self._fill, self._edge)
        im = im.crop((0, 0, w, h))
        self._pic = ImageTk.PhotoImage(onto(self._behind, im, str(self.master.cget("bg"))), master=self)
        self._back.configure(image=self._pic)


def group(parent, title):
    """A titled box."""
    p = Panel(parent, fill=T["face"], pad=14)
    tk.Label(p, text=title, bg=T["face"], fg=T["grid_add_ink"], font=[SERIF, 13, "bold"]).pack(anchor="w", pady=(0, 6))
    return p


# --------------------------------------------------------------------------- windows
class NamePlate(TitleBar):
    """The top of a window: its title, a close button, and what you hold to move it. The window loses its own title bar."""

    def __init__(self, master, text, icon=None, buttons=None, active=True):
        tk.Canvas.__init__(self, master, width=60, height=52, highlightthickness=0, bd=0, bg=T["face"])
        self.text, self._pics = text, []
        self._font = tkfont.Font(master, font=[SERIF, 16, "bold"])
        self.top = self.winfo_toplevel()
        self._from = None
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", self._hold)
        self.bind("<B1-Motion>", self._move)
        if isinstance(self.top, tk.Toplevel):
            self.fixed = not any(self.top.resizable())
            self.top.configure(bg=T["face"], highlightthickness=1, highlightbackground="#ef9dc0", highlightcolor="#ef9dc0")
            if self.fixed:
                self.top.overrideredirect(True)
            else:
                self.top.bind("<Map>", lambda e: self._extend(), add="+")
                self.top.bind("<Configure>", lambda e: self._extend(), add="+")
            self.top.attributes("-alpha", 0.0)          # until it's in its place
            self.after_idle(self._show)
            self.top.bind("<Escape>", lambda e: self._close(), add="+")

    def _extend(self):
        if self.top.winfo_exists():
            frameless.extend(self.top)

    def _show(self):
        if not self.top.winfo_exists():
            return
        self._extend() if not self.fixed else None
        self.top.update_idletasks()
        center(self.top, self.top.master)
        self.top.attributes("-alpha", 1.0)
        if self.fixed:                                  # Windows doesn't activate a window without a frame
            focus = self.top.focus_lastfor()
            self.top.focus_force()
            if focus is not None and focus is not self.top:
                focus.focus_set()

    def _hold(self, e):
        if e.x > self.winfo_width() - 48:
            return
        if self.fixed:
            self._from = e.x_root - self.top.winfo_rootx(), e.y_root - self.top.winfo_rooty()
        else:
            frameless.drag(self.top)

    def _move(self, e):
        if self._from:
            self.top.geometry(f"+{e.x_root - self._from[0]}+{e.y_root - self._from[1]}")

    def _close(self):
        script = self.tk.call("wm", "protocol", str(self.top), "WM_DELETE_WINDOW")
        self.tk.eval(script) if script else self.top.destroy()

    def _draw(self, over=False):
        self.delete("all")
        w = max(self.winfo_width(), 60)
        heart = ImageTk.PhotoImage(onto(None, sakura_art.heart(18, ROSE), T["face"]), master=self)
        x = ImageTk.PhotoImage(onto(None, shape(30, 30, 15, (255, 227, 238) if over else WHITE, EDGE), T["face"]), master=self)
        self._pics = [heart, x]
        self.create_image(18, 28, image=heart, anchor="w")
        text = self.text
        while len(text) > 1 and self._font.measure(text) > w - 110:
            text = text[:-2] + "…"
        self.create_text(44, 27, text=text, fill="#b32a6b", font=self._font, anchor="w")
        self.create_image(w - 14, 27, image=x, anchor="e", tags="close")
        self.create_line(w - 34, 22, w - 24, 32, fill="#a02463", width=2, capstyle="round", tags="close")
        self.create_line(w - 34, 32, w - 24, 22, fill="#a02463", width=2, capstyle="round", tags="close")
        self.tag_bind("close", "<ButtonRelease-1>", lambda e: self._close())
        self.tag_bind("close", "<Enter>", lambda e: None if over else self._draw(True))
        self.tag_bind("close", "<Leave>", lambda e: self._draw() if over and e.x < w - 45 or e.y > 44 or e.y < 11 else None)


def center(win, parent):
    """Over its parent, or on the screen when that isn't showing."""
    w, h = max(win.winfo_width(), win.winfo_reqwidth()), max(win.winfo_height(), win.winfo_reqheight())
    if parent is not None and parent.winfo_viewable():
        x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - h) // 3
        x, y = max(parent.winfo_vrootx(), x), max(0, y)
    else:
        x, y = (win.winfo_screenwidth() - w) // 2, (win.winfo_screenheight() - h) // 3
    if y + h > win.winfo_screenheight() - 44:           # not under the taskbar
        y = max(0, win.winfo_screenheight() - 44 - h)
    win.geometry(f"+{x}+{y}")


# --------------------------------------------------------------------------- fields, lists, tabs (ttk)
def style(root) -> None:
    """The "novel" ttk theme: made once for each Tk, then used."""
    s = ttk.Style(root)
    if "novel" not in s.theme_names():
        _make_theme(root, s)
    s.theme_use("novel")
    for key, val in (("background", T["field"]), ("foreground", T["ink"]), ("selectBackground", T["navy"]),
                     ("selectForeground", T["hi"]), ("font", UI), ("borderWidth", 0), ("relief", "flat"),
                     ("highlightThickness", 1), ("highlightBackground", "#ef9dc0"), ("highlightColor", "#ef9dc0")):
        root.option_add(f"*TCombobox*Listbox.{key}", val)


def _make_theme(root, s):
    keep = root._novel_pictures = []

    def pic(im):
        keep.append(ImageTk.PhotoImage(im, master=root))
        return keep[-1]

    def pad(im, l, t, r, b):
        out = Image.new("RGBA", (im.width + l + r, im.height + t + b), (255, 255, 255, 0))
        out.paste(im, (l, t))
        return out
    s.theme_create("novel", parent="clam")
    s.theme_use("novel")
    face, field, ink = T["face"], T["field"], T["ink"]
    f = lambda edge, fill=WHITE: pic(shape(32, 32, 15, fill, edge))  # noqa: E731
    s.element_create("Novel.field", "image", f((221, 141, 176)), ("disabled", f((240, 217, 227), (250, 238, 244))),
                     ("focus", f(DEEP)), border=15, padding=0, sticky="nsew")
    s.element_create("Novel.combo", "image", f((221, 141, 176)), ("disabled", f((240, 217, 227), (250, 238, 244))),
                     ("focus", f(DEEP)), ("active", f(ROSE)), border=15, padding=0, sticky="nsew")
    s.element_create("Novel.read", "image", f((251, 220, 233), (255, 250, 252)), border=15, padding=0, sticky="nsew")
    arrow = Image.new("RGBA", (24 * K, 12 * K), (160, 36, 99, 0))
    ImageDraw.Draw(arrow).line([(4 * K, 3 * K), (9 * K, 8 * K), (14 * K, 3 * K)], fill=(160, 36, 99, 255), width=2 * K, joint="curve")
    s.element_create("Novel.arrow", "image", pic(arrow.resize((24, 12), Image.LANCZOS)), sticky="")
    for name, size in (("Vertical", (12, 32)), ("Horizontal", (32, 12))):
        def thumb(c, size=size):
            return pic(pad(shape(size[0] - 4, size[1] - 4, 4, c), 2, 2, 2, 2))
        s.element_create(f"Novel.{name}.Scrollbar.thumb", "image", thumb((240, 176, 203)), ("disabled", thumb((255, 255, 255))),
                         ("pressed", thumb(DEEP)), ("active", thumb(ROSE)), border=6, sticky="nsew")
        s.element_create(f"Novel.{name}.Scrollbar.trough", "image", pic(Image.new("RGBA", size, (255, 255, 255, 0))),
                         border=2, sticky="nsew")
        s.layout(f"{name}.TScrollbar", [(f"Novel.{name}.Scrollbar.trough", {"sticky": "nsew", "children": [
            (f"Novel.{name}.Scrollbar.thumb", {"expand": "1", "sticky": "nsew"})]})])
    tab = lambda c: pic(pad(shape(36, 32, 15, c), 0, 0, 6, 8))  # noqa: E731
    s.element_create("Novel.tab", "image", tab(rgb(face)), ("selected", tab((206, 54, 121))), ("active", tab((255, 227, 238))),
                     border=(16, 15, 22, 23), padding=0, sticky="nsew")

    s.configure(".", background=face, foreground=ink, font=UI, bordercolor=T["shadow"], lightcolor=face, darkcolor=face,
                troughcolor=field, focuscolor=face, selectbackground=T["navy"], selectforeground=T["hi"], insertcolor=ink)
    s.layout("TEntry", [("Novel.field", {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
    s.configure("TEntry", padding=(12, 6), foreground=ink)
    s.layout("TCombobox", [("Novel.combo", {"sticky": "nsew", "children": [
        ("Novel.arrow", {"side": "right", "sticky": ""}),
        ("Combobox.padding", {"expand": "1", "sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]})]})])
    s.configure("TCombobox", padding=(12, 6, 0, 6), foreground=ink)
    s.map("TCombobox", foreground=[("readonly", ink)], selectbackground=[("readonly", field)],
          selectforeground=[("readonly", ink)])
    s.layout("Read.TLabel", [("Novel.read", {"sticky": "nsew", "children": [
        ("Label.padding", {"sticky": "nsew", "children": [("Label.label", {"sticky": "nsew"})]})]})])
    s.configure("Read.TLabel", padding=(12, 6), foreground=ink)
    for name in ("TScrollbar", "Vertical.TScrollbar", "Horizontal.TScrollbar"):
        s.configure(name, background=face, borderwidth=0)
    s.configure("Treeview", background=field, fieldbackground=field, foreground=ink, rowheight=30, borderwidth=0, font=UI,
                bordercolor=field, lightcolor=field, darkcolor=field)
    s.configure("Treeview.Heading", background="#fdeaf2", foreground=T["muted"], relief="flat", borderwidth=0, padding=(6, 6),
                font=UI, bordercolor="#fdeaf2", lightcolor="#fdeaf2", darkcolor="#fdeaf2")
    s.map("Treeview.Heading", background=[("active", "#fbdce9")])
    s.map("Treeview", background=[("selected", "#ffd3e4")], foreground=[("selected", ink)])
    s.layout("TNotebook", [("Notebook.client", {"sticky": "nsew"})])
    s.configure("TNotebook", background=face, borderwidth=0, tabmargins=(0, 0, 0, 0), bordercolor=face, lightcolor=face,
                darkcolor=face)
    s.layout("TNotebook.Tab", [("Novel.tab", {"sticky": "nsew", "children": [
        ("Notebook.padding", {"sticky": "nsew", "children": [("Notebook.label", {"sticky": ""})]})]})])
    s.configure("TNotebook.Tab", background=face, foreground="#8a3a63", padding=(18, 6, 24, 14), borderwidth=0, font=UIB)
    s.map("TNotebook.Tab", foreground=[("selected", "#ffffff")], background=[("selected", face)], expand=[("selected", (0, 0, 0, 0))])
