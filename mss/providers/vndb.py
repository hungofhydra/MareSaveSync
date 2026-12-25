"""VNDB (vndb.org), the visual novel database: find a visual novel, its covers and screenshots, and its description, original
title, developers and play length. No key is needed.

Its images are rated by its users. Sexually explicit and unrated ones are never given; ones that are suggestive or violent
can be picked by hand, but aren't chosen automatically. Spoilers are left out of descriptions and tags.
"""
from __future__ import annotations

import calendar
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from collections import deque

from . import UA

API = "https://api.vndb.org/kana"
PAGE = "https://vndb.org/{}"
IMAGE = "url,thumbnail,dims,sexual,violence,votecount"
FIELDS = ("title,alttitle,aliases,titles{title,latin},released,platforms,length,length_minutes,description,developers{name},"
          f"image{{{IMAGE}}},screenshots{{{IMAGE}}},tags{{name,rating,spoiler,category}}")
RELEASE_FIELDS = f"patch,official,vns{{id,rtype}},extlinks{{name,id}},images{{{IMAGE},type,vn}}"
SAFE, EXPLICIT = 0.4, 1.3           # an image's average rating, from 0 (safe) over 1 (suggestive, violent) to 2
LENGTHS = {1: "under 2 hours", 2: "2–10 hours", 3: "10–30 hours", 4: "30–50 hours", 5: "over 50 hours"}
PLATFORMS = {"win": "Windows", "lin": "Linux", "mac": "macOS", "ios": "iOS", "and": "Android", "web": "Web", "dos": "DOS",
             "ps1": "PlayStation", "ps2": "PlayStation 2", "ps3": "PlayStation 3", "ps4": "PlayStation 4",
             "ps5": "PlayStation 5", "psp": "PSP", "psv": "PS Vita", "swi": "Switch", "sw2": "Switch 2", "nds": "Nintendo DS",
             "n3d": "Nintendo 3DS", "wii": "Wii", "wiu": "Wii U", "gba": "Game Boy Advance", "gbc": "Game Boy Color",
             "sfc": "Super Famicom", "nes": "Famicom", "drc": "Dreamcast", "sat": "Saturn", "xb1": "Xbox", "xb3": "Xbox 360",
             "xbo": "Xbox One", "xxs": "Xbox Series X/S", "p98": "PC-98", "p88": "PC-88", "dvd": "DVD player"}

LIMIT, WINDOW = 180, 300            # VNDB allows 200 requests in 5 minutes
KEEP = 600                          # seconds an answer is used again (artwork and info ask for the same)
_lock = threading.Lock()
_sent: deque = deque()              # when the last requests were made
_answers: dict[str, tuple] = {}     # request -> (when, answer)


class VNDBError(Exception):
    pass


def plain(text: str) -> str:
    """A description without VNDB's markup, its spoilers and the line saying where it's from."""
    text = re.sub(r"\[spoiler\].*?(\[/spoiler\]|$)", "", text or "", flags=re.I | re.S)
    text = re.sub(r"\[/?(b|i|u|s|quote|raw|code|url)(=[^\]]*)?\]", "", text, flags=re.I)
    text = re.sub(r"\n\s*[\[(]\s*(from|edited from|translated from|based on|source|taken from|adapted from)\b[^\n]*[\])]\s*$", "",
                  text, flags=re.I)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def simple(title: str) -> str:
    """A title for comparing: only its letters and digits ("Steins;Gate" and "STEINS GATE" are the same)."""
    return "".join(c for c in unicodedata.normalize("NFKC", title or "").casefold() if c.isalnum())


def when(released: str | None) -> tuple[int, str]:
    """(timestamp, text to show) of a release date, which can be only a year or a month, or "TBA"."""
    parts = (released or "").split("-")
    if not parts[0].isdigit():
        return 0, released if released and released != "unknown" else ""
    y, m, d = (*(int(p) for p in parts), 1, 1)[:3]
    return calendar.timegm((y, m, d, 0, 0, 0)), "" if len(parts) == 3 else \
        str(y) if len(parts) == 1 else f"{calendar.month_abbr[m]} {y}"


def play_length(vn: dict) -> str:
    """How long it takes: the average of the players' times, else VNDB's rough length."""
    m = vn.get("length_minutes")
    if m:
        return f"about {round(m / 60)} hours" if m >= 90 else f"about {m} minutes"
    return LENGTHS.get(vn.get("length"), "")


def _rating(im: dict) -> float:
    return max(im.get("sexual") or 0, im.get("violence") or 0)


def _is_safe(im: dict) -> bool:
    return _rating(im) <= SAFE


def _shown(images: list) -> list[dict]:
    """The images that may be shown, the safe ones first: [{"url", "thumb", "safe"}]."""
    out, seen = [], set()
    for im in sorted((i for i in images if i and i.get("url") and i.get("votecount")), key=lambda i: not _is_safe(i)):
        if im["url"] not in seen and (im.get("sexual") or 0) < EXPLICIT:
            seen.add(im["url"])
            out.append({"url": im["url"], "thumb": im.get("thumbnail") or im["url"], "safe": _is_safe(im)})
    return out


