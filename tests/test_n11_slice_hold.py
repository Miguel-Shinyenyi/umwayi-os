"""N-11 (guide review G-0419 note 1, Q-1898; e2e52: the checks of PR 601 ended 616 s after they began, the cap was 600 s, the panel said merge at
18:12:59Z, the 3 minute veto window began 18:13:38Z and the slice ended 18:15:00Z, so no run pull request merged for the third run in a row).
Fakes only: a fake clock, no real sleep, no network, no helper.

1. The check wait cap follows the history of CI times (p90 of the last 10, floor 600 s). CI ending at 616 s is waited for.
2. The slice end is held while a pull request is inside its veto window: exactly one merge. The hold has a cap of 15 minutes, and the STOP flag, the
   kill switch and the owner's veto file release it at once. One line says the end is held, one says why it was released.
"""
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, projects as pj, slicehold
from umwayi import goalfix, goalloop

PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
HISTORY = ".umwayi/ci-history.jsonl"  # the file named as a constant here, so the old code (which has no `slicehold`) fails on behaviour


class Case(unittest.TestCase):
    def make(self, deadline=3000.0):
        self.clock = [0.0]
        self.said = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = driver.Driver(PROJECT, Path(tmp.name), 3000, out=self.said.append, mono=lambda: self.clock[0],
                          sleep=lambda s: self.clock.__setitem__(0, self.clock[0] + s))
        d.now = lambda: 1000.0 + self.clock[0]  # the wall clock of the veto window moves with the fake clock
        d._slice_deadline = deadline
        d.root.mkdir(parents=True, exist_ok=True)
        self.merges = []
        self.states = {}  # N-17: pull request number -> OPEN, CLOSED or MERGED, as the GitHub list says (no real gh call)
        d.__dict__["_pr_batch"] = types.SimpleNamespace(state=lambda root, n: self.states.get(n, "OPEN"))
        return d

    def history(self, d, *secs):
        path = d.root / HISTORY
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps({"pr": 500 + i, "s": s}) + "\n" for i, s in enumerate(secs)), encoding="utf-8")

    def open_window(self, d, number=601, seconds=180):
        d._write_json(driver.MERGE_WAITS, {str(number): {"head": "abc123", "at": d.now() + seconds}})

    def merge_step(self, d):
        """The merge step of a fake: finishes every window that ended (as `panelstep.finish`) and forgets it."""
        def merge_judged(*a, **k):
            waits = d._merge_waits()
            for number, w in list(waits.items()):
                if d.now() >= w["at"]:
                    self.merges.append((number, int(self.clock[0])))
                    waits.pop(number)
            d._write_json(driver.MERGE_WAITS, waits)
            return 1
        d.merge_judged = merge_judged


class CiCapTests(Case):
    def test_ci_ending_at_616_s_is_waited_for_when_the_history_says_so_and_one_merge_follows(self):
        d = self.make()
        self.history(d, 590, 604, 620)  # the p90 of the last pull requests: 620 s, above the flat 600
        self.assertEqual(d.ci_wait_cap(), 620)  # old code: no such method
        self.merge_step(d)
        self.assertFalse(d.wait_for_checks(601, lambda root, n: self.clock[0] < 616))  # old code: still True at 600 s, the pull request was passed over
        self.assertTrue(any("ended after" in l for l in self.said), self.said)
        ended = self.clock[0]
        self.assertGreaterEqual(ended, 616)
        d._slice_deadline = ended + 20  # the slice ends 20 s after the checks: the window of 180 s is still open
        self.open_window(d)
        got = d.veto_hold()
        self.assertEqual(len(self.merges), 1, self.merges)  # exactly one merge, at the end of the window
        self.assertEqual(self.merges[0][0], "601")
        self.assertGreaterEqual(self.merges[0][1], ended + 180)
        self.assertEqual(got, 1)
        held = [l for l in self.said if l.startswith("Slice end held")]
        self.assertEqual(len(held), 1, self.said)
        self.assertIn("pull request #601", held[0])
        self.assertTrue(any("no pull request is inside its veto window" in l for l in self.said), self.said)

    def test_with_no_history_the_cap_is_the_flat_600_and_616_s_is_passed_over(self):
        d = self.make()
        self.assertEqual(d.ci_wait_cap(), 600)
        patch = mock.patch.object(driver.Driver, "_ci_other_work_can_start", lambda self, number: True)
        patch.start()
        self.addCleanup(patch.stop)  # N-07: the cap ends the wait only while other work can start
        self.assertTrue(d.wait_for_checks(601, lambda root, n: self.clock[0] < 616))
        self.assertTrue(any("the cap of 600 s" in l for l in self.said), self.said)

    def test_the_cap_is_the_p90_of_the_last_ten_held_between_600_and_1800(self):
        d = self.make()
        self.history(d, 100, 200, 300)
        self.assertEqual(d.ci_wait_cap(), 600)  # below the floor
        self.history(d, *([100] * 5), *range(500, 1000, 100))  # 10 runs: p90 is the 9th, 800
        self.assertEqual(d.ci_wait_cap(), 800)
        self.history(d, 5000, 5000, 5000)
        self.assertEqual(d.ci_wait_cap(), 1800)  # the ceiling
        self.history(d, 700, 700)
        self.assertEqual(d.ci_wait_cap(), 600)  # fewer than 3: the flat floor

    def test_only_the_last_ten_count(self):
        d = self.make()
        self.history(d, *([3000] * 5), *([650] * 10))
        self.assertEqual(d.ci_wait_cap(), 650)

    def test_the_dates_of_the_checks_give_the_seconds(self):
        view = {"statusCheckRollup": [
            {"startedAt": "2026-12-29T18:00:00Z", "completedAt": "2026-12-29T18:05:00Z"},
            {"startedAt": "2026-12-29T18:01:00Z", "completedAt": "2026-12-29T18:10:16Z"}]}
        self.assertEqual(slicehold.ci_seconds_from(view), 616)
        view["statusCheckRollup"][1]["completedAt"] = None
        self.assertIsNone(slicehold.ci_seconds_from(view))  # a check still runs
        self.assertIsNone(slicehold.ci_seconds_from({"statusCheckRollup": []}))
        self.assertIsNone(slicehold.ci_seconds_from(None))

    def test_a_pull_request_is_noted_once(self):
        d = self.make()
        self.assertTrue(slicehold.note_ci(d.root, 601, 616))
        self.assertFalse(slicehold.note_ci(d.root, 601, 700))
        self.assertEqual(slicehold.read_ci(d.root), [616])


