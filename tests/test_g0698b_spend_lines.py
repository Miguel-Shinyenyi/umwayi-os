"""G-0698b (guide G-0399 asks 1 and 4, Q-1408): the loop prints what still stops work in open budget mode, the build start floor, the UU of
the slice and the day on each `Loop:` line, and the UU of each run with its role and run id. Real functions on fake roots and a fake clock;
no network, no helper. Each test failed on the code before this change (the new module and the lines did not exist)."""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import test_loop_one_waiting as tw
from tests.test_muse_try_06 import _open_ledger, _open_units
from umwayi import bedrockgate, goalloop, loopspend, rules, saidmemo, units


class LimitsLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "units.yaml").write_text(_open_units("open"), encoding="utf-8")
        self.day = rules.system_today()

    def test_one_line_names_every_remaining_stop_with_numbers_read_from_the_code(self):
        u = units.load(self.root, self.day)
        line = loopspend.limits_line(self.root, self.day, 420, None, 0, environ={loopspend.PROXY_ENV: "150 calls a run, 600 a slice"})
        self.assertNotIn("\n", line)
        self.assertIn("open budget mode", line)
        self.assertIn(f"per run {u.limits['per_run']} UU", line)
        self.assertIn(f"day {u.limits['per_day']} UU", line)
        self.assertIn(f"Bedrock stop at {bedrockgate.STOP_PERCENT} percent of credits", line)
        self.assertIn("proxy caps 150 calls a run, 600 a slice", line)

    def test_the_start_floor_is_in_the_line_flat_or_measured(self):
        flat = loopspend.limits_line(self.root, self.day, 420, None, 0, environ={})
        self.assertIn("build start floor 420 s.", flat)
        self.assertIn("proxy caps not named", flat)
        measured = loopspend.limits_line(self.root, self.day, 124, 124, 8, environ={})
        self.assertIn("build start floor 124 s, the median of 8 runs.", measured)

    def test_runs_text_names_role_run_and_uu(self):
        self.assertEqual(loopspend.runs_text([]), "")
        self.assertEqual(loopspend.runs_text([("builder", "ab" * 8, 5), ("tester", "cd" * 8, 2)]),
                         f" Spent 7 UU: builder {'ab' * 8} 5 UU, tester {'cd' * 8} 2 UU.")


class SliceLines(tw.WaitingCase):
    def setUp(self):
        super().setUp()
        self.open_prs = []
        self.now_s = [0.0]
        env = {"UMWAYI_SLICE_ID": "slice-g0698b", goalloop.LEFT_ENV: "300"}
        for p in (mock.patch.object(goalloop, "_mono", lambda: self.now_s[0]), mock.patch.dict(os.environ, env, clear=False)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: saidmemo.drop(self.root, "limits", 0))
        self.addCleanup(lambda: goalloop._RUNS.__setitem__(slice(None), []))
        goalloop._RUNS[:] = []
        (self.root / "units.yaml").write_text(_open_units("open"), encoding="utf-8")

    def test_the_slice_start_line_is_said_once_with_the_floor(self):
        goal = self.g_ready(1)
        self.assertEqual(self.loop(goal, passes=3), 0, self.err)
        lines = [x for x in self.out if x.startswith("Loop: slice limits")]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn(f"build start floor {goalloop.start_floor()} s", lines[0])

    def test_every_loop_line_ends_with_the_uu_of_the_slice_and_the_day(self):
        _open_ledger(self.root, rules.system_today(), runs=((1, 100), (2, 100)))
        goal = self.g_ready(1)
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        mine = [x for x in self.out if x.startswith("Loop: no new build starts")]
        self.assertTrue(mine, self.out)
        self.assertTrue(re.search(r" \[UU slice 0, day (2\d\d)\]$", mine[0]), mine[0])  # the two runs (200 UU) were in the ledger before the loop began; the goal setup adds a few
        loops = [x for x in self.out if x.startswith("Loop:")]
        self.assertTrue(all(re.search(r" \[UU slice \d+, day \d+\]$", x) for x in loops), loops)

    def test_the_run_end_line_carries_each_runs_uu_with_role_and_run_id(self):
        """Q-1408: a cost per task can be read from the one run end line."""
        os.environ[goalloop.LEFT_ENV] = "5000"
        goal = self.g_ready(1)
        plain = self.fake_supervise

        def supervise(env, g):
            loopspend.note_run("builder", "0123456789abcdef", 5)
            loopspend.note_run("tester", "fedcba9876543210", 2)
            return plain(env, g)
        self.fake_supervise = supervise
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        ended = [x for x in self.out if " run ended after " in x]
        self.assertTrue(ended, self.out)
        self.assertIn(" Spent 7 UU: builder 0123456789abcdef 5 UU, tester fedcba9876543210 2 UU.", ended[0])

    def test_a_plain_run_keeps_its_bytes(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("UMWAYI_SLICE_ID", None)
            goal = self.g_ready(1)
            self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertIn("Loop: no new build starts, 300 s left, a build needs at least 420 s", self.out)
        self.assertEqual([x for x in self.out if "slice limits" in x or "[UU slice" in x], [])


class StartFloorMinimum(tw.WaitingCase):
    """Ask 4: a build never starts with less than ADAPT_FLOOR_S (120 s) left, whatever the measured median."""

    def setUp(self):
        super().setUp()
        self.now_s = [0.0]
        p = mock.patch.object(goalloop, "_mono", lambda: self.now_s[0])
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: goalloop._RUNS.__setitem__(slice(None), []))
        self.addCleanup(lambda: goalloop._BEGUN.__setitem__(slice(None), [None, 0.0]))

    def test_a_median_below_120_s_still_needs_120_s(self):
        goalloop._RUNS[:] = [10, 20, 30]  # the median is 20 s
        self.assertEqual(goalloop.median_run_s(), 20)
        self.assertEqual(goalloop.ADAPT_FLOOR_S, 120)
        said = []
        for left, may in ((119, False), (120, True)):
            goalloop._BEGUN[0], goalloop._BEGUN[1] = left, 0.0
            self.assertEqual(goalloop.build_may_start(said.append), may, left)
        self.assertEqual(said, ["Loop: no new build starts, 119 s left, a build needs at least 120 s"])


if __name__ == "__main__":
    unittest.main()
