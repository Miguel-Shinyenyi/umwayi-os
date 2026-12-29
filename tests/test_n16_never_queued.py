"""N-16 (Q-1901, guide G-0420 note 5): a task whose retry was granted never sits queued.

e2e53 G-M0191 T-01: three yes answers, the task queued again and never built. The e2e53 log is not readable here, so these are fixtures of the ways
a granted task can stay queued while no lane draws it. Real `_next_runnable`, `_guarded_pick`, `goalnever.track` and `goalstate.change_state`.
"""
import dataclasses
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.test_muse_try_06 import _open_units
from umwayi import budget, goal as gl, goalloop as lp, goalnever, goalstate as gs, taskqueue


class Case(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.goal = self.g_approved()
        self.said = []
        # three yes answers: the task went to the owner and was queued again each time
        for _ in range(3):
            gs.change_state(self.root, self.goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
            gs.change_state(self.root, self.goal, "T-01", "queued", "answered", when=self.when, now=self.clock())
        t = gs.read_task(self.root, self.goal, "T-01")
        gs.write_task(self.root, self.goal, "T-01", dict(t, spent_uu=500))
        self.st = lp._State()

    def c(self):
        return dataclasses.replace(self.ctx(), out=self.said.append, panel="panel_answer")

    def passes(self, n, pick=None):
        out = []
        for _ in range(n):
            self.st.begin()
            out.append(lp._guarded_pick(self.c(), self.st, None, ()))
        return out

    def spend_allowance(self):
        t = gs.read_task(self.root, self.goal, "T-01")
        gs.write_task(self.root, self.goal, "T-01", dict(t, **{gs.ALLOWANCE_UU_KEY: 120, gs.ALLOWANCE_AT_KEY: self.when}))


class PendingAllowanceBehindClosedBudget(Case):
    def test_a_pending_allowance_is_added_before_the_closed_budget_skips_the_task(self):
        """Closed mode, budget spent, the mark of a `not added yet` allowance: the pick read the budget first and skipped the task, so the allowance
        (added only for a picked task) never came and the task stayed queued."""
        self.assertFalse(budget.open_mode(self.root))
        g = gs.read_goal(self.root, self.goal)
        gs.write_goal(self.root, self.goal, dict(g, goal_budget_uu=5000))  # room in the goal budget; only the task's own is spent
        gl._pending_note(self.c(), self.goal, "T-01", True, True)
        self.assertEqual(gl._next_runnable(self.c(), None, set()), (self.goal, "T-01"), self.said)
        self.assertTrue(any("UU added" in s for s in self.said), self.said)
        self.assertFalse(gl._pending_path(self.c(), self.goal, "T-01").exists())

    def test_open_mode_with_an_own_leftover_and_a_mark_picks_and_adds(self):
        (self.root / "units.yaml").write_text(_open_units("open"), encoding="utf-8")
        gl._pending_note(self.c(), self.goal, "T-01", True, True)
        own = mock.patch.object(gl.gg, "leftover", lambda root, goal, task=None: [("task-branch", "umwayi/g-0001-t-01")])
        with own:
            self.assertEqual(gl._next_runnable(self.c(), None, set()), (self.goal, "T-01"), self.said)
        self.assertTrue(any("UU added" in s for s in self.said), self.said)


class SameReasonThreePasses(Case):
    def test_a_granted_task_skipped_for_the_budget_goes_to_the_owner_with_one_cause_line(self):
        """Closed budget, the one allowance already used, three yes answers: nothing adds an allowance, so no pass could draw it."""
        self.spend_allowance()
        self.assertEqual(lp.goalfix_max(), 3)
        picks = self.passes(2)
        self.assertEqual(picks, [None, None])
        self.assertEqual(gs.read_task(self.root, self.goal, "T-01")["state"], "queued")
        self.assertEqual(self.passes(1), [None])
        t = gs.read_task(self.root, self.goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "ask"))
        lines = [s for s in self.said if "is queued but not started" in s]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn(f"Goal {self.goal} task T-01 is queued but not started: it would pass its task budget", lines[0])
        row = t["approval"]["row"]
        self.assertTrue(any(r.id == row and r.status == "open" for r in taskqueue.list_rows(self.root)))
        self.assertIn(row, lines[0])
        self.passes(2)
        self.assertEqual(len([s for s in self.said if "is queued but not started" in s]), 1, "said once")

    def test_a_pass_that_started_the_task_ends_the_count(self):
        self.spend_allowance()
        self.passes(2)
        goalnever.started(self.st, self.goal, "T-01")
        self.assertEqual(self.passes(2), [None, None])
        self.assertEqual(gs.read_task(self.root, self.goal, "T-01")["state"], "queued")

    def test_a_wait_for_live_work_says_one_line_and_keeps_the_task_queued(self):
        with mock.patch.object(gs, "task_free", return_value=False):
            self.passes(4)
        self.assertEqual(gs.read_task(self.root, self.goal, "T-01")["state"], "queued")
        lines = [s for s in self.said if "is queued but not started" in s]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("another run holds its task lock", lines[0])

    def test_a_task_that_was_not_granted_a_retry_is_left_alone(self):
        gs.change_state(self.root, self.goal, "T-01", "running", "start", when=self.when, now=self.clock())
        self.assertFalse(goalnever.granted(self.root, self.goal, "T-01"))

    def test_a_start_that_began_nothing_with_no_filter_goes_to_the_owner_after_three_passes(self):
        c = self.c()
        for _ in range(3):
            self.st.begin()
            goalnever.waited(c, self.st, self.goal, "T-01", "", lp.goalfix_max())
        t = gs.read_task(self.root, self.goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "unclear"))
        self.assertTrue(any("the supervisor began no run" in s for s in self.said), self.said)


if __name__ == "__main__":
    unittest.main()
