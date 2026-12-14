"""Q-0232: the start of a goal run sweeps the worktrees of stopped goals: clean ones go, changed ones stay and are named.

The supervisor runs for real in a temporary git repo, as in tests/test_q0232_stop_cleanup.py. The goal is stopped
without `goal stop`, so only the sweep can remove its worktrees.
"""

import unittest
from pathlib import Path

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goalgit as gg
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class SliceCleanupTests(StartCase):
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

    def mark_stopped(self, goal):
        gs.stop_goal(self.root, goal, "budget", when=self.when, now=int(self.clock()))

    def start(self, goal):
        """Start a goal run and return the lines it printed."""
        del self.out[:]
        self.make_env()
        gr.supervise(self.env, goal)
        return list(self.out)

    def test_a_clean_worktree_of_a_stopped_goal_is_removed_and_its_branch_stays(self):
        goal = self.reviewed()
        self.mark_stopped(goal)
        said = self.start(goal)
        self.assertFalse(self.wt(goal).exists())
        self.assertIn(self.branch(goal), rs.git(self.root, "branch", "--list"))
        self.assertIn(f"The worktree of task T-01 of goal {goal} was removed.", said)

    def test_a_changed_worktree_of_a_stopped_goal_stays_and_its_path_is_named(self):
        goal = self.reviewed()
        (self.wt(goal) / "left.txt").write_text("not committed\n", encoding="utf-8")
        self.mark_stopped(goal)
        said = self.start(goal)
        self.assertTrue((self.wt(goal) / "left.txt").exists())
        self.assertIn(f"Worktree kept: {self.real_wt(goal)}", said)

    def test_the_worktree_of_an_active_goal_is_left_alone(self):
        active = self.reviewed()
        stopped = self.approved(1)
        self.mark_stopped(stopped)
        said = self.start(stopped)
        self.assertTrue(self.wt(active).exists())
        self.assertFalse([line for line in said if "orktree" in line], said)

    def test_the_run_of_another_goal_sweeps_a_stopped_goal(self):
        stopped = self.reviewed()
        self.mark_stopped(stopped)
        other = self.approved(1)
        self.mark_stopped(other)
        self.start(other)
        self.assertFalse(self.wt(stopped).exists())

    def test_a_clean_plan_worktree_of_a_stopped_goal_is_removed(self):
        goal = self.approved(1)
        gg.make_plan(self.root, goal, gg.read_base(self.root))
        plan = Path(gg.worktree_path(gg.real_root(self.root), goal))
        self.mark_stopped(goal)
        said = self.start(goal)
        self.assertFalse(plan.exists())
        self.assertIn(f"The plan worktree of goal {goal} was removed.", said)


if __name__ == "__main__":
    unittest.main()
