"""Muse try 7, step Opt-9, item 3: the push helpers on a default repo.

On this repository (no umwayi.json git keys) the push and fetch lists
name `origin` and `main`, the number step reads `refs/remotes/origin/main`,
and a remote that is not GitHub reads as no repo. These tests plant a
real git repo with a local `main` and compare the exact argument lists.
Standard library and umwayi only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.goal.fakeroot import FakeGit, FakeRoot, git, needs_git  # noqa: E402
from umwayi import goalpush  # noqa: E402

TIP = "a" * 40
BRANCH = "umwayi/g-0001-t-01"


def prefix():
    return ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
            "-c", "remote.origin.mirror=false", "-C"]


class PushListsTests(unittest.TestCase):
    def test_push_and_fetch_lists_are_todays(self):
        directory = "/x"
        self.assertEqual(goalpush.push_argv(directory, TIP, BRANCH),
                         [*prefix(), directory, "push", "--no-follow-tags", "--recurse-submodules=no",
                          "origin", "%s:refs/heads/%s" % (TIP, BRANCH)])
        self.assertEqual(goalpush.fetch_argv(directory),
                         [*prefix(), directory, "fetch", "--no-tags", "--recurse-submodules=no",
                          "origin", "refs/heads/main:refs/remotes/origin/main"])
        self.assertEqual(goalpush.fetch_branch_argv(directory, BRANCH),
                         [*prefix(), directory, "fetch", "--no-tags", "--recurse-submodules=no",
                          "origin", "refs/heads/%s:refs/remotes/origin/%s" % (BRANCH, BRANCH)])

    def test_bad_shapes_are_still_refused(self):
        with self.assertRaises(ValueError):
            goalpush.push_argv("/x", TIP, "other/g-0001-t-01")
        with self.assertRaises(ValueError):
            goalpush.push_argv("/x", "short", BRANCH)
        with self.assertRaises(ValueError):
            goalpush.fetch_argv("/x", remote="bad remote!")
        with self.assertRaises(ValueError):
            goalpush.fetch_branch_argv("/x", BRANCH, prefix="bot")

    def test_planted_remote_and_prefix_build_planted_lists(self):
        directory = "/x"
        planted = "bot/g-0001-t-01"
        self.assertEqual(goalpush.push_argv(directory, TIP, planted, remote="upstream", prefix="bot/"),
                         [*prefix(), directory, "push", "--no-follow-tags", "--recurse-submodules=no",
                          "upstream", "%s:refs/heads/%s" % (TIP, planted)])
        self.assertEqual(goalpush.fetch_argv(directory, remote="upstream", base="master"),
                         [*prefix(), directory, "fetch", "--no-tags", "--recurse-submodules=no",
                          "upstream", "refs/heads/master:refs/remotes/upstream/master"])


class PushRemoteTests(FakeRoot):
    def test_a_local_remote_is_no_repo_and_not_github(self):
        needs_git()
        repo = FakeGit(self._tmp.name, "repo").add_origin()
        root = str(repo.path)
        self.assertIsNone(goalpush.origin_repo(root))
        self.assertFalse(goalpush._origin_is(root, "owner/name"))
        git(repo.path, "remote", "add", "upstream", str(repo.origin))
        Path(root, "umwayi.json").write_text('{"remote": "upstream"}', encoding="utf-8")
        self.assertFalse(goalpush._origin_is(root, "owner/name"))


if __name__ == "__main__":
    unittest.main()
