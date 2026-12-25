"""Cover-art sources the artwork dialog can search. To add one, give it a class with the same
search / images / art_for methods as sgdb.SGDB and register it in SOURCES."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..providers import igdb, sgdb


@dataclass(frozen=True)
class Source:
    name: str
    key_setting: str            # settings key holding this source's API key
    make: Callable[[str], object]
    prefix: str                 # of its keys in an art dict: "<prefix>_id" and "<prefix>_name" of the game
    error: type = Exception     # what its provider raises for problems worth logging (bad key, offline)

    def match(self, result: dict) -> dict:
        """The keys saying an art dict is matched to this search result."""
        return {f"{self.prefix}_id": result["id"], f"{self.prefix}_name": result.get("name", "")}


SOURCES: dict[str, Source] = {s.name: s for s in (
    Source("SteamGridDB", "sgdb_key", sgdb.SGDB, "sgdb", sgdb.SGDBError),
    Source("IGDB", "igdb_key", igdb.IGDB, "igdb", igdb.IGDBError),
)}
DEFAULT = "SteamGridDB"
