"""G-0682d: one pull request per goal by default for a project with a main goal, and the red main watch. Fakes only."""
import json
import tempfile
import unittest
from pathlib import Path

from umwayi.errors import UmwayiError
from umwayi import goalcombine, mainwatch, taskqueue

SHAS = ["%040x" % i for i in range(1, 7)]  # newest first: SHAS[0] is the head


def commits_answer(msgs):
    return json.dumps([{"sha": s, "commit": {"message": m}} for s, m in zip(SHAS, msgs)]).encode()


def run(name, conclusion, status="completed"):
    return {"databaseId": 1, "headSha": "x", "status": status, "conclusion": conclusion, "attempt": 1, "workflowName": name}


class DefaultTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.addCleanup(self.d.cleanup)

    def test_plain_root_stays_per_task(self):
        self.assertFalse(goalcombine.pr_per_goal(self.root))

    def test_main_goal_makes_goal_prs_the_default(self):
        (self.root / "main-goal.md").write_text("# Main goal\n")
        self.assertTrue(goalcombine.pr_per_goal(self.root))
        self.assertTrue(goalcombine.want_combined(2, self.root))
        self.assertFalse(goalcombine.want_combined(1, self.root))

    def test_explicit_false_stays_false(self):
        (self.root / "main-goal.md").write_text("# Main goal\n")
        (self.root / "autonomy.yaml").write_text("pr_per_goal: false  # mine\n")
        self.assertFalse(goalcombine.pr_per_goal(self.root))

    def test_explicit_true_without_main_goal(self):
        (self.root / "autonomy.yaml").write_text("pr_per_goal: true\n")
        self.assertTrue(goalcombine.pr_per_goal(self.root))

    def test_a_file_without_the_key_takes_the_default(self):
        (self.root / "main-goal.md").write_text("x\n")
        (self.root / "autonomy.yaml").write_text("# pr_per_goal: false\nother: 1\n")
        self.assertTrue(goalcombine.pr_per_goal(self.root))


class WatchTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.addCleanup(self.d.cleanup)
        self.said = []
        self.msgs = ["Merge pull request #9 from x/y\n\nG-0700: c", "Merge pull request #8 from x/y\n\nG-0699: b",
                     "Merge pull request #7 from x/y\n\nG-0698: a", "Merge pull request #6 from x/y", "m5", "m4"]

    def go(self, table):
        runs = lambda gh, repo, sha: table.get(sha)  # noqa: E731
        return mainwatch.watch(self.root, "o/r", "/usr/bin/gh", "2026-12-25", say=self.said.append,
                               ask=lambda argv: commits_answer(self.msgs), runs=runs)

    def rows(self):
        try:
            return taskqueue.list_rows(self.root, "open", "task")
        except UmwayiError:  # no queue.md yet: nothing was queued
            return []

    def test_green_head_queues_nothing(self):
        self.assertEqual(self.go({SHAS[0]: [run("ci", "success")]}), "green")
        self.assertEqual(self.said, [])
        self.assertEqual(self.rows(), [])

    def test_red_is_waited_once_then_the_first_red_commit_is_queued(self):
        table = {SHAS[0]: [run("ci", "failure")], SHAS[1]: [run("ci", "failure")], SHAS[2]: [run("ci", "failure")],
                 SHAS[3]: [run("ci", "success")]}
        self.assertEqual(self.go(table), "red_wait")
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.go(table), "queued")
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertIn("PR 7", rows[0].title)
        self.assertIn("G-0698", rows[0].title)
        self.assertIn("check ci", rows[0].title)
        self.assertTrue(self.said[-1].startswith("Main watch: main is red at %s" % SHAS[0][:7]))
        self.assertIn("The culprit is %s" % SHAS[2][:7], self.said[-1])

    def test_the_same_culprit_is_queued_once(self):
        table = {SHAS[0]: [run("ci", "failure")], SHAS[1]: [run("ci", "success")]}
        for _ in range(4):
            self.go(table)
        self.assertEqual(len(self.rows()), 1)

    def test_pending_runs_are_passed_over(self):
        table = {SHAS[0]: [run("ci", None, "in_progress")], SHAS[1]: [run("ci", "success")]}
        self.assertEqual(self.go(table), "green")

    def test_an_unreadable_answer_says_nothing(self):
        out = mainwatch.watch(self.root, "o/r", "/usr/bin/gh", "2026-12-25", say=self.said.append,
                              ask=lambda argv: None, runs=lambda *a: None)
        self.assertEqual(out, "unread")
        self.assertEqual(self.said, [])

    def test_green_again_is_said_once(self):
        red = {SHAS[0]: [run("ci", "failure")], SHAS[1]: [run("ci", "success")]}
        self.go(red)
        self.go({SHAS[0]: [run("ci", "success")]})
        self.assertEqual(sum(1 for s in self.said if "green again" in s), 1)

    def test_bad_gh_path_is_refused(self):
        with self.assertRaises(ValueError):
            mainwatch.commits_argv("gh", "o/r")


if __name__ == "__main__":
    unittest.main()
