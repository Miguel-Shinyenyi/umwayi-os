"""Q-0446: a task that needs the owner whose own pull request was merged is recorded as merged.

Seen live on 2026-12-14: G-0179 T-03 (`fix_cap`) and T-04 (`ask`) went to the owner after their pull requests 401 and 403
were opened. Both pull requests were repaired and merged, and both tasks went on asking for an answer.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goalpacket as gp
from umwayi import goalstate as gs
from umwayi import taskqueue


class MergedWhileWaitingTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        # The goal claim (G-0352) is not under test here: with it set in the caller's environment a plan is refused.
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("UMWAYI_CLAIM", None)
        os.environ.pop("UMWAYI_QUEUE_SIDE", None)  # a side letter changes the goal number the test expects

    def waiting(self, reason="fix_cap"):
        """A task whose work is on its branch and that then went to the owner, as after the fix cap."""
        goal = self.g_approved()
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}]
        self.assertEqual(self.call("run", goal, scripts=scripts), 0, self.err)
        gs.change_state(self.root, goal, "T-01", "needs owner", reason, when=self.when, now=self.clock(), fix_try=True)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        return goal

    def squash(self):
        rs.git(self.root, "merge", "-q", "--squash", "umwayi/g-0001-t-01")
        rs.git(self.root, "commit", "-q", "-m", "squash")
        return rs.git(self.root, "rev-parse", "HEAD")

    def test_the_merge_commit_ends_the_ask_and_the_task_is_merged(self):
        goal = self.waiting()
        row = gs.read_task(self.root, goal, "T-01")["approval"]["row"]
        self.assertEqual([r.status for r in taskqueue.list_rows(self.root) if r.id == row], ["open"])
        sha = self.squash()
        self.assertEqual(self.call("merged", goal, "T-01", sha), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"], t["commit"], t["approval"]), ("merged", "declared", sha, None))
        closed = [r for r in taskqueue.list_rows(self.root) if r.id == row]
        self.assertEqual([r.status for r in closed], ["closed"])
        self.assertEqual(closed[0].answer, "Merged")
        # the logbook still reads as a whole, the task is merged there too, and no answer of the owner was written
        tv = gs.view(self.root)[goal].tasks["T-01"]
        self.assertEqual((tv.state, tv.prev, tv.deadline), ("merged", "needs owner", None))
        self.assertFalse([e for e in self.entries() if e.source == gs.SOURCE and e.added.startswith("Approval answered: task")])
        # nothing waits for the owner any more
        self.out.clear()
        self.assertEqual(self.call("status", goal), 0)
        self.assertNotIn("needs you", "\n".join(self.out))

    def test_an_ask_of_a_fix_try_is_ended_the_same_way(self):
        goal = self.waiting("ask")
        self.assertEqual(self.call("merged", goal, "T-01", self.squash()), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "merged")

    def test_without_the_commit_or_with_one_that_is_not_on_main_nothing_changes(self):
        goal = self.waiting()
        tip = gs.read_task(self.root, goal, "T-01")["tip"]
        self.assertEqual(self.call("merged", goal, "T-01"), 2)             # no commit named: only a task in review
        self.assertIn("is not in review", "\n".join(self.err))
        self.assertEqual(self.call("merged", goal, "T-01", tip), 2)        # on the branch only
        self.assertEqual(self.call("merged", goal, "T-01", "a" * 40), 2)   # not a commit
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "fix_cap"))
        self.assertIsNotNone(t["approval"])

    def test_after_the_deadline_the_ask_is_denied_first_and_the_task_stays_stopped(self):
        goal = self.waiting()
        sha = self.squash()
        self.clock.advance(25 * 3600)
        self.assertEqual(self.call("merged", goal, "T-01", sha), 2)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "unanswered"))

    def test_the_state_function_refuses_any_other_state(self):
        goal = self.g_approved()
        with self.assertRaises(gs.GoalError):
            gs.merged_while_waiting(self.root, goal, "T-01", "a" * 40, when=self.when, now=self.clock())
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")

    def test_the_table_lets_only_a_task_that_needs_the_owner_take_this_way(self):
        self.assertTrue(gp.can_move("needs owner", "merged"))
        self.assertTrue(gp.can_move("failed", "merged"))  # Q-0592: its own pull request was merged after it failed
        for old in ("queued", "running", "stopped", "merged"):
            self.assertFalse(gp.can_move(old, "merged"), old)
        self.assertFalse(gs.fix_move_ok("needs owner", "merged"))


if __name__ == "__main__":
    unittest.main()
