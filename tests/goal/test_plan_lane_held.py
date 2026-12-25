"""G-0303 T-01: the plan lane's line names what held a pass that planned nothing."""

import contextlib
import os
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import test_goal_loop_all as loop_all
from umwayi import goalloop
from umwayi import taskqueue


class HeldCase(loop_all.AllCase):
    def setUp(self):
        super().setUp()
        self.publishing = False
        (self.root / "main-goal.md").write_text("## Current module\n\nShadow mode\n", encoding="utf-8")

    def row(self, title="Shadow: a piece of work"):
        taskqueue.add(self.root, "task", title, "in deploy/driver.py", self.when)

    def plan_lane(self, goal=goalloop.ALL, passes=1, scripts=()):
        c = self.ctx(list(scripts))
        with contextlib.ExitStack() as stack:
            for p in self.patches():
                stack.enter_context(p)
            stack.enter_context(mock.patch.dict(os.environ, {goalloop.LANE_ENV: goalloop.PLAN_LANE}))
            self.assertEqual(goalloop.run_loop(c, goal, 1, passes, self.nap), 0, self.err)

    def lines(self):
        return [line for line in self.out if line.startswith("Loop: plan lane:")]

    def assert_held(self, by):
        lines = self.lines()
        self.assertEqual(len(lines), 1, self.text())
        self.assertTrue(lines[0].endswith(f"; nothing was planned, held by {by}."), lines[0])


class HeldByTests(HeldCase):
    def test_a_task_that_holds_the_owner_gate(self):
        goal = self.g_ready(1)
        self.move(goal, "T-01", "needs owner", "unclear")
        self.row()
        # G-0681b (on purpose): in shadow mode a wait the panel handles is no owner gate and the lane plans on, so this pin is read with
        # shadow mode off, where the gate still holds the lane.
        with mock.patch("umwayi.goal._shadow_run", return_value=False):
            self.plan_lane(goal)
        self.assert_held("the gate")

    def test_no_row_at_all(self):
        self.g_ready(1)
        self.plan_lane()
        self.assert_held("no row")

    def test_only_a_row_of_another_module(self):
        self.g_ready(1)
        self.row("Budget: another piece of work")
        self.plan_lane()
        self.assert_held("no row")

    def test_a_plan_waiting_for_the_panel(self):
        self.g_ready(1)
        self.g_start(1)
        self.row()
        self.plan_lane()
        self.assert_held("a waiting plan")

    def test_enough_startable_queued_tasks(self):
        self.g_ready(goalloop.MIN_QUEUED)
        self.assertGreaterEqual(goalloop._queued_count(self.ctx()), goalloop.MIN_QUEUED)
        self.row()
        self.plan_lane()
        self.assert_held("queued tasks")

    def test_a_made_plan_names_no_holding_condition(self):
        self.g_ready(1)
        self.row()
        self.plan_lane(scripts=[{"steps": [cs.plan_line(1)], "spend": 5}])
        lines = self.lines()
        self.assertEqual(len(lines), 1, self.text())
        self.assertIn("a plan was made", lines[0])
        self.assertNotIn("held by", lines[0])


class SaidOnceTests(HeldCase):
    def test_once_for_the_same_condition_and_again_when_it_changes(self):
        self.g_ready(1)
        self.plan_lane(passes=4)
        self.assert_held("no row")

        del self.out[:]
        holds = iter(["the gate"] * 3 + ["queued tasks"] * 2)

        def wants(ctx, goal, held=None):
            held.append(next(holds))

        with mock.patch.object(goalloop, "_wants_plan", wants):
            self.plan_lane(passes=5)
        lines = self.lines()
        self.assertEqual(len(lines), 2, self.text())
        self.assertTrue(lines[0].endswith("held by the gate."), lines[0])
        self.assertTrue(lines[1].endswith("held by queued tasks."), lines[1])


if __name__ == "__main__":
    unittest.main()