class VNDB:
    def __init__(self, key: str = ""):
        pass                            # every source is made with its key; this one has none

    # ------------------------------------------------------------ http
    def _post(self, endpoint: str, query: dict) -> list:
        body = json.dumps(query, sort_keys=True)
        ask = endpoint + body
        with _lock:                     # one at a time, and never more than VNDB allows
            now = time.time()
            at, answer = _answers.get(ask, (0, None))
            if now - at < KEEP:
                return answer
            while _sent and now - _sent[0] > WINDOW:
                _sent.popleft()
            if len(_sent) >= LIMIT:
                raise VNDBError("VNDB: too many requests, try again in a few minutes.")
            _sent.append(time.time())
            answer = self._send(endpoint, body)
            for old in [k for k, (t, _a) in _answers.items() if now - t > KEEP]:
                del _answers[old]
            _answers[ask] = time.time(), answer
            return answer

    @staticmethod
    def _send(endpoint, body) -> list:
        req = urllib.request.Request(f"{API}/{endpoint}", data=body.encode("utf-8"),
                                     headers={"User-Agent": UA, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8")).get("results") or []
        except urllib.error.HTTPError as ex:
            if ex.code == 429:
                raise VNDBError("VNDB: too many requests, try again in a few minutes.") from None
            raise VNDBError(f"VNDB error {ex.code}") from None
        except (urllib.error.URLError, TimeoutError) as ex:
            raise VNDBError(f"Can't reach VNDB: {getattr(ex, 'reason', ex)}") from None

    # ------------------------------------------------------------ visual novels
    def _search(self, term: str) -> list[dict]:
        term = term.strip()
        return self._post("vn", {"filters": ["search", "=", term], "sort": "searchrank", "results": 20,
                                 "fields": "title,alttitle,aliases,titles{title,latin},released"}) if term else []

    def search(self, term: str) -> list[dict]:
        """[{id, name, release_date}] best matches first."""
        return [{"id": r["id"], "name": r.get("title") or "?", "release_date": when(r.get("released"))[0]}
                for r in self._search(term)]

    def find(self, name: str) -> dict | None:
        """The visual novel with this name, or None. Only one whose title (in any language) is that, or starts with it:
        the best match for a game that isn't a visual novel would be something else."""
        want = simple(name)
        if not want:
            return None
        near = None
        for r in self._search(name):
            titles = [r.get("title"), r.get("alttitle"), *(r.get("aliases") or [])]
            titles += [x for t in r.get("titles") or [] for x in (t.get("title"), t.get("latin"))]
            for t in filter(None, map(simple, titles)):
                if t == want:
                    return {"id": r["id"], "name": r.get("title") or name}
                short, long = sorted((t, want), key=len)
                if near is None and long.startswith(short) and len(short) >= max(5, len(long) * 0.6):
                    near = {"id": r["id"], "name": r.get("title") or name}
        return near

    def game(self, vn_id: str) -> dict:
        """Everything the info source needs, as VNDB gives it (see FIELDS)."""
        rows = self._post("vn", {"filters": ["id", "=", str(vn_id)], "fields": FIELDS})
        return rows[0] if rows else {}

    def releases(self, vn_id: str) -> list[dict]:
        """Its releases, the oldest first (see RELEASE_FIELDS)."""
        return self._post("release", {"filters": ["vn", "=", ["id", "=", str(vn_id)]], "results": 100, "sort": "released",
                                      "fields": RELEASE_FIELDS})

    def steam_appid(self, vn_id: str) -> int:
        """Its game on Steam: of its first complete, official release there that isn't a bundle. 0: none."""
        for r in self.releases(vn_id):
            vns = r.get("vns") or []
            if r.get("patch") or not r.get("official") or len(vns) != 1 or vns[0].get("rtype") != "complete":
                continue
            for link in r.get("extlinks") or []:
                if link.get("name") == "steam" and str(link.get("id", "")).isdigit():
                    return int(link["id"])
        return 0

    # ------------------------------------------------------------ images (same shape as sgdb.SGDB.images)
    def images(self, kind: str, vn_id: str) -> list[dict]:
        """kind: "grids" (its cover, then those of its releases) or "heroes" (screenshots). "logos" and "tiles": VNDB has
        none."""
        if kind in ("logos", "tiles"):
            return []
        vn = self.game(vn_id)
        if kind == "heroes":
            return _shown(vn.get("screenshots") or [])
        fronts = [im for r in self.releases(vn_id) for im in r.get("images") or []
                  if im.get("type") in ("pkgfront", "dig") and im.get("vn") in (None, str(vn_id))
                  and (im.get("dims") or [0, 1])[0] < (im.get("dims") or [0, 1])[1]]          # upright, like a cover
        return _shown([vn.get("image"), *fronts])

    def art_for(self, vn_id: str, name: str = "", grid_url: str | None = None, hero_url: str | None = None,
                tile_url: str | None = None, logo_url: str | None = None) -> dict:
        art = {"vndb_id": vn_id, "vndb_name": name}
        picked = {"grid": grid_url, "hero": hero_url, "tile": tile_url, "logo": logo_url}
        for kind, key in (("grids", "grid"), ("heroes", "hero"), ("logos", "logo"), ("tiles", "tile")):
            art[key] = picked.get(key) or next((im["url"] for im in self.images(kind, vn_id) if im["safe"]), "")
        return art

    def auto_art(self, name: str) -> dict | None:
        r = self.find(name)
        return self.art_for(r["id"], r["name"]) if r else None
