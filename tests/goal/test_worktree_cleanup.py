"""G-0061 T-02: a task worktree is removed once its pull request is merged or its task ended clean, without force and with
the branch kept. A tree with a change, and the worktree of a failed or stopped task, stay.

The supervisor runs for real in a temporary git repo, as in tests/goal/test_goalrun.py.
"""

import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goalgit as gg
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class CleanupCase(StartCase):
    def wt(self, goal):
        return Path(self.port.worktree_path(self.root, goal, "T-01"))

    def branches(self):
        return rs.git(self.root, "branch", "--list")

    def reviewed(self):
        """A goal whose T-01 ended clean: in review, its worktree already removed by the run."""
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        self.make_env()
        return goal

    def branch(self, goal):
        return gs.read_task(self.root, goal, "T-01")["branch"]

    def bring_back(self, goal):
        """Make the worktree again on the task branch, as a fix try does."""
        gg.make_fix(self.root, self.branch(goal))
        self.assertTrue(self.wt(goal).exists())

    def set_state(self, goal, state, reason):
        t = gs.read_task(self.root, goal, "T-01")
        t["state"], t["reason"] = state, reason
        gs.write_task(self.root, goal, "T-01", t)


class MergedTaskTests(CleanupCase):
    def test_the_worktree_of_a_merged_task_with_a_clean_tree_is_removed_and_its_branch_stays(self):
        goal = self.reviewed()
        self.bring_back(goal)
        rs.git(self.root, "merge", "-q", "--no-ff", "-m", "merge", self.branch(goal))
        self.assertEqual(gr.observe_merges(self.env, goal), ["T-01"])
        self.assertEqual(self.task_state(goal), ("merged", "observed"))
        self.assertFalse(self.wt(goal).exists())
        self.assertIn(self.branch(goal), self.branches())


class EndedCleanTests(CleanupCase):
    def test_the_worktree_of_a_task_that_ended_clean_is_removed_and_its_branch_stays(self):
        goal = self.approved(1)
        self.assertTrue(gg.start_check(self.root, goal, "T-01"))  # nothing is there before the run
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"), out)
        self.assertFalse(self.wt(goal).exists())
        self.assertNotIn(str(self.wt(goal)), rs.git(self.root, "worktree", "list", "--porcelain"))
        self.assertIn(self.branch(goal), self.branches())
        self.assertEqual(self.task_state(goal), ("in review", "checked"))

    def test_remove_after_ended_removes_a_clean_task_in_review_at_its_tip(self):
        goal = self.reviewed()
        self.bring_back(goal)
        done = gg.remove_after_ended(self.root, goal, "T-01")
        self.assertEqual((done.removed, done.why), (True, "removed"))
        self.assertFalse(self.wt(goal).exists())
        self.assertIn(self.branch(goal), self.branches())


class KeptTests(CleanupCase):
    def test_a_worktree_with_uncommitted_changes_is_kept_and_nothing_is_forced(self):
        goal = self.reviewed()
        self.bring_back(goal)
        (self.wt(goal) / "late-file.txt").write_text("changed after review\n")
        real, seen = gg._spawn, []

        def spy(argv, home=False):
            seen.append(list(argv))
            return real(argv, home)
        with mock.patch.object(gg, "_spawn", spy):
            done = gg.remove_after_ended(self.root, goal, "T-01")
            self.assertEqual(gr.cleanup_ended(self.env, goal, "T-01"), "kept")
        self.assertEqual((done.removed, done.why), (False, "not clean"))
        self.assertTrue((self.wt(goal) / "late-file.txt").exists())
        self.assertIn(self.branch(goal), self.branches())
        for argv in seen:
            self.assertNotIn("--force", argv)
            self.assertNotIn("-f", argv)
            self.assertNotEqual(argv[-3:-1], ["worktree", "remove"])  # git was never asked to remove it

    def test_a_worktree_whose_head_moved_after_review_is_kept(self):
        goal = self.reviewed()
        self.bring_back(goal)
        (self.wt(goal) / "later.txt").write_text("later work\n")
        rs.git(self.wt(goal), "add", "later.txt")
        rs.git(self.wt(goal), "commit", "-q", "-m", "later")
        done = gg.remove_after_ended(self.root, goal, "T-01")
        self.assertEqual((done.removed, done.why), (False, "not at base"))
        self.assertTrue(self.wt(goal).exists())

    def test_git_refusing_leaves_the_worktree(self):
        goal = self.reviewed()
        self.bring_back(goal)
        real = gg.run_git

        def refuse(name, *a, **k):
            if name == "worktree_remove":
                return gg.GitResult(1, b"")
            return real(name, *a, **k)
        with mock.patch.object(gg, "run_git", refuse):
            self.assertEqual(gr.cleanup_ended(self.env, goal, "T-01"), "kept")
        self.assertTrue(self.wt(goal).exists())

    def test_the_worktree_of_a_failed_or_stopped_task_is_still_kept(self):
        for state, reason in (("failed", "scope"), ("stopped", "owner"), ("needs owner", "unclear"), ("running", "start")):
            with self.subTest(state=state):
                self.setUp()
                goal = self.reviewed()
                self.bring_back(goal)
                self.set_state(goal, state, reason)
                done = gg.remove_after_ended(self.root, goal, "T-01")
                self.assertFalse(done.removed)
                self.assertEqual(gr.cleanup_ended(self.env, goal, "T-01"), "kept")
                self.assertTrue(self.wt(goal).exists())
                self.assertIn(self.branch(goal), self.branches())

    def test_a_failed_run_keeps_its_worktree(self):
        goal = self.approved(1)
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps(verdicts=("fail",))},
                   {"steps": rs.check_steps()}]
        out = self.run_task(goal, "T-01", scripts)
        self.assertEqual(out.state, "failed", out)
        self.assertTrue(self.wt(goal).exists())
        self.assertIn(self.branch(goal), self.branches())


if __name__ == "__main__":
    unittest.main()
