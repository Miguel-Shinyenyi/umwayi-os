"""G-0563 (coordinator order, with G-0567): a goal planned from a gap row that ran and parked every task as fix_cap or failed_scope is
planned again ONCE from the same row (it counts in the row's 6 rounds); a second parked goal keeps the row in work, so no third goal comes
from it. A goal that still has a task to build keeps the row in work. Planted root, no helper, no network."""
from tests.test_g0503_goal_creation_rounds import RowRounds
from umwayi import gapfeed, goal as gl, goalstate as gs, taskqueue


class GapReplan(RowRounds):
    def close_gap_rows(self):
        """G-0641 (R9): the gap rows of a park are planned before any other row, so a test that looks at the original row closes them first."""
        for r in taskqueue.open_tasks(self.root):
            if gapfeed.MARK in r.title:
                taskqueue.close(self.root, r.id, self.when, reason="closed by the test")

    def park(self, goal, reason="fix_cap"):
        for t in gs.list_tasks(self.root, goal):
            gs.change_state(self.root, goal, t, "needs owner", reason, when=self.when, now=self.clock())

    def planned_and_approved(self):
        goal, _text = self.plan_again()
        self.assertEqual(self.g_approve(goal), 0, self.err)
        return goal

    def test_a_goal_that_ran_and_parked_is_replanned_once_and_never_a_third_time(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        first = self.planned_and_approved()
        self.assertIsNone(gl._next_row(self.qctx()))  # its tasks are queued: in work
        self.park(first)
        self.close_gap_rows()
        got = gl._next_row(self.qctx())
        self.assertEqual(got.id, row)
        self.assertIn(f"Goal creation: row {row} round 2 of 6", self.said)
        second = self.planned_and_approved()
        self.assertNotEqual(first, second)
        self.park(second)
        again = gl._next_row(self.qctx())  # two parked goals: no third goal from this row (the gap rows of the parks are others)
        self.assertTrue(again is None or again.id != row, again)
        self.assertEqual(self.rows()[row].status, "open")
        self.assertEqual(len([g for g in gs.list_goals(self.root)]), 2)

    def test_the_replan_stays_inside_the_six_rounds(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        for _ in range(4):
            goal, _t = self.plan_again()
            self.stop(goal)
        goal = self.planned_and_approved()
        self.park(goal)
        self.close_gap_rows()
        self.assertEqual(gl._next_row(self.qctx()).id, row)  # the sixth and last round
        self.assertIn(f"Goal creation: row {row} round 6 of 6", self.said)

    def test_a_parked_goal_is_seen_as_parked_and_expire_leaves_other_rows_alone(self):
        row = taskqueue.add(self.root, "task", "Gap: " + "x", "Read it.", self.when).id
        goal = self.planned_and_approved()
        self.park(goal)
        # gap rows only: this row has no gap mark, so expire leaves it; the pure helper says the goal is parked
        self.assertIsNone(gl.expire_gap_row(self.root, self.when))
        self.assertTrue(gl._parked_goal(self.qctx(), goal))
        self.assertEqual(self.rows()[row].status, "open")
