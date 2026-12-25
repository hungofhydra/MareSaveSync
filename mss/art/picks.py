"""What's being changed about a game's artwork. Only what was picked changes: the rest of the art stays as it is.

An art dict has an image (URL or "custom:" id, "" = looked for and there's none) per kind, and says which game of
which source it was matched to ("sgdb_id"/"sgdb_name" or "igdb_id"/"igdb_name", …). {"none": True}: nothing was found.
"""
from __future__ import annotations

MATCH_KEYS = ("sgdb_id", "sgdb_name", "igdb_id", "igdb_name", "vndb_id", "vndb_name")


def merge(art: dict | None, picks: dict[str, str], match: dict | None = None, cover_from: dict | None = None) -> dict:
    """art with the picked images ({kind: url}, "" = no image) put in.

    match: the source's game that all of this is from; it replaces the one art was matched to.
    cover_from: the game the picked cover is from. It only counts if art wasn't matched to a game before."""
    out = {k: v for k, v in (art or {}).items() if k != "none"}
    if not match and cover_from and picks.get("grid") and not any(out.get(k) for k in MATCH_KEYS):
        match = cover_from
        out.setdefault("tile", "")      # or a wide cover nobody asked for is added later (_add_wide_cover)
    if match:
        out = {k: v for k, v in out.items() if k not in MATCH_KEYS}
        out.update(match)
    out.update(picks)
    return out


class Picks:
    """The images picked so far, on top of the current ones. An image is {"url": …, "_file": local thumbnail}."""

    def __init__(self, current: dict | None = None):
        self.current = {k: v for k, v in (current or {}).items() if k != "none"}
        self.picked: dict[str, dict] = {}
        self.origin: dict[str, dict | None] = {}    # kind -> match keys of the game the image is from
        self.auto: set[str] = set()                 # kinds filled in by take_all, not clicked
        self.match: dict | None = None              # set by take_all

    def shown(self, kind: str) -> str:
        """The image this kind will have."""
        return self.picked[kind]["url"] if kind in self.picked else self.current.get(kind) or ""

    def set(self, kind: str, image: dict, origin: dict | None = None):
        self.clear(kind)
        if image["url"] != (self.current.get(kind) or ""):
            self.picked[kind], self.origin[kind] = image, origin

    def toggle(self, kind: str, image: dict, origin: dict | None = None):
        """Pick the image; picking it again, or the current one, goes back to the current one."""
        if image["url"] == self.shown(kind):
            self.clear(kind)
        else:
            self.set(kind, image, origin)

    def clear(self, kind: str):
        self.picked.pop(kind, None)
        self.origin.pop(kind, None)
        self.auto.discard(kind)

    def clicked(self, kind: str) -> bool:
        return kind in self.picked and kind not in self.auto

    def take_all(self, images: dict[str, dict], match: dict):
        """Everything from one game: images has its image per kind ({"url": ""} = it has none, so the current one
        goes too). Images that were clicked stay picked."""
        self.match = match
        for kind, image in images.items():
            if not self.clicked(kind):
                self.set(kind, image, match)
                if kind in self.picked:
                    self.auto.add(kind)

    def urls(self) -> dict[str, str]:
        return {k: im["url"] for k, im in self.picked.items()}

    def apply_to(self, art: dict | None) -> dict:
        return merge(art, self.urls(), self.match, self.origin.get("grid"))
