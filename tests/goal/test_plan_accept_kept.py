"""G-0186 T-02: the owner command umwayi goal accept-plan takes a kept over budget
plan at its measured cost, so the plan waits for approval."""

import unittest

from tests.goal import cmdsupport as cs
from umwayi import goal as gl
from umwayi import goalstate as gs
from umwayi import logbook
from umwayi import taskqueue

PLAN_BUDGET = 20
OVER_SPEND = 23


class PlanAcceptKeptTests(cs.CmdCase):
    def over_start(self, tasks=2, spend=OVER_SPEND, budget=PLAN_BUDGET):
        del self.err[:]
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", budget,
                         scripts=[{"steps": [cs.plan_line(tasks=tasks)], "spend": spend}])
        self.assertEqual(code, 2, self.err)
        return gs.list_goals(self.root)[-1]

    def accept(self, goal):
        c = self.ctx()
        return gl.dispatch(c, cs.ns(goal_command="accept-plan", goal=goal))

    def test_accept_kept_plan_waits_for_approval_and_show_lists_its_tasks(self):
        goal = self.over_start()
        self.assertEqual(self.accept(goal), 0, self.err)
        del self.out[:]
        self.assertEqual(self.call("show", goal), 0, self.err)
        text = "\n".join(self.out)
        self.assertIn("T-01", text)
        self.assertIn("T-02", text)

    def test_accepted_plan_has_plan_json_a_queue_row_no_refusal_and_a_waiting_status(self):
        goal = self.over_start()
        self.assertEqual(self.accept(goal), 0, self.err)
        self.assertTrue((gs.goal_dir(self.root, goal) / "plan.json").exists())
        rows = [r for r in taskqueue.list_rows(self.root) if r.status == "open"]
        self.assertEqual(len(rows), 1)
        self.assertIn(goal, rows[0].title)
        g = gs.read_goal(self.root, goal)
        self.assertIsNone(g["refused"])
        del self.out[:]
        self.assertEqual(self.call("status", goal), 0)
        self.assertTrue(any("has a plan that waits for the panel, which decides first" in line for line in self.out))

    def test_one_new_logbook_entry_names_goal_cost_and_old_budget_and_budget_equals_cost(self):
        goal = self.over_start()
        before = len(logbook.read_checked(self.root))
        self.assertEqual(self.accept(goal), 0, self.err)
        after = logbook.read_checked(self.root)
        self.assertGreater(len(after), before)
        named = [e for e in after[before:]
                 if e.source == gs.SOURCE and goal in e.added
                 and str(OVER_SPEND) in e.added and str(PLAN_BUDGET) in e.added]
        self.assertEqual(len(named), 1)
        self.assertEqual(gs.read_goal(self.root, goal)["plan_budget_uu"], OVER_SPEND)

    def files_of(self, goal):
        return {p.name: p.read_bytes() for p in gs.goal_dir(self.root, goal).iterdir() if p.is_file()}

    def test_accept_without_a_kept_plan_is_refused_and_changes_nothing(self):
        del self.err[:]
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", PLAN_BUDGET,
                         scripts=[{"steps": [{"print": "hello"}], "spend": 5}])
        self.assertEqual(code, 2, self.err)
        unclear = gs.list_goals(self.root)[-1]
        before_log = (self.root / "LOGBOOK.md").read_bytes()
        before_files = self.files_of(unclear)
        self.assertEqual(self.accept(unclear), 2)
        self.assertEqual((self.root / "LOGBOOK.md").read_bytes(), before_log)
        self.assertEqual(self.files_of(unclear), before_files)

    def test_accept_with_a_plan_already_is_refused_and_changes_nothing(self):
        goal = self.g_start()
        before_log = (self.root / "LOGBOOK.md").read_bytes()
        before_files = self.files_of(goal)
        self.assertEqual(self.accept(goal), 2)
        self.assertEqual((self.root / "LOGBOOK.md").read_bytes(), before_log)
        self.assertEqual(self.files_of(goal), before_files)

    def test_accept_without_a_terminal_is_refused_and_changes_nothing(self):
        goal = self.over_start()
        before_log = (self.root / "LOGBOOK.md").read_bytes()
        before_files = self.files_of(goal)
        self.terminal = False
        self.assertEqual(self.accept(goal), 2)
        self.assertIn("needs a terminal", "\n".join(self.err))
        self.assertEqual((self.root / "LOGBOOK.md").read_bytes(), before_log)
        self.assertEqual(self.files_of(goal), before_files)
        self.terminal = True

    def test_the_refusal_line_of_start_names_accept_plan_with_the_goal_id(self):
        goal = self.over_start()
        self.assertIn(f"umwayi goal accept-plan {goal}", self.err[0])


if __name__ == "__main__":
    unittest.main()
