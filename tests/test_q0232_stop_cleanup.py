"""Q-0232: when a goal stops, its clean worktrees are removed (branches stay) and the changed ones are kept and named.

The supervisor and `goal stop` run for real in a temporary git repo, as in tests/goal/test_worktree_cleanup.py.
"""

import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goal as gl
from umwayi import goalgit as gg
from umwayi import goalstate as gs
from umwayi import goalworktree, kill


class StopCleanupTests(StartCase):
    def reviewed(self):
        """A goal whose T-01 ended clean, with its worktree made again on the task branch."""
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        gg.make_fix(self.root, self.branch(goal))
        return goal

    def wt(self, goal):
        return Path(self.port.worktree_path(self.root, goal, "T-01"))

    def real_wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, "T-01")

    def branch(self, goal):
        return gs.read_task(self.root, goal, "T-01")["branch"]

    def branches(self):
        return rs.git(self.root, "branch", "--list")

    def stop(self, goal):
        said = []
        ctx = gl.Ctx(self.root, int(self.clock()), said.append, said.append, env_kw={"clock": self.clock})
        self.assertEqual(gl.stop(ctx, goal), 0)
        return said

    def mark_stopped(self, goal):
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))

    def set_running(self, goal):
        t = gs.read_task(self.root, goal, "T-01")
        t["state"], t["reason"] = "running", "start"
        gs.write_task(self.root, goal, "T-01", t)

    def test_a_clean_worktree_of_a_stopped_goal_is_removed_and_its_branch_stays(self):
        goal = self.reviewed()
        said = self.stop(goal)
        self.assertFalse(self.wt(goal).exists())
        self.assertIn(self.branch(goal), self.branches())
        self.assertIn("The worktree of task T-01 was removed. Its branch stays.", said)

    def test_a_changed_worktree_of_a_stopped_goal_stays_and_its_path_is_named(self):
        goal = self.reviewed()
        (self.wt(goal) / "left.txt").write_text("not committed\n", encoding="utf-8")
        said = self.stop(goal)
        self.assertTrue((self.wt(goal) / "left.txt").exists())
        self.assertIn(f"Worktree kept: {self.real_wt(goal)}", said)
        self.assertIn(self.branch(goal), self.branches())

    def test_a_worktree_whose_head_is_not_the_branch_tip_is_kept(self):
        goal = self.reviewed()
        rs.git(self.wt(goal), "checkout", "-q", "--detach", "HEAD~1")
        self.mark_stopped(goal)
        self.assertEqual(goalworktree.stop_cleanup(self.root, goal), ([], [self.real_wt(goal)]))
        self.assertTrue(self.wt(goal).exists())

    def test_the_worktree_of_a_running_goal_is_left_alone(self):
        goal = self.reviewed()
        self.assertEqual(goalworktree.stop_cleanup(self.root, goal), ([], []))
        self.assertTrue(self.wt(goal).exists())

    def test_stopping_one_goal_leaves_the_worktree_of_another_goal(self):
        running = self.reviewed()
        other = self.approved(1)
        self.stop(other)
        self.assertTrue(self.wt(running).exists())

    def test_a_task_that_is_still_running_keeps_its_worktree(self):
        goal = self.reviewed()
        self.mark_stopped(goal)
        self.set_running(goal)
        self.assertEqual(goalworktree.stop_cleanup(self.root, goal), ([], [self.real_wt(goal)]))
        self.assertTrue(self.wt(goal).exists())

    def test_a_task_that_a_supervisor_holds_keeps_its_worktree(self):
        goal = self.reviewed()
        self.mark_stopped(goal)
        with mock.patch.object(gs, "task_free", return_value=False):
            self.assertEqual(goalworktree.stop_cleanup(self.root, goal), ([], [self.real_wt(goal)]))
        self.assertTrue(self.wt(goal).exists())

    def test_with_the_kill_switch_on_nothing_is_removed(self):
        goal = self.reviewed()
        kill.turn_on(self.root, self.when)
        said = self.stop(goal)
        self.assertTrue(self.wt(goal).exists())
        self.assertIn(f"Worktree kept: {self.real_wt(goal)}", said)

    def test_a_second_stop_removes_a_worktree_that_is_clean_by_then(self):
        goal = self.reviewed()
        (self.wt(goal) / "left.txt").write_text("not committed\n", encoding="utf-8")
        self.stop(goal)
        (self.wt(goal) / "left.txt").unlink()
        self.stop(goal)
        self.assertFalse(self.wt(goal).exists())


if __name__ == "__main__":
    unittest.main()
