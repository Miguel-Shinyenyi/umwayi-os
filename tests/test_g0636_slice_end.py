"""G-0636 (R4, e2e29): the slice end line prints when the drain ends the loop in a wait, and the loop says once that no build
can start and stops looking for builds. Fakes only."""
import contextlib
import os
import unittest
from unittest import mock

from tests.goal import test_goal_loop as loop_tests
from umwayi import goalloop


class SliceEndCase(loop_tests.LoopCase):
    def setUp(self):
        super().setUp()
        self.publishing = False
        self.goal = self.g_ready(2)
        self.addCleanup(goalloop._DRAIN.clear)
        # run_loop stamps the module wide _BEGUN (seconds left at the start) and a short slice leaves it set: restore it, or the next
        # test of the same process (CI runs one process) sees too little time left and no build starts
        begun = goalloop._BEGUN[:]
        self.addCleanup(lambda: goalloop._BEGUN.__setitem__(slice(None), begun))

    def run_short(self, left, passes=6, drain_at_nap=1):
        naps = []

        def nap(n):
            naps.append(n)
            if len(naps) >= drain_at_nap:
                goalloop._DRAIN.set()

        self.on_nap = nap
        with mock.patch.dict(os.environ, {goalloop.LEFT_ENV: str(left)}):
            return self.loop(self.goal, passes=passes)

    def slice_lines(self):
        return [line for line in self.out if line.startswith("Slice end:")]

    def no_build_lines(self):
        return [line for line in self.out if line.startswith("Loop: no new build starts")]


class DrainInAWaitTests(SliceEndCase):
    def test_slice_end_line_prints_when_the_drain_comes_in_a_wait(self):
        self.assertEqual(self.run_short(400), 0, self.err)
        lines = self.slice_lines()
        self.assertEqual(len(lines), 1, self.text())
        self.assertIn("no build could start (", lines[0])
        self.assertIn("a build needs 420 s", lines[0])  # G-0694a: the floor is 420 s (was 900)

    def test_no_slice_end_line_when_a_task_started(self):
        self.assertEqual(self.run_short(5000), 0, self.err)
        self.assertEqual(self.slice_lines(), [], self.text())


class StopPollingTests(SliceEndCase):
    def test_the_no_build_line_is_said_once_over_many_passes(self):
        self.run_short(400, passes=5, drain_at_nap=4)
        self.assertEqual(len(self.no_build_lines()), 1, self.text())
        self.assertEqual(self.started, [])

    def test_a_goal_approved_with_little_time_left_is_told_so(self):
        text = goalloop.late_approval_text(300)  # G-0694a: the floor is 420 s (was 900)
        self.assertIn("300 s left", text)
        self.assertIn("420 s", text)
        self.assertEqual(goalloop.late_approval_text(None), "")
        self.assertEqual(goalloop.late_approval_text(2000), "")

    def test_the_wait_is_longer_when_no_build_can_start_and_never_past_the_slice(self):
        old = goalloop._BEGUN[:]
        self.addCleanup(lambda: goalloop._BEGUN.__setitem__(slice(None), old))
        goalloop._BEGUN[0], goalloop._BEGUN[1] = 600, goalloop._mono()
        self.assertEqual(goalloop._no_build_wait(60, None), 300)
        goalloop._BEGUN[0] = 100
        self.assertEqual(goalloop._no_build_wait(60, None), 99 if goalloop._build_left() == 99 else 100)
        goalloop._BEGUN[0] = None
        self.assertEqual(goalloop._no_build_wait(60, None), 60)


if __name__ == "__main__":
    unittest.main()
