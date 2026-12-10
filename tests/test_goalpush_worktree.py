"""G-0069 T-01: `umwayi goal publish` makes the task's worktree again with `git worktree add` on the recorded task branch
when its folder is gone. `origin` is a local bare repo and the merge tool is a double, so nothing here uses the network.
The set up is the one of tests/test_goalpublish_behind.py."""
import os
import shutil
import unittest
from unittest import mock

from umwayi import goalgit as gg, goalpush, goalworktree, kill
from tests.test_goalpublish_behind import Behind
from tests.test_goalpush import BRANCH, GOAL, REF, TASK, WHEN


class Worktree(Behind):
    def setUp(self):
        super().setUp()
        self.adds = []
        real = gg._spawn

        def spy(argv, **kw):
            words = list(argv)
            if "worktree" in words and "add" in words:
                self.adds.append(words)
            return real(argv, **kw)
        patcher = mock.patch.object(gg, "_spawn", spy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def delete_worktree(self):
        """The folder is deleted and git forgets it, as after `rm -rf` and `git worktree prune`."""
        shutil.rmtree(self.worktree)
        self.git(self.root, "worktree", "prune")
        self.assertFalse(os.path.lexists(self.worktree))


class MissingWorktreeTests(Worktree):
    def test_a_deleted_worktree_is_made_again_on_the_recorded_branch_and_publish_goes_on(self):
        main = self.origin_ahead()
        self.in_review()
        self.delete_worktree()
        self.tool(0, merge=True)
        code, out, err = self.publish()
        self.assertEqual(code, 0, err)
        [argv] = self.adds
        self.assertEqual(argv[-3:], ["add", self.worktree, BRANCH])
        self.assertNotIn("-b", argv)
        self.assertNotIn("--force", argv)
        self.assertNotIn("-f", argv)
        self.assertEqual(self.order, ["merge", "push"])
        [(where, _env)] = self.seen
        self.assertEqual(os.path.realpath(where), os.path.realpath(self.worktree))
        merged = self.git(self.root, "rev-parse", REF)
        self.assertEqual(self.remote_tip(), merged)
        self.git(self.root, "merge-base", "--is-ancestor", main, merged)
        self.assertIn("pushed branch", out)

    def test_the_worktree_root_is_made_too_when_it_is_gone(self):
        self.origin_ahead()
        self.in_review()
        self.delete_worktree()
        os.rmdir(gg.worktree_root_of(gg.real_root(self.root)))
        self.tool(0, merge=True)
        self.assertEqual(self.publish()[0], 0)
        self.assertEqual(len(self.adds), 1)
        self.assertTrue(os.path.isdir(self.worktree))

    def test_a_recreated_tree_that_is_not_at_the_reviewed_tip_is_refused_with_worktree(self):
        self.origin_ahead()
        self.in_review()
        self.delete_worktree()
        self.tool(0, merge=True)
        real = gg.make_fix

        def moved(root, branch):
            made = real(root, branch)
            self.git(made.path, "commit", "--quiet", "--allow-empty", "-m", "off the reviewed tip")
            return made
        with mock.patch.object(gg, "make_fix", moved):
            code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertIn("(worktree)", err)
        self.assertEqual(len(self.adds), 1)
        self.assertEqual(self.seen, [])
        self.assertEqual(self.order, [])
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.prs, [])

    def test_a_refused_add_is_refused_with_worktree(self):
        self.origin_ahead()
        self.in_review()
        self.delete_worktree()
        self.tool(0, merge=True)
        with mock.patch.object(gg, "make_fix", side_effect=gg.Refused("config")):
            code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertIn("(worktree)", err)
        self.assertEqual(self.refs(), "")

    def test_a_deleted_folder_that_git_still_lists_is_refused_with_worktree(self):
        # umwayi never prunes: git's stale record of the folder stops the add, and the owner clears it (a known limit)
        self.origin_ahead()
        self.in_review()
        shutil.rmtree(self.worktree)
        self.tool(0, merge=True)
        code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertIn("(worktree)", err)
        self.assertEqual(self.refs(), "")

    def test_a_folder_that_is_not_a_worktree_is_left_alone_and_refused(self):
        self.origin_ahead()
        self.in_review()
        self.git(self.root, "worktree", "remove", self.worktree)
        os.mkdir(self.worktree)
        self.tool(0, merge=True)
        code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertIn("(worktree)", err)
        self.assertEqual(self.adds, [])
        self.assertEqual(self.refs(), "")


class ExistingWorktreeTests(Worktree):
    def test_a_clean_worktree_is_left_alone_and_no_worktree_add_runs(self):
        self.origin_ahead()
        self.in_review()
        self.tool(0, merge=True)
        before = self.git(self.worktree, "rev-parse", "HEAD")
        code, _out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.adds, [])
        self.assertTrue(os.path.isdir(self.worktree))
        self.assertEqual(self.order, ["merge", "push"])
        self.assertNotEqual(before, "")

    def test_a_branch_that_holds_origin_main_needs_no_worktree_and_no_add_runs(self):
        self.git(self.root, "update-ref", "refs/remotes/origin/main", self.tip)
        self.in_review()
        self.delete_worktree()
        code, _out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.adds, [])


class KillSwitchTests(Worktree):
    def test_no_worktree_add_runs_when_the_kill_switch_is_on(self):
        self.origin_ahead()
        self.in_review()
        self.delete_worktree()
        self.tool(0, merge=True)
        kill.turn_on(self.root, WHEN)
        code, _out, err = self.publish()
        self.assertEqual(code, 3)
        self.assertEqual(self.adds, [])
        self.assertFalse(os.path.lexists(self.worktree))
        self.assertEqual(self.refs(), "")

    def test_ensure_alone_makes_nothing_when_the_switch_is_on(self):
        self.delete_worktree()
        kill.turn_on(self.root, WHEN)
        self.assertEqual(goalworktree.ensure(self.root, GOAL, TASK), "kill")
        self.assertEqual(self.adds, [])
        self.assertFalse(os.path.lexists(self.worktree))

    def test_ensure_alone_makes_the_worktree_when_the_switch_is_off(self):
        self.delete_worktree()
        self.assertIsNone(goalworktree.ensure(self.root, GOAL, TASK))
        self.assertEqual(len(self.adds), 1)
        self.assertTrue(os.path.isdir(self.worktree))

    def test_ensure_refuses_a_bad_id(self):
        self.assertEqual(goalworktree.ensure(self.root, "x", TASK), "worktree")
        self.assertEqual(self.adds, [])


class HookTests(Worktree):
    def test_goalpush_uses_goalworktree(self):
        self.assertIs(goalpush.goalworktree, goalworktree)


if __name__ == "__main__":
    unittest.main()
