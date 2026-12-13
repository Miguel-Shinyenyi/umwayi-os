"""The owner, 2026-12-13: planning, building and review are separate lanes that go side by side. The driver of a project
with `lanes` starts one goal loop that only plans (`UMWAYI_LANE=plan`) and its other loops that only build
(`UMWAYI_LANE=build`). A loop with no lane named does both in turn, as before."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from tests.goal import test_loop_keeps_ready as kr
from umwayi import goalloop
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class LaneCase(kr.ReadyCase):
    def in_lane(self, word):
        p = mock.patch.dict(os.environ, {goalloop.LANE_ENV: word})
        p.start()
        self.addCleanup(p.stop)

    def states(self, goal):
        return [gs.read_task(self.root, goal, t)["state"] for t in gs.list_tasks(self.root, goal)]


class LaneWordTests(unittest.TestCase):
    def test_only_the_two_lane_words_name_a_lane(self):
        self.assertEqual(goalloop.lane({goalloop.LANE_ENV: "plan"}), goalloop.PLAN_LANE)
        self.assertEqual(goalloop.lane({goalloop.LANE_ENV: "build"}), goalloop.BUILD_LANE)
        for word in ("", "review", "PLAN", "plan,build"):
            self.assertIsNone(goalloop.lane({goalloop.LANE_ENV: word}), word)
        self.assertIsNone(goalloop.lane({}))


class PlanLaneTests(LaneCase):
    def test_the_plan_lane_plans_and_starts_no_task(self):
        goal = self.g_ready(1)
        self.task_row()
        self.in_lane("plan")
        self.assertEqual(self.run_loop(goalloop.ALL, passes=3), 0, self.err)
        self.assertEqual(len(self.calls), 1)  # one plan: after it a plan waits, so the later passes ask for none
        self.assertEqual(len(self.goals()), 2)
        self.assertEqual(self.states(goal), ["queued"])  # the task that was ready is not built by this lane
        self.assertIn("Loop: this is the plan lane. It keeps a plan ready and builds nothing.", self.out)

    def test_the_plan_lane_plans_while_a_task_is_being_built_and_a_loop_with_no_lane_does_not(self):
        goal = self.g_ready(1)
        self.task_row()
        with mock.patch.object(gr, "run_free", lambda root: False):  # a task run holds the run lock
            self.assertIsNone(goalloop._wants_plan(self.ctx(), goal))  # no lane: planning waits for the run, as before
            self.in_lane("plan")
            self.assertIsNotNone(goalloop._wants_plan(self.ctx(), goal))
            self.assertEqual(self.run_loop(goalloop.ALL, passes=2), 0, self.err)
        self.assertEqual(len(self.calls), 1)

    def test_the_plan_lane_asks_again_in_a_later_pass_once_no_plan_waits(self):
        self.g_ready(1)
        self.task_row()
        self.in_lane("plan")
        waits = iter([True, False])  # a plan waits in the first pass and is answered before the second

        with mock.patch.object(goalloop, "_plan_waits", lambda ctx: next(waits, False)):
            self.assertEqual(self.run_loop(goalloop.ALL, passes=2), 0, self.err)
        self.assertEqual(len(self.calls), 1)  # nothing in the first pass, one plan in the second

    def test_the_plan_lane_stops_on_the_kill_switch_like_any_loop(self):
        from umwayi import kill
        self.g_ready(1)
        self.task_row()
        self.in_lane("plan")
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.run_loop(goalloop.ALL, passes=2), 3)
        self.assertEqual(self.calls, [])


class HaltedGoalTests(LaneCase):
    """Q-0322: in the third run with lanes the only approved goal left had a stopped task. The plan lane wanted no plan,
    the build lane ended as failed, and every round of the driver ended with nothing moved."""

    def halted(self):
        goal = self.g_ready(1)
        self.move(goal, "T-01", "stopped", "owner")
        self.task_row()
        return goal

    def test_the_plan_lane_plans_the_next_work_when_only_a_halted_goal_remains(self):
        goal = self.halted()
        self.in_lane("plan")
        self.assertEqual(self.run_loop(goalloop.ALL, passes=3), 0, self.err)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.goals()), 2)
        self.assertEqual(self.states(goal), ["stopped"])  # nothing of the halted goal starts

    def test_the_build_lane_ends_with_no_failure_when_only_a_halted_goal_remains_and_plans_nothing(self):
        self.halted()
        self.in_lane("build")
        self.assertEqual(self.run_loop(goalloop.ALL, passes=3, scripts=[]), 0, self.err)
        self.assertEqual(self.calls, [])
        self.assertTrue(any("Only halted goals remain" in line and "The build lane has nothing to build" in line
                            for line in self.out))

    def test_a_loop_with_no_lane_still_ends_with_no_when_only_a_halted_goal_remains(self):
        self.halted()
        self.assertEqual(self.run_loop(goalloop.ALL, passes=3, scripts=[]), 2)
        self.assertTrue(any("No: only halted goals remain" in line for line in self.err + self.out))


class BuildLaneTests(LaneCase):
    def test_the_build_lane_builds_and_never_plans(self):
        goal = self.g_ready(1)
        self.task_row()
        self.in_lane("build")
        self.assertEqual(self.run_loop(goalloop.ALL, passes=4, scripts=[]), 0, self.err)
        self.assertEqual(self.calls, [])  # under two queued tasks and still no plan is asked for
        self.assertEqual(len(self.goals()), 1)
        self.assertNotEqual(self.states(goal), ["queued"])  # the ready task was started


if __name__ == "__main__":
    unittest.main()
