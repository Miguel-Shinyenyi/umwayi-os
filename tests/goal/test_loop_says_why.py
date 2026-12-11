"""G-0133: each early return of the CI step (umwayi/goalci.py) and of the main merge step (umwayi/goalloop.py) that stops work
on a pull request says its cause once for each cause and head.

The set ups are those of test_goal_ci.py and test_goal_loop_conflict.py: GitHub is faked, git and the supervisor are real.
Each look is made three times with the same memory, as a loop does over three passes.
"""

import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_ci as ci
from tests.goal import test_goal_loop_conflict as conflict
from umwayi import goalci, goallog, goalloop, goalpush, goalrun as gr, goalstate as gs, kill

T1 = ci.T1
PR = ci.PR


class CiWhy(ci.CiCase):
    def setUp(self):
        super().setUp()
        self.why = set()

    def passes(self, scripts=(), times=3):
        """The lines said over `times` passes of one loop."""
        del self.said[:]
        for _ in range(times):
            goalci.step(self.ctx(scripts), self.said.append, self.held, said=self.why)
        return list(self.said)

    def assert_one(self, words, **kw):
        lines = self.passes(**kw)
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(words, lines[0])
        return lines[0]

    def run_is(self, status, conclusion="", attempt=1):
        self.github.run = {"status": status, "conclusion": conclusion, "attempt": attempt}

    def new_head(self):
        rs.git(self.tree, "commit", "-q", "--allow-empty", "-m", "another head")
        self.github.head = rs.git(self.root, "rev-parse", self.branch)


class CiRunTests(CiWhy):
    def test_an_unfinished_run_is_said_once_and_again_for_a_new_head(self):
        self.run_is("in_progress")
        self.assert_one("is not finished")
        self.new_head()
        self.assert_one("is not finished")

    def test_unreadable_runs_are_said_once_and_a_new_cause_is_said_again(self):
        self.github.broken = {"runs"}
        self.assert_one("CI runs of pull request #7 could not be read")
        self.github.broken = set()
        self.run_is("queued")
        self.assert_one("is not finished")
        self.github.broken = {"runs"}
        self.assertEqual(self.passes(), [])  # the same cause and head as before

    def test_no_run_but_skipped_ones(self):
        self.run_is("completed", "skipped")
        self.assert_one("has no CI run for its head")

    def test_no_failed_run(self):
        self.run_is("completed", "success")
        self.assert_one("no CI run of pull request #7 failed")

    def test_a_failure_outside_the_shards(self):
        self.github.jobs = [("node", "failure")]
        self.assert_one("failed outside the test shards")

    def test_unreadable_jobs_and_log(self):
        self.github.broken = {"jobs"}
        self.assert_one("jobs of pull request #7 could not be read")
        self.github.broken = set()
        self.passes(times=1)  # the one rerun
        self.github.fails_again()
        self.github.broken = {"log"}
        self.assert_one("run log of pull request #7 could not be read")

    def test_a_rerun_with_no_result_yet(self):
        self.passes(times=1)
        self.assert_one("has no result yet")
        self.assertEqual(len(self.github.made("rerun")), 1)

    def test_an_unreadable_head_and_list(self):
        self.github.broken = {"head"}
        self.assert_one("head of pull request #7 could not be read")
        self.github.broken = {"list"}
        self.assert_one("open pull requests of owner/project could not be read")


class CiWhichPullRequestTests(CiWhy):
    def test_two_open_pull_requests(self):
        two = [(self.goal, T1, PR, self.branch), (self.goal, "T-02", 8, "umwayi/g-0001-t-02")]
        self.github.open = [PR, 8]
        with mock.patch.object(goalci, "_published", lambda ctx: two):
            self.assert_one("more than one published pull request is open (#7, #8)")
        self.assertEqual(self.github.made("runs"), [])

    def test_a_published_pull_request_that_is_not_open(self):
        self.github.open = []
        self.assert_one("is not open")

    def test_an_origin_that_is_not_github(self):
        with mock.patch.object(goalpush, "origin_repo", lambda root: None):
            self.assert_one("origin is not one GitHub repo")
        self.assertEqual(self.github.calls, [])

    def test_the_kill_switch(self):
        kill.turn_on(self.root, self.when)
        self.assert_one("kill switch is on")
        self.assertEqual(self.github.calls, [])

    def test_with_no_published_pull_request_in_review_nothing_is_said(self):
        with mock.patch.object(goalci.goalpr, "own_number", lambda *a: None):
            self.assertEqual(self.passes(), [])
            kill.turn_on(self.root, self.when)
            self.assertEqual(self.passes(), [])
        self.assertEqual(self.github.calls, [])


