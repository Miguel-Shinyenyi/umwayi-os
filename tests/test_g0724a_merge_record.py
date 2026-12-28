"""G-0724a (e2e49): a merge is recorded at once, whoever made it, and main follows origin. Fakes only: no network, no helper.

1. After a panel merge a local main that lacks the merge commit is fast forwarded first, then the merge is recorded (E49-10).
2. A merge made outside the run is recorded within one pass (E49-08).
3. main_behind_origin: main is fast forwarded once, the repeated lines are said once (E49-04).
4. A held lock: one fixed line, no record, the retry at the next pass records.
"""
import dataclasses
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver
from tests import test_g0717x_merge_path as base
from umwayi import goalsync

SHA = "c" * 40


def taken(moved=False, current=False, line="main was not updated: a goal run is going.", busy=False):
    return goalsync.Taken(moved, line, current, busy)


class Record(unittest.TestCase):
    """The set up of the watcher tests of G-0717x (fake GitHub, fake clock, a planted vote), without their tests."""
    base_setUp, plant_vote, base_make = base.Watcher.setUp, base.Watcher.plant_vote, base.Watcher.make

    def make(self, merges=True):
        d = self.base_make(merges)
        d.stop_asked = lambda: False
        d.main_has = self.has
        return d

    def setUp(self):
        self.base_setUp()
        self.local = False  # does the local main hold the merge commit

    def has(self, sha):
        return self.local

    def take_ok(self, root):
        self.local = True
        return taken(True, line="main was fast-forwarded to origin/main.")

    def record_if_local(self, recorded):
        def record(root, g, t, sha, out):
            if not self.local:
                return False  # `goal merged` refuses a commit that is not on the local main
            recorded.append((g, t, sha))
            return True
        return record

    def test_the_record_after_a_panel_merge_fast_forwards_main_first(self):  # old code: no fast forward, the record failed
        d, recorded = self.make(), []
        done = d.record_merged(view=lambda r, n: SHA, record=self.record_if_local(recorded), only=7, take=self.take_ok)
        self.assertEqual((done, recorded), (1, [("G-0001", "T-01", SHA)]))
        self.assertIn("Loop: main was fast-forwarded to origin/main.", self.said)

    def test_the_release_after_a_panel_merge_records_and_frees_the_files(self):
        d, recorded, views = self.make(), [], [{("G-M0154", "T-01")}, set()]
        freed = d.release_after_merge(7, view=lambda r, n: SHA, record=self.record_if_local(recorded), take=self.take_ok,
                                      busy=lambda root, goal: [("f.py", g, t) for g, t in views.pop(0)])
        self.assertEqual((recorded, freed), ([("G-0001", "T-01", SHA)], [("G-M0154", "T-01")]))

    def test_an_outside_merge_is_recorded_within_one_pass(self):  # old code: no watch_merged, the record came at the next slice start
        d, recorded = self.make(), []
        self.assertEqual(d.watch_merged(view=lambda r, n: SHA, record=self.record_if_local(recorded), take=self.take_ok), 1)
        self.assertEqual(recorded, [("G-0001", "T-01", SHA)])
        self.assertIn("Loop: 1 merged pull request recorded in this pass, so the files are free.", self.said)

    def test_the_watch_asks_nothing_without_panel_merges_or_a_merge(self):
        d = self.make(merges=False)
        self.assertEqual(d.watch_merged(view=lambda r, n: SHA, record=lambda *a: True, take=self.take_ok), 0)
        d = self.make()
        self.assertEqual(d.watch_merged(view=lambda r, n: None, record=lambda *a: True, take=self.take_ok), 0)

    def test_a_held_lock_says_one_line_and_the_retry_records(self):
        d, recorded = self.make(), []
        busy = lambda root: taken(busy=True, line="main was not updated: a goal run is going.")  # noqa: E731
        for _ in range(3):
            self.assertEqual(d.watch_merged(view=lambda r, n: SHA, record=self.record_if_local(recorded), take=busy), 0)
        lines = [x for x in self.said if x.startswith("Loop: main could not be updated now")]
        self.assertEqual(lines, ["Loop: main could not be updated now (a goal run is going), so pull request #7 (goal G-0001 task T-01) is recorded as merged later. The next pass tries again."])
        self.assertEqual(recorded, [])
        self.assertEqual(d.watch_merged(view=lambda r, n: SHA, record=self.record_if_local(recorded), take=self.take_ok), 1)
        self.assertEqual(recorded, [("G-0001", "T-01", SHA)])

    def test_a_commit_already_on_main_asks_for_no_fast_forward(self):
        d, recorded = self.make(), []
        self.local = True
        d.record_merged(view=lambda r, n: SHA, record=self.record_if_local(recorded), only=7, take=lambda root: self.fail("fetched"))
        self.assertEqual(recorded, [("G-0001", "T-01", SHA)])

    def test_a_record_that_fails_is_said_once_in_a_slice(self):
        d = self.make()
        self.local = True
        for _ in range(3):
            d.record_merged(view=lambda r, n: SHA, record=lambda *a: False, only=7)
        self.assertEqual(len([x for x in self.said if "could not be recorded as merged" in x]), 1)


class Behind(Record):
    def test_main_behind_origin_fast_forwards_once_and_says_one_line(self):  # old code: eight lines, main moved at the slice start
        d, calls = self.make(), []
        def take(root):
            calls.append(root)
            return taken(busy=True)
        for _ in range(8):
            d.catch_up_main("the planning run waits for main", take=take)
        self.assertEqual(len(calls), 8)
        self.assertEqual(len([x for x in self.said if x.startswith("Loop: main could not be updated now")]), 1)
        self.said.clear()
        self.assertTrue(d.catch_up_main("x", take=self.take_ok))
        self.assertEqual(self.said, ["Loop: main was fast-forwarded to origin/main."])

    def test_the_repeats_of_the_plan_line_are_said_once(self):
        d = self.make()
        d.out = self.said.append
        line = "Loop: no plan was made. The planning run of goal G-M0177 did not start (main_behind_origin). Nothing was planned."
        proc = mock.Mock()
        proc.stdout = iter([line + "\n"] * 8)
        d._read(proc, [])
        self.assertTrue(d._behind_seen)
        self.assertEqual(len([x for x in self.said if "main_behind_origin" in x]), 1)


class GitMain(unittest.TestCase):
    """The real `main_has` on a real repo."""
    def test_main_has_reads_git(self):
        with tempfile.TemporaryDirectory() as t:
            run = lambda *a: subprocess.run(["git", "-C", t, "-c", "user.email=a@b", "-c", "user.name=a", *a], check=True, capture_output=True, text=True).stdout.strip()  # noqa: E731
            run("init", "-q", "-b", "main")
            run("commit", "-q", "--allow-empty", "-m", "one")
            first = run("rev-parse", "HEAD")
            d = driver.Driver.__new__(driver.Driver)
            d.root = Path(t)
            d.git = lambda root, *a: subprocess.run(["git", "-C", root, *a], capture_output=True, text=True)
            self.assertTrue(d.main_has(first))
            self.assertFalse(d.main_has("d" * 40))
        with tempfile.TemporaryDirectory() as t:
            d.root = Path(t)
            self.assertTrue(d.main_has(first))  # no repo: the record asks as before


if __name__ == "__main__":
    unittest.main()
