"""G-0682d: one pull request per goal by default for a project with a main goal, and the red main watch. Fakes only."""
import contextlib
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver
from umwayi import goalloop

from umwayi.errors import UmwayiError
from umwayi import goalcombine, goalfiles, goalpush, mainwatch, taskqueue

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


    def test_a_red_commit_with_another_failed_check_is_not_the_culprit(self):
        table = {SHAS[0]: [run("ci", "failure")], SHAS[1]: [run("ci", "failure")], SHAS[2]: [run("lint", "failure")],
                 SHAS[3]: [run("ci", "success")]}
        self.go(table)
        self.assertEqual(self.go(table), "queued")
        self.assertIn("PR 8", self.rows()[0].title)
        self.assertIn("The culprit is %s" % SHAS[1][:7], self.said[-1])


class DriverWireTests(unittest.TestCase):
    """Driver.watch_main with a fake driver: no gh means nothing happens; a red main queues one row once."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.fake = types.SimpleNamespace(root=Path(self.d.name), today=lambda: "2026-12-25", out=lambda line: None)

    def patched(self, gh, repo):
        table = {SHAS[0]: [run("ci", "failure")], SHAS[1]: [run("ci", "success")]}
        return [mock.patch.object(goalpush, "_gh_path", lambda: gh), mock.patch.object(goalpush, "origin_repo", lambda r: repo),
                mock.patch.object(mainwatch, "read_commits", lambda *a, **k: [(SHAS[0], "Merge pull request #9 from x"), (SHAS[1], "m")]),
                mock.patch.object(mainwatch.goalci, "read_runs", lambda gh, repo, sha: table.get(sha))]

    def call(self, gh, repo, until=None):
        with contextlib.ExitStack() as st:
            for p in self.patched(gh, repo):
                st.enter_context(p)
            driver.Driver.watch_main(self.fake, until)

    def test_no_gh_or_no_repo_does_nothing(self):
        self.call(None, "o/r")
        self.call("/usr/bin/gh", None)
        self.assertFalse((Path(self.d.name) / "queue.md").exists())
        self.assertFalse((Path(self.d.name) / mainwatch.FILE).exists())

    def test_a_loop_restart_slice_does_nothing(self):
        self.call("/usr/bin/gh", "o/r", until=5.0)
        self.assertFalse((Path(self.d.name) / mainwatch.FILE).exists())

    def test_a_red_main_queues_one_row_once(self):
        for _ in range(4):
            self.call("/usr/bin/gh", "o/r")
        rows = taskqueue.list_rows(Path(self.d.name), "open", "task")
        self.assertEqual(len(rows), 1)
        self.assertIn("PR 9", rows[0].title)


class ParallelGoalTests(unittest.TestCase):
    """Goal pull requests of goals with no shared file may be open together (goalfiles.parallel_blocker)."""

    def blocker(self, files, goal, open_goals, held=None):
        def plan_files(root, g, t):
            return files[g]
        with mock.patch.object(goalfiles.gs, "list_tasks", lambda root, g: ["T-01"]), \
                mock.patch.object(goalfiles.gs, "read_task", lambda root, g, t: {"dropped": False}), \
                mock.patch.object(goalfiles.gr, "plan_files", plan_files), \
                mock.patch.object(goalfiles, "order_map", lambda root, views: held or {}), \
                mock.patch.object(goalfiles.gs, "view", lambda root: {}):
            return goalfiles.parallel_blocker("r", goal, open_goals)

    def test_disjoint_goals_go_in_parallel(self):
        self.assertIsNone(self.blocker({"G-0002": {"a/x.py"}, "G-0001": {"b/y.py"}}, "G-0002", {"G-0001"}))

    def test_an_overlapping_file_waits(self):
        got = self.blocker({"G-0002": {"a/x.py"}, "G-0001": {"a/x.py", "b.py"}}, "G-0002", {"G-0001"})
        self.assertEqual(got, ("G-0001", ["a/x.py"]))

    def test_a_folder_entry_overlaps_what_is_under_it(self):
        got = self.blocker({"G-0002": {"a/"}, "G-0001": {"a/x.py"}}, "G-0002", {"G-0001"})
        self.assertEqual(got[0], "G-0001")
        self.assertEqual(got[1], ["a/"])

    def test_an_ordered_pair_waits_even_when_files_differ(self):
        got = self.blocker({"G-0002": {"a.py"}, "G-0001": {"b.py"}}, "G-0002", {"G-0001"}, held={"G-0002": ("G-0001", ["b.py"])})
        self.assertEqual(got, ("G-0001", []))

    def test_an_unknown_file_set_waits(self):
        self.assertEqual(self.blocker({"G-0002": None, "G-0001": {"b.py"}}, "G-0002", {"G-0001"}), ("G-0001", []))

    def test_the_fixed_line(self):
        self.assertEqual(goalfiles.parallel_line("G-0002", 7, "G-0001"),
                         "Combine parallel: goal G-0002 is published beside pull request #7 of goal G-0001: "
                         "the two goals share no file and neither waits for the other")


class LoopSlotTests(unittest.TestCase):
    """goalloop._parallel_ok: the slot rule around parallel_blocker."""

    def ok(self, heads, blocker, busy=(5,), goal="G-0002"):
        said = []
        ctx = types.SimpleNamespace(root="r", say=said.append)
        st = types.SimpleNamespace(said=set())
        with mock.patch.object(goalloop.goalpr, "open_heads", lambda repo: heads), \
                mock.patch.object(goalloop.goalfiles, "parallel_blocker", lambda *a: blocker):
            return goalloop._parallel_ok(ctx, st, "o/r", goal, set(), list(busy), {}), said

    def test_disjoint_goal_pr_is_allowed_and_says_the_line(self):
        got, said = self.ok([(5, "umwayi/g-0001")], None)
        self.assertTrue(got)
        self.assertEqual(said, [goalfiles.parallel_line("G-0002", 5, "G-0001")])

    def test_an_overlap_waits(self):
        self.assertFalse(self.ok([(5, "umwayi/g-0001")], ("G-0001", ["a.py"]))[0])

    def test_a_task_branch_or_outside_pr_waits(self):
        self.assertFalse(self.ok([(5, "umwayi/g-0001-t-01")], None)[0])
        self.assertFalse(self.ok([(5, "someone/else")], None)[0])
        self.assertFalse(self.ok(None, None)[0])

    def test_four_open_waits(self):
        self.assertFalse(self.ok([(n, "umwayi/g-000%d" % n) for n in (1, 2, 3, 4)], None, busy=(1, 2, 3, 4))[0])


if __name__ == "__main__":
    unittest.main()
