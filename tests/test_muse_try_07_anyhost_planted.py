"""Muse try 7, step Opt-9, item 3: the helpers on a planted any-host repo.

A project on `master`, with a remote called `upstream` and a task
branch prefix of `bot/`, must build only its own names: a task
worktree branches from `upstream/master` with the branch name
`bot/g-0001-t-01`, never `main` or `origin`. Standard library and
umwayi only.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.goal.fakeroot import git, needs_git  # noqa: E402
from umwayi import anyproject  # noqa: E402
from umwayi import goalgit as gg  # noqa: E402
from umwayi import goalpr  # noqa: E402
from umwayi import goalpush  # noqa: E402
from umwayi import goalworktree  # noqa: E402

GOAL, TASK = "G-0001", "T-01"
BRANCH = "bot/g-0001-t-01"
KEYS = {"default_branch": "master", "remote": "upstream", "branch_prefix": "bot/"}


def planted(tmp: str) -> str:
    """A git repo on `master` with an `upstream` remote and the any-host keys. Returns the root."""
    from tests.goal.fakeroot import FakeGit
    repo = FakeGit(tmp, "repo")
    git(repo.path, "branch", "-m", "main", "master")
    origin = Path(tmp) / "repo-upstream"
    shutil.copytree(repo.path, origin)
    git(repo.path, "remote", "add", "upstream", str(origin))
    git(repo.path, "fetch", "-q", "upstream")
    (repo.path / "umwayi.json").write_text(json.dumps(KEYS), encoding="utf-8")
    return str(repo.path)


def words_of(argv: list) -> list:
    return [w for w in argv if isinstance(w, str)]


class PlantedTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        needs_git()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = planted(self._tmp.name)
        self.tip = git(self.root, "rev-parse", "refs/heads/master")

    def test_readers_name_the_planted_setup(self):
        self.assertEqual(anyproject.default_branch(self.root), "master")
        self.assertEqual(anyproject.remote(self.root), "upstream")
        self.assertEqual(anyproject.branch_prefix(self.root), "bot/")

    def test_make_branches_from_upstream_master(self):
        made = gg.make(self.root, GOAL, TASK, self.tip)
        self.assertEqual(made.branch, BRANCH)
        here = Path(made.path)
        self.assertEqual(git(here, "rev-parse", "--abbrev-ref", "HEAD"), BRANCH)
        self.assertEqual(git(here, "rev-parse", "HEAD"), self.tip)
        argv = gg.argv_for("worktree_add", self.root, _root=self.root, BRANCH=BRANCH,
                           PATH=made.path, BASE=self.tip)
        self.assertIn("-b", argv)
        self.assertIn(BRANCH, argv)
        flat = " ".join(words_of(argv))
        self.assertNotIn("origin/main", flat)
        self.assertNotIn("refs/heads/main", flat)
        self.assertNotIn("umwayi/", flat)
        for word in words_of(argv):
            self.assertNotIn(word, ("main", "origin"))

    def test_reads_track_master_and_upstream(self):
        self.assertTrue(gg.has_main(self.root))
        self.assertEqual(gg.read_base(self.root), self.tip)
        self.assertFalse(gg.stale(self.root))
        self.assertEqual(gg.origin_main_tip(self.root), git(self.root, "rev-parse", "refs/remotes/upstream/master"))
        argv = gg.argv_for("behind_origin", self.root, _root=self.root)
        self.assertIn("refs/heads/master..refs/remotes/upstream/master", " ".join(words_of(argv)))

    def test_push_fetch_and_create_name_the_planted_line(self):
        remote = anyproject.remote(self.root)
        base = anyproject.default_branch(self.root)
        prefix = anyproject.branch_prefix(self.root)
        fetch = goalpush.fetch_argv(self.root, remote=remote, base=base)
        self.assertIn("upstream", fetch)
        self.assertIn("refs/heads/master:refs/remotes/upstream/master", fetch)
        push = goalpush.push_argv(self.root, "a" * 40, BRANCH, remote=remote, prefix=prefix)
        self.assertIn("upstream", push)
        self.assertTrue(push[-1].endswith(":refs/heads/" + BRANCH))
        made = goalpr.create_argv("/usr/bin/gh", "o/r", BRANCH, "t", "/tmp/b", base, prefix)
        self.assertEqual(made[made.index("--base") + 1], "master")
        self.assertEqual(made[made.index("--head") + 1], BRANCH)
        self.assertNotIn("main", words_of(made))
        for argv in (fetch, push, made):
            flat = " ".join(words_of(argv))
            self.assertNotIn("origin/main", flat)
            self.assertNotIn("refs/heads/main", flat)

    def test_quick_base_is_the_planted_line(self):
        made = gg.make(self.root, GOAL, TASK, self.tip)
        try:
            self.assertEqual(goalpush._quick_base(made.path), "upstream/master")
        finally:
            self.assertTrue(goalworktree.remove(self.root, GOAL, TASK))

    def test_ensure_and_remove_use_the_planted_branch(self):
        git(self.root, "branch", BRANCH, "master")
        path = gg.worktree_path(gg.real_root(self.root), GOAL, TASK)
        self.assertIsNone(goalworktree.ensure(self.root, GOAL, TASK))
        self.assertEqual(git(Path(path), "rev-parse", "--abbrev-ref", "HEAD"), BRANCH)
        self.assertTrue(goalworktree.remove(self.root, GOAL, TASK))
        self.assertFalse(os.path.lexists(path))


if __name__ == "__main__":
    unittest.main()
