"""VNDB, the visual novel source, on made-up answers.

Run with: python -m unittest discover tests
"""
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.art import sources as art_sources                      # noqa: E402
from mss.art.picks import merge                                  # noqa: E402
from mss.info import sources as info_sources                     # noqa: E402
from mss.info.format import summary                              # noqa: E402
from mss.providers import vndb                                   # noqa: E402


def im(url, sexual=0, violence=0, votes=5, **more):
    return dict(url=url, thumbnail="t-" + url, sexual=sexual, violence=violence, votecount=votes, dims=[500, 700], **more)


def release(appid=None, images=(), **more):
    return dict({"patch": False, "official": True, "vns": [{"id": "v1", "rtype": "complete"}], "images": list(images),
                 "extlinks": [{"name": "steam", "id": appid}] if appid else []}, **more)


VN = {"id": "v1", "title": "Haru no Uta", "alttitle": "春の詩", "aliases": ["HnU"], "released": "2009-10",
      "titles": [{"title": "Song of Spring", "latin": None}, {"title": "春の詩", "latin": "Haru no Uta"}],
      "platforms": ["win", "zzz"], "length": 3, "length_minutes": 1500, "developers": [{"name": "Dev"}],
      "description": "[b]Hi[/b] [url=http://x]there[/url]. [spoiler]She did it.[/spoiler]\n\n[From [url=http://y]Steam[/url]]",
      "image": im("cover", sexual=0.9), "screenshots": [im("bad", sexual=2), im("gore", violence=1.5), im("ok"),
                                                        im("unrated", votes=0)],
      "tags": [{"name": "Romance", "rating": 2.5, "spoiler": 0, "category": "cont"},
               {"name": "Twist", "rating": 3, "spoiler": 2, "category": "cont"},
               {"name": "Adult", "rating": 3, "spoiler": 0, "category": "ero"}]}
RELEASES = [release("11", patch=True), release("12", vns=[{"id": "v1", "rtype": "complete"}, {"id": "v2", "rtype": "complete"}]),
            release("13", [im("front", type="pkgfront", vn=None), im("back", type="pkgback", vn=None),
                           im("other", type="pkgfront", vn="v2")]), release("14")]


class VNDBTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        self.rows = [VN]
        vndb._answers.clear()
        vndb._sent.clear()

        def send(endpoint, body):
            self.sent.append((endpoint, json.loads(body)))
            return RELEASES if endpoint == "release" else self.rows
        p = mock.patch.object(vndb.VNDB, "_send", staticmethod(send))
        p.start()
        self.addCleanup(p.stop)
        self.api = vndb.VNDB()

    def test_find_needs_the_title(self):
        for name in ("haru no uta", "Song of Spring!", "春の詩", "HnU", "Haru no Uta HD"):
            self.assertEqual((self.api.find(name) or {}).get("id"), "v1", name)
        for name in ("Hades", "Haru", "!!", ""):
            self.assertIsNone(self.api.find(name), name)
        self.assertIsNone(self.api.auto_art("Hades"))

    def test_images(self):
        self.assertEqual([i["url"] for i in self.api.images("heroes", "v1")], ["ok", "gore"])
        self.assertEqual([i["url"] for i in self.api.images("grids", "v1")], ["front", "cover"])
        self.assertEqual(self.api.images("logos", "v1"), [])

    def test_art_for_takes_only_safe_images(self):
        self.assertEqual(self.api.art_for("v1", "N"), {"vndb_id": "v1", "vndb_name": "N", "grid": "front", "hero": "ok",
                                                        "logo": "", "tile": ""})
        self.assertEqual(self.api.art_for("v1", "N", grid_url="cover", logo_url="mine")["grid"], "cover")
        self.rows = [dict(VN, screenshots=[im("gore", violence=1.5)])]
        vndb._answers.clear()
        self.assertEqual(self.api.art_for("v1")["hero"], "")

    def test_info(self):
        info = info_sources.SOURCES["VNDB"].make("").fetch("Song of Spring")
        self.assertEqual((info["description"], info["genres"], info["platforms"], info["steam_appid"], info["vndb_id"]),
                         ("Hi there.", ["Romance"], ["Windows", "zzz"], 13, "v1"))
        self.assertEqual(summary(info), ("春の詩   ·   Released Oct 2009   ·   Developer: Dev",
                                         "Length: about 25 hours   ·   Genres: Romance   ·   On: Windows, zzz"))
        self.assertIsNone(info_sources.SOURCES["VNDB"].make("").fetch("Hades"))

    def test_dates_and_length(self):
        self.assertEqual([vndb.when(x) for x in (None, "TBA", "1970", "1970-01-02")],
                         [(0, ""), (0, "TBA"), (0, "1970"), (86400, "")])
        self.assertEqual([vndb.play_length(x) for x in ({}, {"length": 1}, {"length_minutes": 45})],
                         ["", "under 2 hours", "about 45 minutes"])

    def test_asks_once_and_stops_at_the_limit(self):
        self.api.game("v1")
        self.api.game("v1")
        self.assertEqual(len(self.sent), 1)
        with mock.patch.object(vndb, "LIMIT", 1), self.assertRaises(vndb.VNDBError):
            self.api.game("v2")
        self.assertEqual(len(self.sent), 1)


class Http(unittest.TestCase):
    def test_errors(self):
        for ex, text in ((urllib.error.HTTPError("u", 429, "", {}, io.BytesIO()), "too many"),
                         (urllib.error.HTTPError("u", 500, "", {}, io.BytesIO()), "500"),
                         (urllib.error.URLError("offline"), "offline"), (TimeoutError("slow"), "slow")):
            with mock.patch("urllib.request.urlopen", side_effect=ex), self.assertRaisesRegex(vndb.VNDBError, text):
                vndb.VNDB._send("vn", "{}")


class Sources(unittest.TestCase):
    def test_keys_and_fallback(self):
        for m in (art_sources, info_sources):
            names = lambda *a: [s.name for s in m.chain(*a)]            # noqa: E731,B023
            self.assertEqual(names({}, "VNDB"), ["VNDB"])
            self.assertEqual(names({"sgdb_key": "k"}, "VNDB"), ["VNDB", "SteamGridDB"])
            self.assertEqual(names({"sgdb_key": "k"}, "IGDB"), [])
            self.assertEqual(names({"sgdb_key": "k"}, None), ["SteamGridDB"])

    def test_match_replaces_another_source(self):
        new = merge({"sgdb_id": 1, "sgdb_name": "x", "grid": "g"}, {}, art_sources.SOURCES["VNDB"].match({"id": "v1", "name": "N"}))
        self.assertEqual(new, {"vndb_id": "v1", "vndb_name": "N", "grid": "g"})
        self.assertEqual(merge(new, {}, {"igdb_id": 2}), {"igdb_id": 2, "grid": "g"})


if __name__ == "__main__":
    unittest.main()
