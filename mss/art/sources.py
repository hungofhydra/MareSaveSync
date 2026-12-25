"""Cover-art sources the artwork dialog can search. To add one, give it a class with the same
search / images / art_for methods as sgdb.SGDB and register it in SOURCES."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..providers import igdb, sgdb, vndb


@dataclass(frozen=True)
class Source:
    name: str
    key_setting: str            # settings key holding this source's API key ("": it needs none)
    make: Callable[[str], object]
    prefix: str                 # of its keys in an art dict: "<prefix>_id" and "<prefix>_name" of the game
    error: type = Exception     # what its provider raises for problems worth logging (bad key, offline)

    def key(self, settings: dict) -> str:
        """Its API key, "" if it's missing. A source that needs none always has one."""
        return settings.get(self.key_setting) or "" if self.key_setting else "none needed"

    def match(self, result: dict) -> dict:
        """The keys saying an art dict is matched to this search result."""
        return {f"{self.prefix}_id": result["id"], f"{self.prefix}_name": result.get("name", "")}


SOURCES: dict[str, Source] = {s.name: s for s in (
    Source("SteamGridDB", "sgdb_key", sgdb.SGDB, "sgdb", sgdb.SGDBError),
    Source("IGDB", "igdb_key", igdb.IGDB, "igdb", igdb.IGDBError),
    Source("VNDB", "", vndb.VNDB, "vndb", vndb.VNDBError),
)}
DEFAULT = "SteamGridDB"


def chain(settings: dict, chosen: str | None) -> list:
    """The sources for an automatic look-up, those with a key: the chosen one, then what its games that it doesn't know are
    looked up on."""
    first = SOURCES.get(chosen) or SOURCES[DEFAULT]
    both = [first] + ([SOURCES[DEFAULT]] if first.name == "VNDB" else [])
    return [s for s in both if s.key(settings)]