class HoldTests(Case):
    def test_the_hold_cap_of_15_minutes_releases_the_end(self):
        d = self.make(deadline=None)
        self.merge_step(d)
        self.open_window(d, seconds=5000)  # a window that never ends in the time held
        self.assertEqual(d.veto_hold(), 0)
        self.assertEqual(self.merges, [])
        self.assertEqual(int(self.clock[0]), 900)  # exactly the cap
        held = [l for l in self.said if l.startswith("Slice end held")]
        released = [l for l in self.said if l.startswith("Slice end released")]
        self.assertEqual((len(held), len(released)), (1, 1), self.said)
        self.assertIn("at most 900 s", held[0])
        self.assertIn("cap of 900 s", released[0])

    def test_the_container_end_comes_before_the_cap_when_it_is_nearer(self):
        d = self.make(deadline=100.0)  # the container ends the driver 600 s after the slice end
        self.merge_step(d)
        self.open_window(d, seconds=5000)
        d.veto_hold()
        self.assertEqual(int(self.clock[0]), 100 + slicehold.KILL_SLACK_S)

    def test_the_stop_flag_wins(self):
        d = self.make()
        self.merge_step(d)
        self.open_window(d)
        d.home.mkdir(parents=True, exist_ok=True)
        (d.home / driver.STOP_FLAG).write_text("", encoding="utf-8")
        self.assertEqual(d.veto_hold(), 0)
        self.assertEqual((self.merges, self.clock[0]), ([], 0.0))

    def test_the_stop_flag_set_during_the_hold_releases_it_at_once_with_a_line(self):
        d = self.make()
        self.merge_step(d)
        self.open_window(d, seconds=600)
        real = d.sleep
        d.sleep = lambda s: (real(s), (d.home / driver.STOP_FLAG).write_text("", encoding="utf-8") if self.clock[0] >= 20 else None)[0]
        d.home.mkdir(parents=True, exist_ok=True)
        d.veto_hold()
        self.assertEqual(self.merges, [])
        self.assertLess(self.clock[0], 40)
        self.assertTrue(any(l.startswith("Slice end released: STOP flag") for l in self.said), self.said)

    def test_the_owner_veto_file_and_the_kill_switch_win(self):
        d = self.make()
        self.merge_step(d)
        self.open_window(d)
        (d.root / "STOP-MERGE").write_text("", encoding="utf-8")
        d.veto_hold()
        self.assertEqual((self.merges, self.clock[0]), ([], 0.0))
        (d.root / "STOP-MERGE").unlink()
        kill = d.root / ".umwayi" / "kill"
        from umwayi import kill as killmod
        self.addCleanup(lambda: None)
        original = killmod.state
        killmod.state = lambda root: killmod.ON
        try:
            d.veto_hold()
        finally:
            killmod.state = original
        self.assertEqual((self.merges, self.clock[0]), ([], 0.0))

    def test_no_window_open_means_no_hold_and_no_line(self):
        d = self.make()
        self.merge_step(d)
        self.assertEqual(d.veto_hold(), 0)
        self.assertEqual((self.said, self.clock[0]), ([], 0.0))

    def test_a_window_that_ended_is_finished_at_once_and_only_once(self):
        d = self.make()
        self.merge_step(d)
        d._write_json(driver.MERGE_WAITS, {"601": {"head": "abc", "at": d.now() - 5}})
        d.merge_judged_calls = 0
        calls = []
        inner = d.merge_judged
        d.merge_judged = lambda *a, **k: (calls.append(1), inner())[1]
        d.veto_hold()
        self.assertEqual((len(calls), len(self.merges)), (1, 1))

    def test_a_refused_window_is_asked_once_not_in_a_loop(self):
        d = self.make()
        d._write_json(driver.MERGE_WAITS, {"601": {"head": "abc", "at": d.now() - 5}})
        calls = []
        d.merge_judged = lambda *a, **k: calls.append(1) or 0  # the step refused and left the entry
        d.veto_hold()
        self.assertEqual(len(calls), 1)

    def test_a_veto_that_withdraws_the_window_releases_the_hold_with_its_reason(self):
        """N-17 (G-0421 note 2a): the panel or the owner takes the accepted pull request out of `merge-wait.json` before the window ends."""
        d = self.make()
        self.merge_step(d)
        self.open_window(d, seconds=600)
        real = d.sleep
        d.sleep = lambda s: (real(s), d._write_json(driver.MERGE_WAITS, {}) if self.clock[0] >= 20 else None)[0]
        self.assertEqual(d.veto_hold(), 0)
        self.assertEqual(self.merges, [])
        self.assertLess(self.clock[0], 40)
        released = [l for l in self.said if l.startswith("Slice end released")]
        self.assertEqual(len(released), 1, self.said)
        self.assertIn("veto", released[0])
        self.assertIn("#601", released[0])
        self.assertNotIn("no pull request is inside its veto window any more", released[0])

    def test_a_window_that_ends_and_is_finished_is_no_veto(self):
        d = self.make()
        self.merge_step(d)
        self.open_window(d, seconds=30)
        d.veto_hold()
        self.assertEqual(len(self.merges), 1)
        self.assertFalse(any("veto, the veto window" in l for l in self.said), self.said)

    def test_a_pull_request_that_is_closed_in_the_window_releases_the_hold_with_its_reason(self):
        """N-17 (G-0421 note 2b): the accepted pull request is closed while its window is open: nothing is left to merge."""
        d = self.make()
        self.merge_step(d)
        self.open_window(d, seconds=600)
        real = d.sleep

        def sleep(s):
            real(s)
            if self.clock[0] >= 20:
                self.states[601] = "CLOSED"
        d.sleep = sleep
        self.assertEqual(d.veto_hold(), 0)
        self.assertEqual(self.merges, [])
        self.assertLess(self.clock[0], 60)
        released = [l for l in self.said if l.startswith("Slice end released")]
        self.assertEqual(len(released), 1, self.said)
        self.assertIn("pull request #601 is closed", released[0])

    def test_a_pull_request_that_is_open_or_unreadable_keeps_the_hold(self):
        d = self.make()
        self.merge_step(d)
        self.open_window(d, seconds=60)
        self.states[601] = None  # GitHub could not be asked: fail open
        d.veto_hold()
        self.assertEqual(len(self.merges), 1)
        self.assertGreaterEqual(self.merges[0][1], 60)