class CiHeadAlreadyTriedTests(CiWhy):
    def event(self, step):
        goallog.Writer(gs.events_path(self.root, self.goal, T1), self.clock).open().append(
            goallog.CI_KIND, {"step": step, "pr": PR, "head": self.github.head, "run": ci.RUN, "attempt": 2, "names": []})

    def test_a_head_that_had_a_fix_try(self):
        self.event("fix")
        self.assert_one("already had its one fix try")
        self.assertEqual((self.children.started(), self.github.made("rerun"), self.github.made("runs")), (0, [], []))

    def test_a_head_noted_as_a_flake(self):
        self.event("flake")
        self.assert_one("already noted as a flake")

    def test_a_head_with_no_test_name(self):
        self.event("no_names")
        self.assert_one("no failing test name")

    def test_a_head_that_had_a_main_merge(self):
        goallog.Writer(gs.events_path(self.root, self.goal, T1), self.clock).open().append(
            goallog.MAIN_MERGE_KIND, {"result": "asked", "pr": PR, "head": self.github.head})
        self.assert_one("a main merge")
        self.assert_nothing_done()

    def test_a_fix_try_that_ran_adds_no_line_after_its_own(self):
        self.passes(times=1)
        self.github.fails_again()
        lines = self.passes(self.fix_scripts(("fail",)), times=1)
        self.assertIn("A fix try of goal", lines[0])
        self.assertEqual(self.passes(), [])

    def test_a_refused_fix_try_says_one_line(self):
        self.passes(times=1)
        self.github.fails_again()
        refused = gr.Outcome(3, "in review", "checked", "rules_said_ask")
        with mock.patch.object(gr, "run_fix_try", return_value=refused):
            lines = self.passes()
        self.assertEqual(len([s for s in lines if "no fix try of goal" in s]), 1, lines)
        self.assertEqual(len(lines), 2, lines)  # the line that it starts, then why it did not


class MainWhy(conflict.Case):
    def setUp(self):
        super().setUp()
        self.st = goalloop._State()

    def passes(self, times=3):
        del self.out[:], self.err[:]
        for _ in range(times):
            self.st.begin()
            goalloop._conflict(self.ctx(), self.st)
        return [str(line) for line in self.out + self.err]

    def assert_one(self, words):
        lines = self.passes()
        self.assertEqual(len(lines), 1, lines)
        self.assertIn(words, lines[0])


class MainMergeAnswerTests(MainWhy):
    def test_an_unreadable_answer_is_said_once(self):
        self.github.broken = {"view"}
        self.assert_one("could not be read")
        self.assert_nothing_done()

    def test_an_unknown_answer_is_a_new_cause(self):
        self.github.broken = {"view"}
        self.passes()
        self.github.broken = set()
        self.github.mergeable = "UNKNOWN"
        self.assert_one("does not yet say")
        self.github.mergeable = "SOMETHING"
        self.assertEqual(self.passes(), [])  # unreadable again, said before
        self.assert_nothing_done()

    def test_a_mergeable_pull_request_says_nothing(self):
        self.github.mergeable = "MERGEABLE"
        self.assertEqual(self.passes(), [])
        self.assert_nothing_done()

    def test_with_no_published_pull_request_in_review_nothing_is_said(self):
        with mock.patch.object(goalci.goalpr, "own_number", lambda *a: None):
            self.assertEqual(self.passes(), [])

    def test_an_unreadable_list(self):
        self.github.broken = {"list"}
        self.assert_one("open pull requests of owner/project could not be read")

    def test_two_open_pull_requests(self):
        two = [(self.goal, T1, PR, self.branch), (self.goal, "T-02", 8, "umwayi/g-0001-t-02")]
        with mock.patch.object(goalci, "_published", lambda ctx: two), \
                mock.patch.object(goalloop.goalpr, "open_numbers", lambda repo: [PR, 8]):
            self.assert_one("more than one published pull request is open")
        self.assert_nothing_done()

    def test_unfinished_and_unreadable_ci_runs_and_a_new_head(self):
        self.github.runs = [("in_progress", "")]
        self.assert_one("is not finished")
        self.github.broken = {"runs"}
        self.assert_one("CI runs of pull request #7 could not be read")
        self.github.broken = set()
        rs.git(self.root, "push", "-q", "origin", f"{self.reviewed}:refs/heads/{self.branch}", "--force")
        self.assert_one("is not finished")

    def test_a_held_goal_lock(self):
        with gr.run_lock(self.root):
            self.assert_one("holds a goal lock")
        self.assert_nothing_done()

    def test_the_kill_switch(self):
        kill.turn_on(self.root, self.when)
        self.assert_one("kill switch is on")
        self.assert_nothing_done()


class MainHeadAlreadyTriedTests(MainWhy):
    def record(self, result):
        goallog.Writer(gs.events_path(self.root, self.goal, T1), self.clock).open().append(
            goallog.MAIN_MERGE_KIND, {"result": result, "pr": PR, "head": self.head})

    def test_a_recorded_push_of_this_head(self):
        self.record("pushed")
        self.assert_one("already had its one try")
        self.assert_nothing_done()

    def test_a_recorded_ask_of_this_head(self):
        self.record("asked")
        self.assert_one("It waits for you")

    def test_a_try_says_its_result_and_no_more(self):
        with mock.patch.object(goalpush, "merge_open", return_value="fetch") as merge:
            self.assert_one("nothing was published (fetch)")
        self.assertEqual(merge.call_count, 1)

    def test_a_restarted_loop_says_again(self):
        self.record("pushed")
        self.passes()
        self.st = goalloop._State()
        self.assert_one("already had its one try")


if __name__ == "__main__":
    unittest.main()
