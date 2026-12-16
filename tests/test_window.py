"""Another game can be selected while one is being compared: a sync must only ever use its own game's files.

Run with: python -m unittest discover tests
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mss.core.diff import compute_diff                                  # noqa: E402
from mss.core.scan import FileInfo                                      # noqa: E402
from mss.ui.details import DetailsMixin                                 # noqa: E402
from mss.ui.sync import SyncMixin                                       # noqa: E402


def files(**md5s):
    return {f"{n}.sav": FileInfo(f"{n}.sav", 1, md5, 0) for n, md5 in md5s.items()}


class Sync(SyncMixin):
    mirror_var = SimpleNamespace(get=lambda: True)
    backend = SimpleNamespace(kind="folder")
    game = "A"
    diff = []

    def __init__(self):
        self.asked, self.synced, self.jobs = [], [], []

    def _scan(self, g):
        return {}, files(a="new", extra="1"), files(a="old")

    def _diff(self, g, cfg, local, cloud):
        return compute_diff(local, cloud, [], {"a.sav": "old"})

    def _apply_scan(self, g, res):
        assert g != self.game               # what the real one does nothing for

    def _local_path(self):
        return "x"

    def _roots(self, g, cfg):
        return {}

    def run_bg(self, label, fn, done=None, failed=None):
        self.jobs.append((fn, done))

    def confirm(self, title, text, warn=False):
        self.asked.append(text)
        return True

    def tell(self, *a):
        raise AssertionError(a)

    def _do_sync(self, g, roots, plan):
        self.synced.append((g, plan.direction, sorted(e.path for e in plan.transfer)))

    def _after_sync(self, *a, **k):
        pass

    def finish(self):
        fn, done = self.jobs.pop(0)
        done(fn())


class Window(unittest.TestCase):
    def test_selecting_another_game_while_comparing(self):
        app = Sync()
        app.sync("up")
        app.game = "B"
        app.diff = compute_diff(files(b="1"), {}, [], {})           # B's files
        app.finish()
        app.finish()
        self.assertEqual(app.synced, [("A", "up", ["a.sav", "extra.sav"])])
        self.assertTrue(app.asked[0].startswith("A:"))

    def test_a_game_not_compared_yet_keeps_its_state(self):
        # nothing scanned looks the same as no files on either side, which would count as in sync
        app = SimpleNamespace(game="A", _scanned=False)
        DetailsMixin.render_diff(app)                               # touches nothing else of the app


if __name__ == "__main__":
    unittest.main()
