"""G-0088 T-01: `umwayi goal publish` writes the pull request number for a task in review that has no worktree: it makes the
worktree again on the task branch, runs the number tool in it, pushes, and removes the worktree it made. `origin` is a local bare
repo, GitHub and the number tool are doubles, and nothing here uses the network. The set up is the one of
tests/test_goalpublish_number.py."""
import os
import shutil
import unittest
from unittest import mock

from umwayi import goalgit as gg, goalpr, goalpush
from tests.test_goalpublish_number import Number
from tests.test_goalpush import BRANCH, REF


class Gone(Number):
    def gone(self):
        """A task that is published once and whose worktree is then removed. Returns the tip on origin."""
        first = self.pushed()
        self.git(self.root, "worktree", "remove", self.worktree)
        return first

    def spy_run_git(self, refuse_add=False):
        """Record the name and parameters of every command of goalgit; with `refuse_add`, git refuses the worktree add."""
        seen, real = [], gg.run_git

        def run_git(name, root, *args, **kw):
            seen.append((name, kw))
            if refuse_add and name == "worktree_add_existing":
                return gg.GitResult(128, b"")
            return real(name, root, *args, **kw)
        patcher = mock.patch.object(gg, "run_git", run_git)
        patcher.start()
        self.addCleanup(patcher.stop)
        return seen

    def registered(self):
        return [r["worktree"] for r in gg.listed(self.root)]

    def untouched(self, first):
        self.assertEqual(self.remote_tip(), first)
        self.assertEqual(self.git(self.root, "rev-parse", REF), first)
        self.assertEqual(self.calls, [])


class MadeAgainTests(Gone):
    def test_the_number_is_committed_on_the_task_branch_and_pushed_as_a_fast_forward(self):
        first = self.gone()
        self.order.clear()
        self.assertEqual(self.number(), "numbered")
        new = self.git(self.root, "rev-parse", REF)
        self.assertEqual(self.git(self.root, "rev-parse", new + "^"), first)
        self.assertEqual(self.remote_tip(), new)
        self.assertEqual(self.git(self.root, "show", f"{new}:docs-parts/status-log/G-0002-T-01.md"), "pr: 7")
        self.assertEqual(self.order, ["push"])

    def test_it_is_made_by_the_worktree_add_of_publish_with_no_force_and_the_tool_runs_in_it(self):
        self.gone()
        seen = self.spy_run_git()
        argvs, real = [], gg._spawn

        def spawn(argv, *args, **kw):
            argvs.append(list(argv))
            return real(argv, *args, **kw)
        with mock.patch.object(gg, "_spawn", spawn):
            self.assertEqual(self.number(), "numbered")
        self.assertEqual([kw for name, kw in seen if name == "worktree_add_existing"],
                         [{"PATH": self.worktree, "BRANCH": BRANCH}])
        [add] = [a for a in argvs if "worktree" in a and "add" in a]
        self.assertEqual(add[-4:], ["worktree", "add", self.worktree, BRANCH])
        self.assertEqual([w for a in argvs for w in a if w in ("--force", "-f", "prune")], [])
        self.assertEqual([c[0] for c in self.calls], [self.worktree])

    def test_goal_publish_does_it_after_the_pull_request_opens(self):
        self.in_review()
        self.git(self.root, "worktree", "remove", self.worktree)
        with mock.patch.object(goalpr, "open_draft", lambda *a, **k: (goalpr.OPENED, 9)):
            code, out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertIn("Wrote the number 9 into the status part", out)
        self.assertEqual(self.remote_tip(), self.git(self.root, "rev-parse", REF))
        self.assertFalse(os.path.lexists(self.worktree))


class RemovedTests(Gone):
    def test_a_worktree_the_step_made_is_removed_after_the_push_and_the_branch_is_kept(self):
        self.gone()
        there = []
        real = goalpush._git

        def git(argv, **kw):
            if "push" in argv:
                there.append(os.path.isdir(self.worktree))
            return real(argv, **kw)
        with mock.patch.object(goalpush, "_git", git):
            self.assertEqual(self.number(), "numbered")
        self.assertEqual(there, [True])
        self.assertFalse(os.path.lexists(self.worktree))
        self.assertNotIn(self.worktree, self.registered())
        self.assertEqual(self.git(self.root, "rev-parse", REF), self.remote_tip())

    def test_a_worktree_that_was_there_is_not_removed(self):
        self.pushed()
        self.assertEqual(self.number(), "numbered")
        self.assertTrue(os.path.isdir(self.worktree))
        self.assertIn(self.worktree, self.registered())

    def test_a_made_worktree_with_nothing_to_do_is_removed(self):
        first = self.gone()
        self.writes = False
        self.assertEqual(self.number(), "nothing")
        self.assertFalse(os.path.lexists(self.worktree))
        self.assertEqual(self.remote_tip(), first)

    def test_a_made_worktree_the_tool_left_dirty_stays(self):
        first = self.gone()
        self.code = 1
        self.assertEqual(self.number(), "tool_failed")
        self.assertTrue(os.path.isdir(self.worktree))
        self.assertEqual(self.remote_tip(), first)


