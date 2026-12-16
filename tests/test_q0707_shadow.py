"""Q-0707 shadow: a head is red only when the newest run per workflow failed.

A failure followed by a passed rerun of the same workflow reads as not red, so the
main merge step leaves a mergeable pull request alone. A newest failed run of any
workflow still reads as red.
"""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import goalci, goalloop  # noqa: E402

HEAD = "c" * 40


def ctx():
    return types.SimpleNamespace(root="/nonexistent", now=1700000000, when="2026-12-15")


def run(name, conclusion, dbid, status="completed", attempt=1):
    return {"workflowName": name, "conclusion": conclusion, "databaseId": dbid,
            "attempt": attempt, "status": status, "headSha": HEAD}


def stuck(runs):
    from umwayi import goalgit as gg

    with mock.patch.object(gg, "branch_behind_origin", return_value=True), \
            mock.patch.object(goalci, "_events", return_value=[]), \
            mock.patch("shutil.which", return_value="/fake/gh"), \
            mock.patch.object(goalci, "read_runs", return_value=runs):
        return goalloop._behind_and_stuck(ctx(), "G-0001", "T-01", 7,
                                          "umwayi/g-0001-t-01", HEAD, "owner/project")


class ShadowRedTests(unittest.TestCase):
    def test_failure_then_passed_rerun_same_workflow_is_not_red(self):
        runs = [run("ci", "failure", 10), run("ci", "success", 11)]
        self.assertFalse(stuck(runs))

    def test_newest_first_order_still_not_red(self):
        runs = [run("ci", "success", 11), run("ci", "failure", 10)]
        self.assertFalse(stuck(runs))

    def test_newest_failed_run_of_one_workflow_is_red(self):
        runs = [run("lint", "success", 12), run("ci", "failure", 11)]
        self.assertTrue(stuck(runs))

    def test_single_failure_is_red(self):
        self.assertTrue(stuck([run("ci", "failure", 10)]))

    def test_older_pass_then_newer_failure_is_red(self):
        runs = [run("ci", "success", 10), run("ci", "failure", 11)]
        self.assertTrue(stuck(runs))

    def test_skipped_newest_leaves_older_failure_red(self):
        runs = [run("ci", "failure", 10), run("ci", "skipped", 11)]
        self.assertTrue(stuck(runs))

    def test_helper_keeps_newest_per_workflow(self):
        runs = [run("ci", "failure", 10), run("ci", "success", 11),
                run("lint", "failure", 12)]
        newest = {r["workflowName"]: r for r in goalci.newest_per_workflow(runs)}
        self.assertEqual(newest["ci"]["conclusion"], "success")
        self.assertEqual(newest["lint"]["conclusion"], "failure")


if __name__ == "__main__":
    unittest.main()
