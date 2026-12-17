"""Muse try 7, step Opt-9, item 3: the pull request helpers on a default repo.

On this repository (no umwayi.json git keys) the draft opens against
`main`, the head must be an `umwayi/` branch, and the record names that
branch. These tests compare the exact argument lists and the parsed
head names. Standard library and umwayi only.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import goalpr  # noqa: E402

GH = "/usr/bin/gh"
REPO_SLUG = "o/r"
BRANCH = "umwayi/g-0001-t-01"


class PrListsTests(unittest.TestCase):
    def test_create_list_is_todays(self):
        self.assertEqual(goalpr.create_argv(GH, REPO_SLUG, BRANCH, "t", "/tmp/b"),
                         [GH, "pr", "create", "--draft", "--repo", REPO_SLUG, "--base", "main",
                          "--head", BRANCH, "--title", "t", "--body-file", "/tmp/b"])
        self.assertEqual(goalpr.merged_argv(GH, REPO_SLUG, BRANCH),
                         [GH, "pr", "list", "--repo", REPO_SLUG, "--state", "merged",
                          "--head", BRANCH, "--json", "number,headRefName,mergeCommit", "--limit", "5"])
        self.assertEqual(goalpr.branch_open_argv(GH, REPO_SLUG, BRANCH),
                         [GH, "pr", "list", "--repo", REPO_SLUG, "--state", "open",
                          "--head", BRANCH, "--json", "number,headRefName,isCrossRepository", "--limit", "5"])

    def test_create_list_with_a_base_and_a_prefix(self):
        planted = "bot/g-0001-t-01"
        self.assertEqual(goalpr.create_argv(GH, REPO_SLUG, planted, "t", "/tmp/b", "master", "bot/"),
                         [GH, "pr", "create", "--draft", "--repo", REPO_SLUG, "--base", "master",
                          "--head", planted, "--title", "t", "--body-file", "/tmp/b"])
        with self.assertRaises(ValueError):
            goalpr.create_argv(GH, REPO_SLUG, "master", "t", "/tmp/b", "master", "bot/")
        with self.assertRaises(ValueError):
            goalpr.create_argv(GH, REPO_SLUG, BRANCH, "t", "/tmp/b", "master", "bot/")

    def test_head_names_are_read(self):
        self.assertEqual(goalpr.goal_of_head("umwayi/g-0179-t-02"), "G-0179")
        self.assertEqual(goalpr.goal_of_head("umwayi/g-0179"), "G-0179")
        self.assertEqual(goalpr.task_of_head("umwayi/g-0179-t-02"), "T-02")
        self.assertIsNone(goalpr.task_of_head("umwayi/g-0179"))
        self.assertIsNone(goalpr.goal_of_head("other/g-0179-t-02"))
        self.assertEqual(goalpr.goal_of_head("bot/g-0179-t-02", "bot/"), "G-0179")
        self.assertTrue(goalpr._outside("someone/else"))
        self.assertTrue(goalpr._outside("bot/g-0001-t-01"))
        self.assertFalse(goalpr._outside(BRANCH))
        self.assertFalse(goalpr._outside("bot/g-0001-t-01", "bot/"))

    def test_record_line_names_todays_branch(self):
        packet = {"goal": "Do the thing.", "checks": ["The thing is done."], "budget_uu": 10}
        task = {"packet": packet, "tip": "b" * 40, "spent_uu": 1}
        goal = {"builder": "b", "tester": "t", "guide": "g"}
        _title, body = goalpr.pr_text("G-0007", "T-01", task, goal, ((1, "pass"),), 2)
        self.assertIn("- Branch `umwayi/g-0007-t-01`, reviewed tip `bbbbbbbbbbbb`, 2 files changed.", body)
        _title, planted = goalpr.pr_text("G-0007", "T-01", task, goal, ((1, "pass"),), 2,
                                         branch="bot/g-0007-t-01")
        self.assertIn("- Branch `bot/g-0007-t-01`, reviewed tip `bbbbbbbbbbbb`, 2 files changed.", planted)


if __name__ == "__main__":
    unittest.main()