class HistoryCeilingTests(unittest.TestCase):
    """Note 4: the 1500 s ceiling of `goalfix.history_floor` in a 3600 s slice (the loop gets 70 percent, 2520 s)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for secs in (3000, 3100, 3200, 3300):
            goalfix.note_history(self.root, "build", secs)

    def floor_with(self, loop_s):
        with mock.patch.object(goalloop, "_HIST_ROOT", [self.root]), mock.patch.object(goalloop, "_RUNS", []), \
                mock.patch.object(goalloop, "_BEGUN", [loop_s, 0.0]):
            return goalloop.start_floor()

    def test_runs_of_3000_s_hold_the_floor_at_the_ceiling_in_a_full_slice(self):
        self.assertEqual(self.floor_with(2520), 1500)

    def test_the_first_start_of_a_loop_is_never_blocked_whatever_the_history(self):
        for loop_s in (600, 1200, 1500, 1560, 2520):
            self.assertLess(self.floor_with(loop_s), loop_s, loop_s)  # the cap is the loop's seconds less 60: a task can always start at the loop's start

    def test_the_ceiling_blocks_only_the_late_starts(self):
        said = []
        with mock.patch.object(goalloop, "_HIST_ROOT", [self.root]), mock.patch.object(goalloop, "_RUNS", []), \
                mock.patch.object(goalloop, "_BEGUN", [2520, 0.0]):
            with mock.patch.object(goalloop, "_build_left", return_value=2520):
                self.assertTrue(goalloop.build_may_start(said.append, "build", floor=goalloop.start_floor()))
            with mock.patch.object(goalloop, "_build_left", return_value=1400):
                self.assertFalse(goalloop.build_may_start(said.append, "build", floor=goalloop.start_floor()))


if __name__ == "__main__":
    unittest.main()
