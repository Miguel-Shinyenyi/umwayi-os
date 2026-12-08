"""G-0033 T-02: `goalgit.make_fix` makes a worktree checked out at the tip of an existing task branch.

The tests use the system `git` in temporary folders (skipped when it is missing or older than 2.17), like
test_worktree.py, whose helpers they reuse.
"""

import os
import unittest
from pathlib import Path
from unittest import mock

from tests.goal.fakeroot import FakeRoot, git
from tests.goal.test_worktree import FORBIDDEN, RepoMixin, snap
from umwayi import goalgit as gg

G1, G2, G3 = "G-0001", "G-0002", "G-0003"
T1 = "T-01"
BRANCH = "umwayi/g-0001-t-01"
NOT_IN_THE_LIST = ("-b", "--force", "-f", "push", "reset", "checkout")


class FixBranchTests(RepoMixin, FakeRoot):
    def setUp(self):
        super().setUp()
        self.init_repo()

    def task_branch_ahead(self, branch=BRANCH, name="fix.txt"):
        """A task branch with one commit main lacks, then one commit on main the branch lacks. Returns the branch tip."""
        git(self.root, "checkout", "-q", "-b", branch)
        (self.root / name).write_text("task work\n", encoding="utf-8")
        git(self.root, "add", name)
        git(self.root, "commit", "-q", "-m", "task work")
        tip = git(self.root, "rev-parse", "HEAD")
        git(self.root, "checkout", "-q", "main")
        self.commit_on_main("main-only.txt")
        return tip

    # ---- check 2: HEAD is the tip of the task branch, not of main

    def test_the_new_worktree_is_on_the_task_branch_at_its_tip(self):
        tip = self.task_branch_ahead()
        main = self.main_tip()
        self.assertNotEqual(tip, main)
        before = self.owner_state()
        branches = sorted(self.branches())
        made = gg.make_fix(self.root, BRANCH)
        self.assertEqual(made.path, self.wt(G1, T1))
        self.assertEqual((made.base, made.branch), (tip, BRANCH))
        self.assertEqual(git(made.path, "rev-parse", "HEAD"), tip)
        self.assertNotEqual(git(made.path, "rev-parse", "HEAD"), main)
        self.assertEqual(git(made.path, "rev-parse", "--abbrev-ref", "HEAD"), BRANCH)
        self.assertTrue((Path(made.path) / "fix.txt").is_file())
        self.assertFalse((Path(made.path) / "main-only.txt").exists())
        self.assertEqual(sorted(self.branches()), branches, "a branch was made or removed")
        self.assertEqual(self.main_tip(), main)
        self.assertEqual(self.owner_state(), before, "the owner's working copy changed")
        self.assertEqual(stat_mode(self.wtroot), 0o700)

    def test_a_task_branch_at_the_tip_of_main_is_still_checked_out_as_the_branch(self):
        git(self.root, "branch", BRANCH)
        made = gg.make_fix(self.root, BRANCH)
        self.assertEqual(git(made.path, "rev-parse", "--abbrev-ref", "HEAD"), BRANCH)

    # ---- check 3: a missing branch is refused and no worktree is made

    def test_a_missing_task_branch_is_refused_and_makes_no_worktree(self):
        before = snap(self.root.parent)
        listing, branches = self.listing(), self.branches()
        with self.assertRaises(gg.Refused) as cm:
            gg.make_fix(self.root, BRANCH)
        self.assertEqual(cm.exception.reason, "no_branch")
        self.assertNotIn(BRANCH, str(cm.exception))
        self.assertFalse(os.path.lexists(self.wt(G1, T1)))
        self.assertFalse(os.path.exists(self.wtroot))
        self.assertEqual(self.listing(), listing)
        self.assertEqual(self.branches(), branches, "a branch was made")
        self.assertEqual(snap(self.root.parent), before)

    def test_a_remote_branch_of_the_same_name_is_not_taken_as_the_task_branch(self):
        self.add_origin()
        git(self.root, "branch", BRANCH)
        git(self.root, "push", "-q", "origin", BRANCH)
        git(self.root, "fetch", "-q", "origin")
        git(self.root, "branch", "-q", "-D", BRANCH)
        with self.assertRaises(gg.Refused) as cm:
            gg.make_fix(self.root, BRANCH)
        self.assertEqual(cm.exception.reason, "no_branch")
        self.assertNotIn(BRANCH, self.branches())
        self.assertFalse(os.path.lexists(self.wt(G1, T1)))

    # ---- check 4: a bad name is refused before any git process starts

    def test_a_name_outside_the_pattern_is_refused_before_git_starts(self):
        bad = ["main", "refs/heads/main", "umwayi/g-0001-t-1", "umwayi/g-001-t-01", "umwayi/G-0001-t-01",
               "umwayi/g-0001-T-01", "umwayi/g-0001-t-001", "umwayi/g-0001-plan", BRANCH + "\n", " " + BRANCH,
               BRANCH + " -f", "umwayi/g-0001-t-01/x", "x/umwayi/g-0001-t-01", "umwayi/g-٠٠٠١-t-01", "", None, 5,
               b"umwayi/g-0001-t-01", "--force", "-b"]
        with mock.patch.object(gg, "_spawn", side_effect=AssertionError("git started")) as spawn, \
                mock.patch.object(gg.subprocess, "Popen", side_effect=AssertionError("a process started")) as popen:
            for name in bad:
                with self.subTest(name=name):
                    with self.assertRaises(ValueError):
                        gg.make_fix(self.root, name)
        spawn.assert_not_called()
        popen.assert_not_called()
        self.assertFalse(os.path.exists(self.wtroot))

    def test_fix_ids_reads_the_goal_and_task_of_a_good_name(self):
        self.assertEqual(gg.fix_ids("umwayi/g-0007-t-02"), ("G-0007", "T-02"))
        self.assertEqual(gg.fix_ids("umwayi/g-12345-t-99"), ("G-12345", "T-99"))

    # ---- check 5: the new argument list

    def test_the_new_list_holds_no_forbidden_word(self):
        kind, words, writes = gg.FIX_COMMANDS["worktree_add_existing"]
        self.assertEqual((kind, " ".join(words), writes), ("root", "worktree add {PATH} {BRANCH}", True))
        argv = gg.argv_for("worktree_add_existing", "/tmp/x", PATH="/tmp/x-worktrees/g-0001-t-01", BRANCH=BRANCH)
        for w in NOT_IN_THE_LIST + FORBIDDEN:
            self.assertNotIn(w, argv)
        self.assertEqual(argv[:7], ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C", "/tmp/x"])
        with self.assertRaises(ValueError):
            gg.argv_for("worktree_add_existing", "/tmp/x", PATH="/tmp/x-worktrees/g-0001-t-01", BRANCH="main")

    def test_every_list_run_by_make_fix_holds_no_forbidden_word(self):
        self.task_branch_ahead()
        seen = []
        real = gg._spawn

        def spy(argv, *a, **k):
            seen.append(list(argv))
            return real(argv, *a, **k)

        with mock.patch.object(gg, "_spawn", spy):
            gg.make_fix(self.root, BRANCH)
        self.assertTrue(any(argv[7:9] == ["worktree", "add"] for argv in seen))
        for argv in seen:
            self.assertFalse(set(argv[7:]) & set(NOT_IN_THE_LIST + FORBIDDEN), argv)

    def test_the_design_list_of_eighteen_is_unchanged(self):
        self.assertEqual(len(gg.COMMANDS), 18)
        self.assertNotIn("worktree_add_existing", gg.COMMANDS)
        self.assertEqual(sorted(gg.WRITES), ["worktree_add", "worktree_add_detached", "worktree_remove"])

    # ---- check 6: the cap of eight worktrees

    def test_the_cap_of_eight_worktrees_applies(self):
        base = self.main_tip()
        for i in range(1, 9):
            gg.make(self.root, G2, f"T-{i:02d}", base)
        git(self.root, "branch", "umwayi/g-0003-t-01")
        listing = self.listing()
        with self.assertRaises(gg.Refused) as cm:
            gg.make_fix(self.root, "umwayi/g-0003-t-01")
        self.assertEqual(cm.exception.reason, "leftover")
        self.assertIn("cap", [k for k, _ in cm.exception.found])
        self.assertEqual(self.listing(), listing)
        self.assertFalse(os.path.lexists(self.wt(G3, T1)))

    def test_the_eighth_worktree_still_fits(self):
        base = self.main_tip()
        for i in range(1, 8):
            gg.make(self.root, G2, f"T-{i:02d}", base)
        git(self.root, "branch", "umwayi/g-0003-t-01")
        made = gg.make_fix(self.root, "umwayi/g-0003-t-01")
        self.assertEqual(len(gg.worktrees(self.root)), 8)
        self.assertEqual(made.path, self.wt(G3, T1))

    # ---- the other leftovers still stop it

    def test_a_branch_already_in_a_worktree_is_a_leftover(self):
        made = self.start()  # the task's own worktree, on its branch
        with self.assertRaises(gg.Refused) as cm:
            gg.make_fix(self.root, BRANCH)
        self.assertEqual(cm.exception.reason, "leftover")
        kinds = [k for k, _ in cm.exception.found]
        self.assertIn("folder", kinds)
        self.assertIn("registration", kinds)
        self.assertNotIn("task-branch", kinds)
        self.assertTrue(os.path.isdir(made.path))

    def test_a_wrong_new_worktree_is_removed_and_dirty_and_the_branch_stays(self):
        tip = self.task_branch_ahead()
        with mock.patch.object(gg, "_verify_fix", return_value=True):
            with self.assertRaises(gg.Refused) as cm:
                gg.make_fix(self.root, BRANCH)
        self.assertEqual(cm.exception.reason, "dirty")
        self.assertFalse(os.path.exists(self.wt(G1, T1)))
        self.assertEqual(self.listing(), [str(self.root)])
        self.assertEqual(git(self.root, "rev-parse", BRANCH), tip)

    def test_a_root_that_is_not_a_repo_is_config(self):
        plain = self.root.parent / "plain"
        plain.mkdir()
        with self.assertRaises(gg.Refused) as cm:
            gg.make_fix(plain, BRANCH)
        self.assertEqual(cm.exception.reason, "config")


def stat_mode(path) -> int:
    return os.lstat(path).st_mode & 0o777


if __name__ == "__main__":
    unittest.main()
