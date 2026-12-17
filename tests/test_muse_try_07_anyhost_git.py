"""Muse try 7, step Opt-9, item 3: the goal loop's git helpers on a default repo.

On this repository (no umwayi.json git keys) every git command the
helpers build must read byte for byte what it reads today. These tests
plant a real git repo with a local `main` (the fakes of tests/goal/)
and compare the exact argument lists, then run the real `make` and
read the branch back from git. Standard library and umwayi only.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.goal.fakeroot import FakeGit, FakeRoot, git, needs_git  # noqa: E402
from umwayi import goalgit as gg  # noqa: E402

GOAL, TASK = "G-0007", "T-02"
BRANCH = "umwayi/g-0007-t-02"


def prefix():
    return ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C"]


class DefaultCommandsTests(unittest.TestCase):
    def test_plain_command_words_are_todays(self):
        directory = "/x"
        self.assertEqual(gg.argv_for("has_main", directory),
                         [*prefix(), directory, "rev-parse", "--verify", "--quiet", "refs/heads/main"])
        self.assertEqual(gg.argv_for("behind_origin", directory),
                         [*prefix(), directory, "rev-list", "--count",
                          "refs/heads/main..refs/remotes/origin/main"])
        self.assertEqual(gg.argv_for("origin_main_tip", directory),
                         [*prefix(), directory, "rev-parse", "--verify", "refs/remotes/origin/main"])
        self.assertEqual(gg.argv_for("fork_point", directory, BRANCH=BRANCH),
                         [*prefix(), directory, "merge-base", "refs/heads/main",
                          "refs/heads/" + BRANCH])

    def test_task_branch_and_fix_ids_are_todays(self):
        self.assertEqual(gg.task_branch(GOAL, TASK), BRANCH)
        self.assertEqual(gg.fix_ids(BRANCH), (GOAL, TASK))
        self.assertEqual(gg.task_branch(GOAL, TASK, "bot/"), "bot/g-0007-t-02")
        self.assertEqual(gg.fix_ids("bot/g-0007-t-02", "bot/"), (GOAL, TASK))
        for bad in ("bot", "-bot/", "a..b/"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    gg.task_branch(GOAL, TASK, bad)
                with self.assertRaises(ValueError):
                    gg.fix_ids("bot/g-0007-t-02", bad)

    def test_branch_name_validation_still_refuses(self):
        with self.assertRaises(ValueError):
            gg.fix_ids("other/g-0007-t-02")
        with self.assertRaises(ValueError):
            gg.argv_for("branch_exists", "/x", BRANCH="other/g-0007-t-02")
        self.assertIsNone(gg.fork_point("/nonexistent-root", "other/g-0007-t-02"))


class RealRepoTests(FakeRoot):
    def test_make_reads_and_writes_todays_branch(self):
        needs_git()
        repo = FakeGit(self._tmp.name, "repo")
        root = str(repo.path)
        base = gg.read_base(root)
        self.assertEqual(base, git(repo.path, "rev-parse", "refs/heads/main"))
        self.assertTrue(gg.has_main(root))
        made = gg.make(root, GOAL, TASK, base)
        self.assertEqual(made.branch, BRANCH)
        self.assertEqual(made.base, base)
        self.assertEqual(git(Path(made.path), "rev-parse", "--abbrev-ref", "HEAD"), BRANCH)
        self.assertEqual(git(Path(made.path), "rev-parse", "HEAD"), base)
        self.assertNotIn("bot/", " ".join(gg.argv_for("worktree_add", root, BRANCH=BRANCH, PATH=made.path,
                                                        BASE=base)))

    def test_stale_tracks_origin_main(self):
        needs_git()
        repo = FakeGit(self._tmp.name, "repo").add_origin()
        root = str(repo.path)
        self.assertFalse(gg.stale(root))
        repo.origin_ahead()
        self.assertTrue(gg.stale(root))
        self.assertEqual(gg.origin_main_tip(root), git(repo.path, "rev-parse", "refs/remotes/origin/main"))

    def test_make_fix_checks_out_the_existing_branch(self):
        needs_git()
        repo = FakeGit(self._tmp.name, "repo")
        root = str(repo.path)
        git(repo.path, "branch", BRANCH, "main")
        made = gg.make_fix(root, BRANCH)
        self.assertEqual((made.branch, made.base), (BRANCH, gg.read_base(root)))
        self.assertTrue(gg.remove_after_ended(root, GOAL, TASK) is not None)


if __name__ == "__main__":
    unittest.main()
