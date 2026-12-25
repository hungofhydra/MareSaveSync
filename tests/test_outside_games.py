"""Games started outside the app: what's said when they start, and which saves are uploaded without asking.

Run with: python -m unittest discover tests
"""
import queue
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss import launcher                                                # noqa: E402
from mss.core.diff import compute_diff                                  # noqa: E402
from mss.core.scan import FileInfo                                      # noqa: E402
from mss.ui.history import HistoryMixin                                 # noqa: E402
from mss.ui.play import PlayMixin                                       # noqa: E402

G = "Game"


def files(**md5s):
    return {f"{name}.sav": FileInfo(f"{name}.sav", 1, md5, 0) for name, md5 in md5s.items()}


class App(HistoryMixin, PlayMixin):
    game = None
    all_games = [G]
    mirror_var = SimpleNamespace(get=lambda: True)

    def __init__(self, exe, base, local, cloud, **gs):
        self.gs = {"exe": exe, "local_path": "x", "base": {f"{k}.sav": v for k, v in base.items()}, **gs}
        self.settings = SimpleNamespace(data={"games": {G: self.gs}, "snapshots": False}, game=lambda g: self.gs, save=lambda: None)
        self.local, self.cloud = files(**local), files(**cloud)
        self.backend, self.sessions, self.q = object(), {}, queue.Queue()
        self.told, self.states, self.synced = [], [], []

    def _start_session(self, g, attach_started=None):
        self.sessions[g] = SimpleNamespace(attach_started=attach_started)

    def _scan(self, g):
        return {}, self.local, self.cloud

    def _diff(self, g, cfg, local, cloud):
        return compute_diff(local, cloud, [], self.gs["base"])

    def _state_from(self, diff):
        return "state"

    def _roots(self, g, cfg):
        return {}

    def _do_sync(self, g, roots, plan):
        self.synced.append(plan.direction)

    def _local_path(self, g):
        return self.gs["local_path"]

    def run_bg(self, label, fn, done=None, failed=None):
        try:
            res = fn()
        except Exception as ex:
            return failed(ex)
        done(res)

    def when_idle(self, fn):
        fn()

    def _set_state(self, g, state, since=None):
        self.states.append(state)

    def notify(self, text):
        self.told.append(text)

    log = log_ts = note = _after_sync = lambda self, *a, **k: None

    def ask_conflict(self, *a):
        raise AssertionError("asked")

    tell = confirm = show_window = ask_conflict

    def started_outside(self):
        """Start the game, and return the notification once the cloud has been looked at."""
        self._on_game_detected(G, time.time())
        while not self.told:
            item = self.q.get(timeout=5)
            if item[0] == "outside_checked":
                self._on_outside_checked(*item[1:])
        return self.told[-1]


class OutsideGames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.exe = str(Path(tmp.name) / "game.exe")
        Path(self.exe).touch()

    def app(self, base, local, cloud, **gs):
        return App(self.exe, base, local, cloud, **gs)

    def can_catch_up(self, app, running=False):
        with mock.patch.object(launcher, "running_under", lambda folder: running), \
                mock.patch.object(launcher, "psutil", object()):
            return app.can_catch_up(G, app._diff(G, *app._scan(G)))

    def test_newer_cloud_saves_are_told_at_the_start(self):
        app = self.app(dict(a="1"), dict(a="1"), dict(a="2"))
        self.assertIn("newer saves", app.started_outside())
        self.assertEqual(app.synced, [])                    # the game is using its saves
        self.assertIn("different saves", self.app(dict(a="1"), dict(a="3"), dict(a="2")).started_outside())

    def test_says_synced_only_when_they_will_be(self):
        same = dict(a="1")
        self.assertIn("will be synced when it closes", self.app(same, same, same).started_outside())
        for gs in ({"auto_sync": False}, {"local_path": ""}):
            self.assertNotIn("sync", self.app(same, same, same, **gs).started_outside())
        app = self.app(same, same, same)
        app.backend = None
        self.assertIn("no connection", app.started_outside())

    def test_nothing_is_said_when_it_closed_before_the_check_ended(self):
        app = self.app(dict(a="1"), dict(a="1"), dict(a="2"))
        app._start_session(G, 1)
        old = app.sessions.pop(G)
        app._on_outside_checked(G, old, "down")
        self.assertEqual(app.told, [])

    def test_catching_up_only_when_its_safe(self):
        one, two = dict(a="1"), dict(a="2")
        self.assertTrue(self.can_catch_up(self.app(one, two, one)))
        self.assertFalse(self.can_catch_up(self.app(one, two, one), running=True))
        self.assertFalse(self.can_catch_up(self.app(one, one, one)))            # nothing to upload
        self.assertFalse(self.can_catch_up(self.app(one, one, two)))            # the cloud is newer
        self.assertFalse(self.can_catch_up(self.app(one, two, dict(a="3"))))    # both changed
        self.assertFalse(self.can_catch_up(self.app(one, {}, one)))             # the save folder is empty
        self.assertFalse(self.can_catch_up(self.app({}, two, {})))              # never synced here
        self.assertFalse(self.can_catch_up(self.app(one, two, one, auto_sync=False)))
        self.assertFalse(self.can_catch_up(App("", one, two, one)))    # can't tell if it's running

    def test_catching_up_uploads_and_never_asks(self):
        one, two = dict(a="1"), dict(a="2")
        app = self.app(one, two, one)
        app._catch_up(G)
        self.assertEqual(app.synced, ["up"])
        for local, cloud in ((two, dict(a="3")), (one, two), ({}, one)):        # changed since it was checked
            app = self.app(one, local, cloud)
            app._catch_up(G)
            self.assertEqual((app.synced, app.states), ([], ["state"]))
        app = self.app(one, two, one)
        app._scan = mock.Mock(side_effect=OSError("offline"))
        app._catch_up(G)                                                        # no message either
        self.assertEqual(app.synced, [])

    def test_snapshot_first_and_a_failed_one_doesnt_stop_the_sync(self):
        app = self.app(dict(a="1"), dict(a="2"), dict(a="1"))
        app.settings.data["snapshots"] = True
        app._known_cfg = lambda g: {}
        order = []
        app._do_sync = lambda *a: order.append("sync")
        with mock.patch("mss.core.history.snapshot", side_effect=lambda *a, **k: order.append("snapshot")):
            app._catch_up(G)
        with mock.patch("mss.core.history.snapshot", side_effect=OSError("disk full")):
            app._catch_up(G)
        self.assertEqual(order, ["snapshot", "sync", "sync"])


if __name__ == "__main__":
    unittest.main()
