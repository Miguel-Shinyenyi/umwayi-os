"""G-0303 T-02: a plan lane loop that the guard or a drain ends names that in its plan lane line."""

import contextlib
import os
import unittest
from unittest import mock

from tests.goal import test_goal_loop as loop_tests
from umwayi import goal as gl
from umwayi import goalloop, guidance, kill


class EndCase(loop_tests.LoopCase):
    def setUp(self):
        super().setUp()
        self.publishing = False
        self.goal = self.g_ready(goalloop.MIN_QUEUED)  # enough queued tasks: a plan lane pass starts no planning run

    def run_lane(self, word=goalloop.PLAN_LANE, passes=3, drained=False, guard=None):
        @contextlib.contextmanager
        def already_drained():
            goalloop._DRAIN.set()  # `run_loop` has cleared it by now: this is a drain before the first pass
            yield

        self.addCleanup(goalloop._DRAIN.clear)
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, {goalloop.LANE_ENV: word}))
            if drained:
                stack.enter_context(mock.patch.object(goalloop, "_drain_signal", already_drained))
            if guard is not None:
                stack.enter_context(mock.patch.object(gl, "_guard", side_effect=guard))
            return self.loop(self.goal, passes=passes)

    def drain_in_a_wait(self):
        self.on_nap = lambda n: goalloop._DRAIN.set()

    def lines(self):
        return [line for line in self.out if line.startswith("Loop: plan lane:")]

    def assert_last_held(self, by):
        lines = self.lines()
        self.assertTrue(lines, self.text())
        self.assertTrue(lines[-1].endswith(f"; nothing was planned, held by {by}."), self.text())


class GuardTests(EndCase):
    def test_the_guard_asks_first(self):
        self.assertEqual(self.run_lane(guard=gl.AskFirst("a source changed")), goalloop.ASK)
        self.assert_last_held("the guard")
        self.assertIn("a source changed", "\n".join(self.err))

    def test_the_guidance_module_asks_first(self):
        self.assertEqual(self.run_lane(guard=guidance.AskFirst("a source changed")), goalloop.ASK)
        self.assert_last_held("the guard")

    def test_counts_that_cannot_be_read_keep_the_line_and_the_exit_code(self):
        with mock.patch.object(goalloop, "_lane_line", side_effect=OSError("unreadable")):
            self.assertEqual(self.run_lane(guard=gl.AskFirst("a source changed")), goalloop.ASK)
        self.assertEqual(self.lines(), ["Loop: plan lane: nothing was planned, held by the guard."])


class DrainTests(EndCase):
    def test_a_drain_before_a_pass(self):
        self.assertEqual(self.run_lane(drained=True), 0, self.err)
        self.assertEqual(self.naps, 0)
        self.assertEqual(len(self.lines()), 1, self.text())
        self.assert_last_held("the drain")
        self.assertIn(goalloop.DRAIN_LINE, self.out)

    def test_a_drain_during_the_wait_between_passes(self):
        self.drain_in_a_wait()
        self.assertEqual(self.run_lane(), 0, self.err)
        self.assertEqual(self.naps, 1)
        self.assert_last_held("the drain")
        self.assertIn(goalloop.DRAIN_LINE, self.out)


class BuildLaneTests(EndCase):
    def test_a_drained_build_lane_says_no_plan_lane_line(self):
        self.assertEqual(self.run_lane(goalloop.BUILD_LANE, drained=True), 0, self.err)
        self.assertIn(goalloop.DRAIN_LINE, self.out)
        self.assertNotIn("plan lane:", self.text())

    def test_a_build_lane_drained_in_a_wait_says_no_plan_lane_line(self):
        self.drain_in_a_wait()
        self.assertEqual(self.run_lane(goalloop.BUILD_LANE, passes=10), 0, self.err)
        self.assertIn(goalloop.DRAIN_LINE, self.out)
        self.assertNotIn("plan lane:", self.text())

    def test_a_build_lane_stopped_by_the_guard_says_no_plan_lane_line(self):
        self.assertEqual(self.run_lane(goalloop.BUILD_LANE, guard=gl.AskFirst("a source changed")), goalloop.ASK)
        self.assertNotIn("plan lane:", self.text())


class KillTests(EndCase):
    def assert_neither(self):
        self.assertNotIn("held by the drain", self.text())
        self.assertNotIn("held by the guard", self.text())

    def test_the_kill_switch_before_a_pass(self):
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.run_lane(drained=True), goalloop.ASK)
        self.assert_neither()

    def test_the_kill_switch_during_a_wait(self):
        def both(n):
            goalloop._DRAIN.set()  # the kill switch comes first also when a drain is set too
            kill.turn_on(self.root, self.when)

        self.on_nap = both
        self.assertEqual(self.run_lane(), goalloop.ASK)
        self.assertEqual(self.naps, 1)
        self.assert_neither()


if __name__ == "__main__":
    unittest.main()
