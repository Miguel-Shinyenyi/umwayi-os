"""Muse try 7, step Opt-9, item 3: the worktree helper on a default repo.

On this repository (no umwayi.json git keys) `ensure` remakes the
missing worktree of a task on its `umwayi/` branch, and `remove` takes
it away again. These tests plant a real git repo with a local `main`
and compare the branch git reports. Standard library and umwayi only.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.goal.fakeroot import FakeGit, FakeRoot, git, needs_git  # noqa: E402
from umwayi import goalgit as gg  # noqa: E402
from umwayi import goalworktree  # noqa: E402

GOAL, TASK = "G-0001", "T-01"
BRANCH = "umwayi/g-0001-t-01"


class WorktreeDefaultsTests(FakeRoot):
    def plant(self):
        needs_git()
        repo = FakeGit(self._tmp.name, "repo")
        return repo, str(repo.path)

    def test_ensure_remakes_the_missing_worktree_on_todays_branch(self):
        repo, root = self.plant()
        git(repo.path, "branch", BRANCH, "main")
        path = gg.worktree_path(gg.real_root(root), GOAL, TASK)
        self.assertIsNone(goalworktree.ensure(root, GOAL, TASK))
        self.assertEqual(git(Path(path), "rev-parse", "--abbrev-ref", "HEAD"), BRANCH)
        self.assertTrue(goalworktree.remove(root, GOAL, TASK))
        self.assertFalse(os.path.lexists(path))

    def test_ensure_leaves_a_folder_that_is_there(self):
        repo, root = self.plant()
        git(repo.path, "branch", BRANCH, "main")
        path = gg.worktree_path(gg.real_root(root), GOAL, TASK)
        self.assertIsNone(goalworktree.ensure(root, GOAL, TASK))
        self.assertIsNone(goalworktree.ensure(root, GOAL, TASK))
        self.assertTrue(os.path.isdir(path))


if __name__ == "__main__":
    unittest.main()
