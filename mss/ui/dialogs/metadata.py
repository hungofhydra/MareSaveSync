"""Pick which game this is (for its name and description) and its cover and banner: search a source or use your
own images.

Used for "Game info & artwork…" on an existing game: it starts with the current artwork, and only what's picked
changes. Also used when adding a game (add=True): then everything starts with the first image found, and nothing is
saved here; .result says what was chosen and the caller creates the game with it.
"""
from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog, ttk
from typing import TYPE_CHECKING

from ...art import images
from ...art import sources as art_sources
from ...art.picks import Picks
from ...info import format as info_format
from ...info import sources as info_sources
from ..theme import UI, T
from ..widgets import Btn, TitleBar, check, choice, entry, group, label, well

try:
    from PIL import ImageTk
    from .. import theme_art
except Exception:
    ImageTk = theme_art = None

if TYPE_CHECKING:
    from ..app import App


LOGO_BG = "#5a5a70"         # logos are see-through, and may be white or black


# The images you can pick: art key -> what the source calls them, and how they're laid out (8 per page).
KINDS = {
    "grid": dict(api="grids", noun="cover", w=100, h=150, cols=4),
    "hero": dict(api="heroes", noun="banner", w=212, h=68, cols=2),
    "tile": dict(api="tiles", noun="wide cover", w=140, h=65, cols=3),       # for fullscreen mode's wide themes
    "logo": dict(api="logos", noun="logo", w=140, h=65, cols=3),             # drawn on the banner
}


