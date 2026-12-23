"""G-0488: a read that can be longer than the 1 MB cap of `umwayi/goalgit.py` is cut and flagged, not an error that ends the pass.

The real Modal run (2026-12-22, 21:36:38) stopped a pass with "git gave more output than the cap". Here a worktree holds
many untracked files (as after an install in it) and a branch holds a big diff. Each is planted in a real git repo."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.goal.fakeroot import FakeGit, FakeRoot, git, needs_git  # noqa: E402
from umwayi import goalgit as gg  # noqa: E402
from umwayi import goalrun  # noqa: E402
from umwayi import goalworktree  # noqa: E402

GOAL, TASK = "G-0001", "T-01"
BRANCH = "umwayi/g-0001-t-01"


class GitCapTests(FakeRoot):
    def plant(self):
        needs_git()
        repo = FakeGit(self._tmp.name, "repo")
        git(repo.path, "branch", BRANCH, "main")
        root = str(repo.path)
        self.assertIsNone(goalworktree.ensure(root, GOAL, TASK))
        return repo, root, gg.worktree_path(gg.real_root(root), GOAL, TASK)

    def many_untracked(self, path):
        os.makedirs(path + "/node_modules/x")
        for i in range(14000):
            open(f"{path}/node_modules/x/{'f' * 60}{i}.js", "w").close()

    def test_status_of_a_tree_with_many_untracked_files_is_cut_and_not_clean(self):
        _repo, root, path = self.plant()
        self.many_untracked(path)
        r = gg.run_git("status", root, worktree=path)
        self.assertTrue(r.ok)
        self.assertTrue(r.cut)
        self.assertLessEqual(len(r.out), gg.OUTPUT_CAP)
        self.assertTrue(r.out.endswith(b"\0"), "whole entries only")
        self.assertEqual(gg.dirty(root, GOAL, TASK), "uncommitted")

    def test_the_supervisor_status_lists_the_cut_as_one_entry(self):
        _repo, root, path = self.plant()
        self.many_untracked(path)
        entries = goalrun.GIT.status(root, path)
        self.assertTrue(entries)
        self.assertEqual(entries[-1], ("??", goalrun.CUT_STATUS_ENTRY))

    def test_a_clean_tree_is_not_cut(self):
        _repo, root, path = self.plant()
        r = gg.run_git("status", root, worktree=path)
        self.assertEqual((r.ok, r.cut, r.out), (True, False, b""))

    def test_a_big_diff_is_cut_with_a_note_and_a_read_that_cannot_be_cut_names_itself(self):
        repo, root, path = self.plant()
        base = git(repo.path, "rev-parse", "main")
        Path(path, "big.txt").write_text("".join(f"line {i} {'x' * 40}\n" for i in range(40000)))
        git(Path(path), "add", "big.txt")
        git(Path(path), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-m", "big")
        r = gg.run_git("fix_diff", root, worktree=path, BASE=base)
        self.assertTrue(r.ok and r.cut)
        self.assertTrue(r.out.endswith(b"\n"))
        text = goalrun.GIT.fix_diff(root, path, base)
        self.assertTrue(text.endswith(goalrun.CUT_DIFF_LINE))
        # `changed` is not a bounded read: its error says which read it was, with no argument or path
        orig = gg.OUTPUT_CAP
        gg.OUTPUT_CAP = 3
        try:
            with self.assertRaises(gg.GitError) as ctx:
                gg.run_git("changed", root, worktree=path, BASE=base)
        finally:
            gg.OUTPUT_CAP = orig
        self.assertIn("`changed`", str(ctx.exception))
        self.assertNotIn(path, str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
