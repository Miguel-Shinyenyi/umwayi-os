"""An answered task with work on its branch and no pull request gets a fix try, not a build from the start.

Seen live on 2026-12-14 (goal G-0191 task T-02): the tester's answer was unclear, so the task went to the owner with
its work kept on its branch and nothing published. The owner said yes three times. Each time the loop built the task
from the start, the build found the task's own branch in the way and the task stopped as `leftover`. The loop sent an
answered task to a fix try only when its pull request was open (2026-12-13, G-0179 T-02).

The real supervisor with fake helpers as real child processes, in a real git root; the loop is the real one.
"""
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.goal.test_loop_retries_failed import T1, fixing
from umwayi import goalfix, goallog, goalloop
from umwayi import goalstate as gs

SAID = "was answered and its work is on its branch, with no pull request"


class KeptBranchTests(cs.CmdCase):
    def answered_goal(self):
        """A task that stopped at the tester as unclear, with its work on its branch, and the owner's yes."""
        goal = self.g_approved()
        self.call("run", goal, scripts=[{"steps": rs.builder_steps(goal, T1), "spend": 2},
                                        {"steps": rs.tester_steps(("unclear",)), "spend": 1}])
        self.assertEqual(self.task_state(goal), ("needs owner", "unclear"), self.out + self.err)
        code = self.call("answer", goal, T1, "yes")
        self.assertEqual((code, self.task_state(goal)), (0, ("queued", "answered")), self.out + self.err)
        record = gs.read_task(self.root, goal, T1)
        self.assertTrue(goalfix.holds_work(record), "the record keeps the branch and its tip")
        del self.out[:], self.err[:]
        return goal

    def loop(self, goal, scripts, passes=2):
        return goalloop.run_loop(self.ctx(scripts), goal, 1, passes, lambda s: None)

    def tries(self, goal):
        return goalfix.try_results(goallog.read(gs.events_path(self.root, goal, T1).read_bytes())[0])

    def test_it_gets_a_fix_try_on_its_branch_and_reaches_review(self):
        goal = self.answered_goal()
        self.loop(goal, fixing(1))
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.out + self.err)
        self.assertEqual(self.tries(goal), ["passed"])
        self.assertTrue(any(SAID in line for line in self.out), self.out)

    def test_without_the_rule_the_start_clears_its_own_tree_and_builds_again(self):
        # until 2026-12-14 the loop stopped this task as leftover; the start now clears its own tree, so the task is built again
        goal = self.answered_goal()
        with mock.patch.object(goalloop, "_holds_branch", lambda ctx, g, t: False):
            self.loop(goal, fixing(1))
        # G-0681a (on purpose): what the loop did until 2026-12-14 is no longer a stop at leftover: the start itself clears its own tree and
        # parks the branch after a yes, so the task is built again (the fix try rule still carries the work on its own branch in the other test)
        self.assertNotEqual(self.task_state(goal), ("needs owner", "leftover"), self.out + self.err)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.out + self.err)  # built again by the start, not parked at leftover
        self.assertNotIn("stops as leftover", " ".join(self.out + self.err))  # fails if the old stop returns
        self.assertEqual(self.tries(goal), [])

    def test_a_task_whose_branch_is_gone_is_built_from_the_start(self):
        goal = self.answered_goal()
        record = gs.read_task(self.root, goal, T1)
        ctx = self.ctx([])
        self.assertTrue(goalloop._holds_branch(ctx, goal, record))
        with mock.patch.object(goalloop.gl, "_published", lambda c, g, t: True):
            self.assertFalse(goalloop._holds_branch(ctx, goal, record), "a published one is the holder of a pull request")
        from umwayi import goalgit
        gone = type("R", (), {"ok": False})()
        with mock.patch.object(goalgit, "run_git", lambda *a, **k: gone):
            self.assertFalse(goalloop._holds_branch(ctx, goal, record))

    def test_what_cannot_be_read_is_false(self):
        ctx = self.ctx([])
        for bad in (None, {}, {"state": "queued", "reason": "answered"}, {"state": "failed", "reason": "tests"}):
            with self.subTest(bad=bad):
                self.assertFalse(goalloop._holds_branch(ctx, "G-0001", bad))


if __name__ == "__main__":
    unittest.main()