def logo_tile(path, w, h):
    from PIL import Image, ImageOps
    tile = Image.new("RGB", (w, h), LOGO_BG)
    try:
        with Image.open(path) as im:
            im = ImageOps.contain(im.convert("RGBA"), (w - 12, h - 12))
            tile.paste(im, ((w - im.width) // 2, (h - im.height) // 2), im)
    except Exception:
        pass        # no image: just the background
    return tile


class MetadataDialog(tk.Toplevel):
    """result (add mode only): None = cancelled, {} = add without choosing (looked up automatically later),
    or {"name": library name, "art": art dict or None, "info": info dict or None}."""

    def __init__(self, app: App, game, add=False):
        super().__init__(app)
        self.app, self.game, self.add = app, game, add
        self.result = None
        title = f"Add game — {game}" if add else f"Game info & artwork — {game}"
        self.title(title)
        self.configure(bg=T["face"])
        self.resizable(False, False)
        self.transient(app)
        self.q: queue.Queue = queue.Queue()
        self.results: list = []
        self.thumbs: list = []
        self.infos: dict = {}       # result id -> info dict (None while loading / if the lookup failed)
        self.kind = "grid"          # which images are showing: a key of KINDS
        self.imgs = {k: [] for k in KINDS}
        self.loaded = {k: None for k in KINDS}      # game id the images in .imgs are (being) loaded for
        self.picks = Picks({} if add else app.art_info(game))
        self.cur_files = {}         # kind -> local file of the current image
        self.info_from = None       # existing game: (info_api, result) to take the name and description from
        self.waiting = False        # saving, or getting everything from a game
        self.custom = {k: None for k in KINDS}      # an image picked from a file: {"url": "custom:…", "_file": path}
        self.offer_name = None      # add mode: official name offered instead of the typed one
        self.api = self.info_api = None
        self.gen = 0                # bumped on source change so late replies from the old source are dropped
        TitleBar(self, title, app.icon16).pack(fill="x", padx=2, pady=2)
        f = tk.Frame(self, bg=T["face"], padx=12, pady=10)
        f.pack(fill="both", expand=True)
        if add:
            label(f, "Which game is this? Pick it on the left for its name and description, then click a cover "
                  "and a banner.",
                  bold=True).pack(anchor="w", pady=(0, 6))
        r = tk.Frame(f, bg=T["face"])
        r.pack(fill="x")
        label(r, "Source:").pack(side="left")
        names = list(art_sources.SOURCES)
        cur = app.settings.data.get("art_source")
        self.source = tk.StringVar(value=cur if cur in names else art_sources.DEFAULT)
        cb = ttk.Combobox(r, textvariable=self.source, values=names, state="readonly", width=16, font=UI)
        cb.pack(side="left", padx=(6, 12))
        cb.bind("<<ComboboxSelected>>", lambda e: self._set_source())
        label(r, "Search:").pack(side="left")
        self.term = tk.StringVar(value=game)
        en = entry(r, textvariable=self.term, width=40)
        en.pack(side="left", padx=6, fill="x", expand=True)
        en.bind("<Return>", lambda e: self.search())
        Btn(r, "Search", self.search).pack(side="left")

        body = tk.Frame(f, bg=T["face"])
        body.pack(fill="both", expand=True, pady=8)
        lc = tk.Frame(body, bg=T["face"])
        lc.pack(side="left", fill="y")
        self.res_list = tk.Listbox(lc, width=34, height=14, activestyle="none", exportselection=False,
                                   **app._field(lc))
        self.res_list.pack(fill="both", expand=True)
        self.all_btn = Btn(lc, "Use everything from this game", self.use_everything)
        if not add:
            self.all_btn.pack(fill="x", pady=(6, 0))
        self.res_list.bind("<<ListboxSelect>>", lambda e: self._on_select())
        rc = tk.Frame(body, bg=T["face"])
        rc.pack(side="left", fill="both", expand=True, padx=(8, 0))
        kr = tk.Frame(rc, bg=T["face"])
        kr.pack(fill="x", pady=(0, 4))
        self.kind_var = tk.StringVar(value=self.kind)
        self.tabs = {}
        for k, spec in KINDS.items():
            self.tabs[k] = choice(kr, spec["noun"].capitalize(), self.kind_var, k, self._set_kind, button=True)
            self.tabs[k].pack(side="left")
        tf = well(rc, bg=T["grid"])
        tf.pack(fill="both", expand=True)
        g = KINDS["grid"]
        self.canvas = tk.Canvas(tf, bg=T["grid"], width=g["cols"] * (g["w"] + 12) + 12, height=2 * (g["h"] + 12) + 12,
                                highlightthickness=0)
        self.canvas.pack()

        pv = group(f, "Game info" if add else "Info of the game selected above", font=UI, padx=8, pady=6)
        pv.pack(fill="x")
        self.pv_name = label(pv, "", bold=True, anchor="w")
        self.pv_name.pack(fill="x")
        self.pv_meta = label(pv, "", muted=True, anchor="w", justify="left", wraplength=880)
        self.pv_meta.pack(fill="x")
        self.pv_desc = label(pv, "", anchor="w", justify="left", wraplength=880)
        self.pv_desc.pack(fill="x", pady=(4, 0))
        self.use_official = tk.BooleanVar(value=True)
        self.official_chk = check(pv, "", self.use_official)
        self.take_info = tk.BooleanVar(value=False)
        self.info_chk = check(pv, "", self.take_info, self._toggle_info)
        if not add:
            self.info_chk.pack(anchor="w", pady=(6, 0))

        self.status = label(f, "", muted=True)
        self.status.pack(anchor="w", pady=(6, 0))
        self.summary = label(f, "", bold=True)
        if not add:
            self.summary.pack(anchor="w")
        b = tk.Frame(f, bg=T["face"])
        b.pack(fill="x", pady=(8, 0))
        self.page = 0
        Btn(b, "◀", lambda: self._turn(-1)).pack(side="left")
        Btn(b, "▶", lambda: self._turn(1)).pack(side="left", padx=4)
        Btn(b, "Use image from file…", self.pick_file).pack(side="left", padx=(12, 0))
        Btn(b, "Cancel", self.destroy).pack(side="right")
        if add:
            Btn(b, "Skip", self._skip).pack(side="right", padx=(6, 0))
        self.ok_btn = Btn(b, "Add game" if add else "Use this", self.apply, kind="default")
        self.ok_btn.pack(side="right", padx=6)
        self._show_preview(None)
        self.grab_set()
        self.after(100, self._pump)
        self._set_source()
        if add:
            self.wait_window()
        else:
            self._find_current()

    # ------------------------------------------------------------- sources
    def _set_source(self):
        name = self.source.get()
        src = art_sources.SOURCES[name]
        if self.app.settings.data.get("art_source") != name:
            self.app.settings.data["art_source"] = name
            if name in info_sources.SOURCES:        # game info comes from the same service as the artwork
                self.app.settings.data["info_source"] = name
            self.app.settings.save()
        self.gen += 1
        self.waiting = False
        self.results, self.infos, self.page = [], {}, 0
        for k in KINDS:
            self._reset_kind(k)
        self.res_list.delete(0, "end")
        self._render()
        self._show_preview(None)
        key = src.key(self.app.settings.data)
        if not key:
            self.api = self.info_api = None
            self.status.configure(text=f"Add your {name} API key in Settings → Artwork to search. "
                                       "You can still use an image from a file.")
            return
        self.api = src.make(key)
        isrc = info_sources.SOURCES.get(name)            # the same service's game info, if it has any
        self.info_api = isrc.make(isrc.key(self.app.settings.data)) if isrc else None
        self.search()

    def _bg(self, fn, done, always=False):
        """fn in the background, then done(its result) here. always: even if the source was changed meanwhile."""
        gen = None if always else self.gen

        def w():
            try:
                self.q.put((gen, done, fn(), None))
            except Exception as ex:
                self.q.put((gen, done, None, ex))
        threading.Thread(target=w, daemon=True).start()

    def _pump(self):
        try:
            while True:
                gen, done, res, ex = self.q.get_nowait()
                if gen not in (None, self.gen):
                    continue
                if ex:
                    self.status.configure(text=f"Error: {ex}")
                    self.waiting = False
                    self._refresh()
                else:
                    done(res)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._pump)

    def search(self):
        if not self.api:
            return
        self.status.configure(text="Searching…")
        term = self.term.get()          # tk variables are only for the main thread
        self._bg(lambda: self.api.search(term), self._show_results)

    def _show_results(self, res):
        self.results = res
        self.res_list.delete(0, "end")
        for r in res:
            year = time.strftime(" (%Y)", time.gmtime(r["release_date"])) if r.get("release_date") else ""
            self.res_list.insert("end", f" {r.get('name', '?')}{year}")
        self.status.configure(text=f"{len(res)} result(s)." if res else "Nothing found — try another name.")
        if res:
            self.res_list.selection_set(0)
            self._on_select()

    def _selected(self):
        sel = self.res_list.curselection()
        return self.results[sel[0]] if sel and self.api else None

    def _on_select(self):
        r = self._selected()
        if not r:
            return
        for k in KINDS:
            if self.loaded[k] != r["id"]:
                self._reset_kind(k)
        self._load_images(self.kind, r["id"])
        self._load_info(r)

    # ---------------------------------------------------------- game info
    def _load_info(self, r):
        gid = r["id"]
        if gid in self.infos or not self.info_api:
            self._show_preview(self.infos.get(gid), r)
            return
        self.infos[gid] = None
        self.pv_name.configure(text=r.get("name", ""))
        self.pv_meta.configure(text="")
        self.pv_desc.configure(text="Looking up game info…")

        def done(info):
            self.infos[gid] = info
            if (self._selected() or {}).get("id") == gid:
                self._show_preview(info, r)
        self._bg(lambda: self.info_api.fetch(self.game, gid), done)

    def _show_preview(self, info, r=None):
        if not r:
            self.pv_name.configure(text=self.game)
            self.pv_meta.configure(text="")
            self.pv_desc.configure(text="Pick a game from the search results to see its name and description.")
            self.offer_name = None
            self.official_chk.pack_forget()
            self._refresh()
            return
        self._refresh()
        name = (info or {}).get("name") or r.get("name") or self.game
        self.pv_name.configure(text=name)
        if info_format.found(info):
            meta, tags = info_format.summary(info)
            self.pv_meta.configure(text="\n".join(x for x in (meta, tags) if x))
            self.pv_desc.configure(text=info.get("description") or "No description available for this game.")
        else:
            self.pv_meta.configure(text="")
            self.pv_desc.configure(text="No game info available.")
        self.offer_name = name if self.add and info_format.found(info) and name != self.game else None
        if self.offer_name:
            self.official_chk.configure(text=f"Call it “{name}” in the library (you typed “{self.game}”)")
            self.official_chk.pack(anchor="w", pady=(6, 0))
        else:
            self.official_chk.pack_forget()

    def _toggle_info(self):
        r = self._selected()
        self.info_from = (self.info_api, r) if self.take_info.get() and r else None
        self._refresh()

    # ------------------------------------------------------ what will change
    def _refresh(self):
        """Show what "Use this" will change (existing game)."""
        self.ok_btn.state(["disabled"] if self.waiting else ["!disabled"])
        if self.add:
            return
        changes = []
        for k, spec in KINDS.items():
            changed = k in self.picks.picked
            self.tabs[k].configure(text=("● " if changed else "") + spec["noun"].capitalize())
            if changed:
                changes.append(spec["noun"] + ("" if self.picks.shown(k) else " (removed)"))
        r = self._selected()
        # Once ticked it stays with that game, so looking for a banner under another one doesn't change it.
        src = self.info_from[1] if self.info_from else r if self.info_api else None
        self.take_info.set(bool(self.info_from))
        self.info_chk.configure(state="normal" if src else "disabled",
                                text="Also change the name and description to those of "
                                     + (f"“{src.get('name', '?')}”" if src else "the selected game"))
        if self.info_from:
            changes.append("name and description")
        self.summary.configure(text="Will change: " + ", ".join(changes) if changes
                               else "Nothing picked yet: everything stays as it is.")
        self.all_btn.state(["!disabled"] if r and not self.waiting else ["disabled"])
        if not changes:
            self.ok_btn.state(["disabled"])

    def _match(self):
        r = self._selected()
        return art_sources.SOURCES[self.source.get()].match(r) if r else None

    def _find_current(self):
        """Get the current images, if they aren't on this PC yet."""
        def work():
            files = {}
            for k in KINDS:
                try:
                    files[k] = str(images.fetch(self.picks.current.get(k)) or "")
                except Exception:
                    files[k] = None
            return files

        def done(files):
            self.cur_files = files
            self._render()
        self._bg(work, done, always=True)

    def use_everything(self):
        """Pick all of the selected game's images and its info, for a game that was matched to the wrong one."""
        r, api, match = self._selected(), self.api, self._match()
        if not r or self.waiting:
            return
        self.waiting = True
        self.status.configure(text=f"Getting everything from {r.get('name', 'this game')}…")
        self._refresh()
        kinds = [k for k in KINDS if not self.picks.clicked(k)]

        def work():
            found = {}
            for k in kinds:
                im = dict(next((i for i in api.images(KINDS[k]["api"], r["id"]) if i.get("safe", True)), {"url": ""}))
                try:
                    im["_file"] = str(images.fetch(im.get("thumb") or im["url"]) or "")
                except Exception:
                    im["_file"] = None
                found[k] = im
            return found

        def done(found):
            self.waiting = False
            self.picks.take_all(found, match)
            self.info_from = (self.info_api, r) if self.info_api else None
            self._render()
            self.status.configure(text="Everything is from this game now. You can still change each image, or click "
                                       "the current one to keep it.")
        self._bg(work, done)

    # ------------------------------------------------------ covers & banners
    def _reset_kind(self, k):
        self.imgs[k], self.loaded[k] = [], None
        if self.add:
            self._preselect(k)

    def _preselect(self, k):
        """Adding a game: start with your own image, else the first one found."""
        first = self.custom[k] or next((im for im in self.imgs[k] if im.get("safe", True)), None)
        if first:
            self.picks.set(k, first)
        else:
            self.picks.clear(k)

    def _set_kind(self):
        self.kind, self.page = self.kind_var.get(), 0
        r = self._selected()
        if r and self.loaded[self.kind] != r["id"]:
            self._load_images(self.kind, r["id"])
        else:
            self._image_status()
        self._render()

    def _load_images(self, k, gid):
        self.loaded[k] = gid
        self.status.configure(text=f"Loading {KINDS[k]['noun']}s…")

        def work():
            imgs = self.api.images(KINDS[k]["api"], gid)[:24]

            def get(im):
                try:
                    im["_file"] = str(images.fetch(im.get("thumb") or im["url"]))
                except Exception:
                    im["_file"] = None
            with ThreadPoolExecutor(6) as pool:         # VNDB's take a second each
                list(pool.map(get, imgs))
            return imgs

        def done(imgs):
            if self.loaded[k] != gid:       # another game was picked meanwhile
                return
            self.imgs[k] = imgs
            if self.add:
                self._preselect(k)
            if k == self.kind:
                self.page = 0
                self._render()
                self._image_status()
        self._bg(work, done)

    def _image_status(self):
        noun = KINDS[self.kind]["noun"]
        n = len(self.imgs[self.kind])
        if not self._selected():
            return
        if self.add:
            self.status.configure(text=f"{n} {noun}(s). Click one to choose it." if n
                                  else f"No {noun}s for this game — the other images will still be used.")
        else:
            self.status.configure(text=f"{n} {noun}(s). Click one to change the {noun}; click it again to undo." if n
                                  else f"No {noun}s for this game.")

    def pick_file(self):
        k, noun = self.kind, KINDS[self.kind]["noun"]
        p = filedialog.askopenfilename(parent=self, title=f"{noun.capitalize()} image for {self.game}",
                                       filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"),
                                                  ("All files", "*.*")])
        if not p:
            return
        try:
            if theme_art is not None:
                from PIL import Image
                with Image.open(p) as im:
                    im.verify()
            ident = images.import_image(p)
        except Exception as ex:
            self.status.configure(text=f"Can't use that image: {ex}")
            return
        self.custom[k] = {"url": ident, "_file": str(images.cache_path(ident))}
        self.picks.set(k, self.custom[k])
        self.page = 0
        self._render()
        self.status.configure(text=f"Your image is the {noun}. "
                                   + ("Anything you don't pick comes from the game chosen on the left, if any."
                                      if self.add else "Anything you don't pick stays as it is."))

    def _tiles(self):
        """The current image, your own, one picked under another search result, then this result's."""
        k = self.kind
        cur = self.picks.current.get(k)
        tiles = [{"url": cur, "_file": self.cur_files.get(k)}] if cur else []
        pick = self.picks.picked.get(k)
        if pick and any(im["url"] == pick["url"] for im in self.imgs[k]):
            pick = None         # it's in its own place below
        for im in (self.custom[k], pick, *self.imgs[k]):
            if im and im["url"] and all(im["url"] != t["url"] for t in tiles):
                tiles.append(im)
        return tiles

    def _turn(self, d):
        tiles = self._tiles()
        if tiles:
            self.page = max(0, min((len(tiles) - 1) // 8, self.page + d))
            self._render()

    def _render(self):
        c = self.canvas
        c.delete("all")
        self.thumbs = []
        spec = KINDS[self.kind]
        tw, th, cols = spec["w"], spec["h"], spec["cols"]
        for i, im in enumerate(self._tiles()[self.page * 8:self.page * 8 + 8]):
            x, y = 12 + (i % cols) * (tw + 12), 12 + (i // cols) * (th + 12)
            if theme_art is not None:
                tile = (theme_art.cover_tile(im.get("_file"), tw, th, self.game) if self.kind == "grid"
                        else logo_tile(im.get("_file"), tw, th) if self.kind == "logo"
                        else theme_art.banner_tile(im.get("_file"), tw, th))
                ph = ImageTk.PhotoImage(tile)
                self.thumbs.append(ph)
                c.create_image(x, y, image=ph, anchor="nw", tags=f"g{i}")
            if im["url"] == self.picks.current.get(self.kind):
                c.create_rectangle(x, y + th - 17, x + tw, y + th, fill="#000000", width=0, tags=f"g{i}")
                c.create_text(x + tw // 2, y + th - 8, text="Current", fill="#ffffff", font=UI, tags=f"g{i}")
            if im["url"] == self.picks.shown(self.kind):
                c.create_rectangle(x - 4, y - 4, x + tw + 3, y + th + 3, outline=T["mark"], width=3)
            c.tag_bind(f"g{i}", "<Button-1>", lambda e, im=im: self._choose(im))
        self._refresh()

    def _choose(self, im):
        if self.waiting:
            return
        if self.add:
            self.picks.set(self.kind, im)
        else:
            self.picks.toggle(self.kind, im, None if images.is_custom(im["url"]) else self._origin(im))
        self._render()

    def _origin(self, im):
        """The game an image is from: the selected one, unless it was picked under another one."""
        return self._match() if im in self.imgs[self.kind] else self.picks.origin.get(self.kind)

    # ------------------------------------------------------------- finish
    def _skip(self):
        self.result = {}
        self.destroy()

    def apply(self):
        if self.waiting:
            return
        if self.add:
            self._apply_add()
            return
        if not self.picks.picked and not self.info_from:
            return
        if self.app.busy:
            self.status.configure(text="Please wait for the current task to finish, then try again.")
            return
        self.waiting = True
        self._refresh()
        self.status.configure(text="Saving…")
        api, r = self.info_from or (None, None)
        known = self.infos.get(r["id"]) if r and api is self.info_api else None

        def done(info):
            if r and not info and not self.picks.picked:
                self.waiting = False
                self._refresh()
                self.status.configure(text=f"No name or description found for {r.get('name', 'this game')}.")
                return
            if self.app.busy:                   # something else started while the info was being fetched
                self.waiting = False
                self._refresh()
                self.status.configure(text="Please wait for the current task to finish, then try again.")
                return
            self.app.save_picks(self.game, self.picks, info)
            self.destroy()
        self._bg(lambda: known or (api.fetch(self.game, r["id"]) if r else None), done)

    def _apply_add(self):
        r = self._selected()
        chosen = self.picks.urls()
        custom = {k: v for k, v in chosen.items() if images.is_custom(v)}
        if not r and not custom:
            self._skip()
            return
        self.waiting = True
        self._refresh()
        self.status.configure(text="Getting banner and logo…" if r else "Saving…")

        def build():
            if not r:            # own images only, nothing to look up
                return custom, None
            art = self.api.art_for(r["id"], r.get("name", ""), chosen.get("grid"), chosen.get("hero"),
                                   chosen.get("tile"), chosen.get("logo"))
            info = self.infos.get(r["id"])
            if info is None and self.info_api:
                info = self.info_api.fetch(self.game, r["id"])
            return art, info

        def done(res):
            art, info = res
            name = self.offer_name if self.offer_name and self.use_official.get() else self.game
            self.result = {"name": name, "art": art, "info": info}
            self.destroy()
        self._bg(build, done)
