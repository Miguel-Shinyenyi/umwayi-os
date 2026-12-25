"""G-0621: a start that began nothing names each filter that holds the task (lock, window, files, budget, main), as a
scheduler event does. The race of sibling loops that pick one task shows as `lock`."""
import types
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goal as gl, goalloop, goalrun as gr, goalstate as gs


class BlockedByTest(cs.CmdCase):
    def test_free_task_has_no_filter(self):
        goal = self.g_approved()
        self.assertEqual(goalloop.blocked_by(self.ctx([]), goal, "T-01"), "")

    def test_held_lock_is_named(self):
        goal = self.g_approved()
        with gs.task_lock(self.root, goal, "T-01"):
            why = goalloop.blocked_by(self.ctx([]), goal, "T-01")
        self.assertIn(f"lock (held by another run of goal {goal} task T-01)", why)

    def test_main_not_updated_is_named(self):
        goal = self.g_approved()
        taken = types.SimpleNamespace(moved=False, current=False, line="main was not updated: a goal run is going.")
        self.assertEqual(goalloop.blocked_by(self.ctx([]), goal, "T-01", taken), "main not updated (a goal run is going)")

    def test_budget_and_window_are_named_together(self):
        goal = self.g_approved()
        with mock.patch.object(gr, "budget_block", return_value="task"), \
                mock.patch.object(goalloop.goalwindow, "limit", return_value=0):
            why = goalloop.blocked_by(self.ctx([]), goal, "T-01")
        self.assertEqual(why, "window (0 of 0), budget (task)")


class LoserLineTest(cs.CmdCase):
    def test_lost_race_says_lock_not_no_run_began(self):
        goal = self.g_approved()

        def lost(ctx, g, t=None):  # a sibling loop took the task lock between the pick and the supervisor
            self.lock = gs.task_lock(self.root, g, "T-01")
            self.lock.__enter__()
            return gr.Outcome(0, "queued", "approved", "waiting")

        with mock.patch.object(gl, "_run_one", side_effect=lost):
            goalloop.run_loop(self.ctx([]), goal, 1, 1, lambda s: None)
        self.lock.__exit__(None, None, None)
        lines = [x for x in self.out if "did not start" in x]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn("did not start: blocked by: lock (held by another run of goal", lines[0])
        self.assertNotIn("no run began", lines[0])


if __name__ == "__main__":
    unittest.main()