class LeftUnchangedTests(Gone):
    def publish_with_number(self, before):
        """Publish with a pull request that opens; `before` runs between the opening and the number step."""
        def open_draft(*args, **kw):
            before()
            return goalpr.OPENED, 9
        self.in_review()
        with mock.patch.object(goalpr, "open_draft", open_draft):
            return self.publish()

    def test_a_dirty_tree_is_left_as_it_is_and_publish_says_why(self):
        stray = os.path.join(self.worktree, "stray.txt")

        def dirty():
            with open(stray, "w", encoding="utf-8") as f:
                f.write("mine\n")
        code, _out, err = self.publish_with_number(dirty)
        self.assertEqual(code, 0, err)
        self.assertIn("(dirty: the task's worktree has a change)", err)
        self.assertTrue(os.path.exists(stray))
        self.assertEqual(self.order, ["push"])  # only the push of the task branch itself
        self.untouched(self.tip)

    def test_a_branch_without_the_reviewed_tip_is_left_as_it_is_and_publish_says_why(self):
        moved = []

        def move():
            self.git(self.root, "worktree", "remove", self.worktree)
            sha = self.git(self.root, "commit-tree", "HEAD^{tree}", "-p", self.tip + "^", "-m", "another history")
            self.git(self.root, "update-ref", REF, sha)
            moved.append(sha)
        code, _out, err = self.publish_with_number(move)
        self.assertEqual(code, 0, err)
        self.assertIn("(moved: the task branch no longer holds the expected commits)", err)
        self.assertEqual(self.git(self.root, "rev-parse", REF), moved[0])
        self.assertEqual(self.remote_tip(), self.tip)
        self.assertEqual(self.order, ["push"])
        self.assertEqual(self.calls, [])
        self.assertFalse(os.path.lexists(self.worktree))


class RefusedTests(Gone):
    def nothing_made(self, first):
        self.assertFalse(os.path.lexists(self.worktree))
        self.assertNotIn(self.worktree, self.registered())
        self.untouched(first)

    def test_the_kill_switch_makes_commits_and_pushes_nothing(self):
        first = self.gone()
        seen = self.spy_run_git()
        with mock.patch.object(goalpush.kill, "stopped", lambda state: True):
            self.assertEqual(self.number(), "kill")
        self.assertNotIn("worktree_add_existing", [name for name, _ in seen])
        self.nothing_made(first)

    def test_a_refused_worktree_add_commits_and_pushes_nothing(self):
        first = self.gone()
        self.spy_run_git(refuse_add=True)
        self.assertEqual(self.number(), "worktree")
        self.nothing_made(first)

    def test_a_folder_deleted_by_hand_is_not_pruned_or_forced(self):
        first = self.pushed()
        shutil.rmtree(self.worktree)
        self.assertEqual(self.number(), "worktree")
        self.assertFalse(os.path.lexists(self.worktree))
        self.untouched(first)

    def test_publish_says_why_for_the_kill_switch_and_a_refused_add(self):
        for word, why in (("kill", "the kill switch is on or cannot be read"),
                          ("worktree", "the task's worktree could not be made or used")):
            with self.subTest(word=word):
                self.setUp()
                self.in_review()
                self.git(self.root, "worktree", "remove", self.worktree)

                def open_draft(*args, **kw):
                    if word == "kill":
                        patcher = mock.patch.object(goalpush.kill, "stopped", lambda state: True)
                    else:
                        real = gg.run_git
                        patcher = mock.patch.object(gg, "run_git", lambda name, root, *a, **k: gg.GitResult(128, b"")
                                                    if name == "worktree_add_existing" else real(name, root, *a, **k))
                    patcher.start()
                    self.addCleanup(patcher.stop)
                    return goalpr.OPENED, 9
                with mock.patch.object(goalpr, "open_draft", open_draft):
                    code, _out, err = self.publish()
                self.assertEqual(code, 0, err)
                self.assertIn(f"({word}: {why})", err)
                self.nothing_made(self.tip)
                mock.patch.stopall()


if __name__ == "__main__":
    unittest.main()
