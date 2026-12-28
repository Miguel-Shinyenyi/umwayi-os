"""G-0720c (Q-1783, E47-02): the fix try after a reject of the panel carries the failed CI of the same head.

In e2e 47 the checks of the loop's own pull request ended red at 00:50:23Z, the panel's fix try started at 00:50:58Z with the
judges' words only, and the CI step then met a busy goal lock and the end of the slice: the failed tests were never told to
any builder. Now the panel's fix try reads the failed shards of the head first, records them as the one CI fix of that
head (so the CI step starts no second try), and the packet holds the CI names and the judges' words together."""
import unittest
from unittest import mock

from deploy import panelstep
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goal as gl
from umwayi import goalci, goalfix, goallog
from umwayi import goalrun as gr
from umwayi import goalstate as gs

HEAD = "a" * 40
NAME = "tests.test_a.CaseA.test_one"


class PanelCiPacketTests(rs.RunCase):
    def in_review(self):
        goal = self.approved(1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "in review", "checked", branch=f"umwayi/{goal.lower()}-t-01", tip="b" * 40)
        return goal

    def begin_try(self, goal):
        self.move(goal, "T-01", "running", "start", fix_try=True)  # the task moved: a try began

    def events(self, goal):
        path = gs.events_path(self.root, goal, "T-01")
        return goallog.read(path.read_bytes())[0] if path.exists() else []

    def ci_steps(self, goal):
        return [e["data"]["step"] for e in self.events(goal) if e["kind"] == goallog.CI_KIND]

    def test_the_fix_try_after_a_reject_is_told_the_failed_tests_and_the_judges_words(self):
        goal = self.in_review()
        seen = []

        def run_fix(env, g, t, ci_head=None):
            seen.append(goalfix.read_fix(self.root, g, t)["fix"])
            self.begin_try(g)
            return gr.Outcome(0, "in review", "checked", "in_review")

        failed = lambda ctx, g, t, number, head: {"names": [NAME], "run": 5151, "attempt": 1}
        out = panelstep.fix_after_reject(self.root, goal, "T-01", HEAD, lambda s: None, run_fix, number=7,
                                         codes=["scope"], rejects=2, ci_of=failed)
        self.assertEqual(out, "in review")
        self.assertEqual(seen[0].get("names"), [NAME])
        self.assertEqual(seen[0].get("panel"), ["scope"])
        self.assertIn(NAME, seen[0].get("failure", ""))

    def test_the_ci_fix_is_recorded_once_so_the_ci_step_starts_no_second_try(self):
        goal = self.in_review()
        run_fix = lambda env, g, t, ci_head=None: self.begin_try(g) or gr.Outcome(0, "in review", "checked", "in_review")
        failed = lambda ctx, g, t, number, head: {"names": [NAME], "run": 5151, "attempt": 1}
        panelstep.fix_after_reject(self.root, goal, "T-01", HEAD, lambda s: None, run_fix, number=7, codes=["scope"], ci_of=failed)
        self.assertEqual(self.ci_steps(goal), ["fix"])

    def test_a_panel_try_that_could_not_start_leaves_the_ci_free_to_try(self):
        goal = self.in_review()
        failed = lambda ctx, g, t, number, head: {"names": [NAME], "run": 5151, "attempt": 1}

        def run_fix(env, g, t, ci_head=None):
            return gr.Outcome(2, "in review", "refused", "refused")  # the task did not move: no try began

        with mock.patch.object(gs, "read_task", wraps=gs.read_task):
            panelstep.fix_after_reject(self.root, goal, "T-01", HEAD, lambda s: None, run_fix, number=7, codes=["scope"], ci_of=failed)
        self.assertEqual(self.ci_steps(goal)[-1:], ["unstarted"])
        self.assertEqual(goalfix.ci_failure([e for e in self.events(goal)]), [])

    def test_a_head_with_green_checks_records_nothing(self):
        goal = self.in_review()
        run_fix = lambda env, g, t, ci_head=None: gr.Outcome(0, "in review", "checked", "in_review")
        panelstep.fix_after_reject(self.root, goal, "T-01", HEAD, lambda s: None, run_fix, number=7, codes=["scope"],
                                   ci_of=lambda *a: None)
        self.assertEqual(self.ci_steps(goal), [])

    def test_a_head_that_already_had_its_ci_fix_is_not_recorded_again(self):
        goal = self.in_review()
        run_fix = lambda env, g, t, ci_head=None: self.begin_try(g) or gr.Outcome(0, "in review", "checked", "in_review")
        failed = lambda ctx, g, t, number, head: {"names": [NAME], "run": 5151, "attempt": 1}
        for _ in range(2):
            panelstep.fix_after_reject(self.root, goal, "T-01", HEAD, lambda s: None, run_fix, number=7, codes=["scope"], ci_of=failed)
        self.assertEqual(self.ci_steps(goal).count("fix"), 1)

    def test_panel_ci_failure_reads_the_failed_shards_of_the_head(self):
        goal = self.in_review()
        ctx = gl.make_ctx(self.root, out=lambda s: None, err=lambda s: None)
        log = (b"======================================================================\n"
               b"FAIL: test_one (tests.test_a.CaseA.test_one)\n")
        runs = [{"databaseId": 5151, "attempt": 1, "status": "completed", "conclusion": "failure"}]
        with mock.patch.object(goalci.shutil, "which", return_value="/usr/bin/gh"), \
                mock.patch.object(goalci.goalpush, "origin_repo", return_value="o/r"), \
                mock.patch.object(goalci, "read_runs", return_value=runs), \
                mock.patch.object(goalci, "failed_shards", return_value=[9]), \
                mock.patch.object(goalci, "_ask", return_value=log), \
                mock.patch.object(goalci, "test_names", return_value=[NAME]):
            got = goalci.panel_ci_failure(ctx, goal, "T-01", 7, HEAD)
        self.assertEqual(got, {"names": [NAME], "run": 5151, "attempt": 1})

    def test_panel_ci_failure_is_none_while_the_checks_run_or_when_nothing_can_be_read(self):
        goal = self.in_review()
        ctx = gl.make_ctx(self.root, out=lambda s: None, err=lambda s: None)
        running = [{"databaseId": 1, "attempt": 1, "status": "in_progress", "conclusion": None}]
        with mock.patch.object(goalci.shutil, "which", return_value="/usr/bin/gh"), \
                mock.patch.object(goalci.goalpush, "origin_repo", return_value="o/r"):
            with mock.patch.object(goalci, "read_runs", return_value=running):
                self.assertIsNone(goalci.panel_ci_failure(ctx, goal, "T-01", 7, HEAD))
            with mock.patch.object(goalci, "read_runs", return_value=None):
                self.assertIsNone(goalci.panel_ci_failure(ctx, goal, "T-01", 7, HEAD))


if __name__ == "__main__":
    unittest.main()
