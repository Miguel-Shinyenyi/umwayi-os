"""G-0149: the goal loop starts no new task while its one open published pull request conflicts with main or has a failed
CI run on its head, and takes the repair first.

The set ups are those of tests/goal/test_goal_loop_repair.py: two tasks, the first in review and published, GitHub faked,
git and the supervisor real, the helpers fake child processes. A start of the second task is recorded and not run.
"""

import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_loop_repair as repair
from umwayi import goalci, goalloop, goalpush, goalrun as gr, trouble

HELD = "so no new task starts"
KIND = "repair_first_fail_open"


class Gate:
    """Mixed into the two set ups: the lines of the start gate."""

    def held_lines(self):
        return [str(line) for line in self.lines(HELD)]

    def trouble_lines(self, kind=KIND):
        try:
            text = (self.root / ".umwayi" / "trouble.log").read_text(encoding="utf-8")
        except OSError:
            return []
        return [line for line in text.splitlines() if line.endswith(f" {kind}")]

    def spy_gate(self, order):
        real = goalci.start_block_of  # the loop asks with the goal first (scan 1); `start_block` is the same answer without it

        def gate(ctx):
            order.append("gate")
            return real(ctx)

        patch = mock.patch.object(goalci, "start_block_of", gate)
        patch.start()
        self.addCleanup(patch.stop)


class FailedConflictTests(Gate, repair.TwoTaskConflict):
    ours = "first, changed by the task\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first, changed by main\nlast\n"}

    def test_no_task_starts_when_the_pull_request_conflicts_and_its_repair_try_failed(self):
        self.assertEqual(self.loop(passes=3, helpers=1), 0, self.err)
        self.assert_unmoved()
        self.assertEqual(len(self.rows()), 1)  # the try failed, so the owner is asked
        self.assertEqual(self.starts, [])
        self.assertEqual(self.held_lines(),
                         ["Loop: pull request #7 conflicts with main, so no new task starts until that is repaired."])


class RepairedConflictTests(Gate, repair.TwoTaskConflict):
    theirs = {"other.txt": "from main\n"}

    def test_the_merge_runs_before_the_gate_is_asked_and_the_task_starts_in_the_same_pass(self):
        real = goalpush.merge_open

        def merge(*a, **kw):
            word = real(*a, **kw)
            self.github.mergeable = "MERGEABLE"  # what GitHub says of the pushed head
            return word

        self.spy_gate(self.order)
        with mock.patch.object(goalpush, "merge_open", merge):
            self.assertEqual(self.loop(), 0, self.err)
        self.assertEqual(self.order, ["tool", "check passed", "push", "gate"])
        self.assertEqual(self.starts, [self.goal])
        self.assertEqual(self.held_lines(), [])


class FailedCiTests(Gate, repair.TwoTaskCi):
    def test_no_task_starts_while_ci_failed_also_after_the_fix_try_failed(self):
        self.assertEqual(self.loop(self.fix_scripts(("fail",)), passes=3), 0, self.err)
        self.assertEqual(self.tries(), ["failed"])
        self.assertEqual(self.starts, [])
        self.assertEqual(self.held_lines(), [
            "Loop: pull request #7 has a failed CI run on its head, so no new task starts until that is repaired."])

    def test_no_task_starts_after_a_rerun_is_asked_while_the_run_still_shows_failed(self):
        self.github.run = {"status": "completed", "conclusion": "failure", "attempt": 1}
        self.assertEqual(self.loop((), passes=2), 0, self.err)
        self.assertEqual((self.children.started(), self.starts), (0, []))

    def test_a_timed_out_run_holds_the_start_too(self):
        self.github.run = {"status": "completed", "conclusion": "timed_out", "attempt": 2}
        self.assertEqual(self.loop(()), 0, self.err)
        self.assertEqual((self.starts, len(self.held_lines())), ([], 1))

    def test_the_fix_try_runs_before_the_gate_is_asked_in_the_same_pass(self):
        order, real = [], gr.run_fix_try

        def fix(*a, **kw):
            order.append("fix try")
            return real(*a, **kw)

        self.spy_gate(order)
        with mock.patch.object(gr, "run_fix_try", fix):
            self.assertEqual(self.loop(self.fix_scripts(("fail",))), 0, self.err)
        self.assertEqual(order, ["fix try", "gate"])

    def test_the_line_is_said_once_for_each_head(self):
        self.github.jobs = [("node", "failure")]  # outside the test shards: the loop repairs nothing
        naps = []

        def nap(_seconds):
            naps.append(1)
            if len(naps) == 2:  # before the third pass the pull request gets a new head, which fails too
                rs.git(self.tree, "commit", "-q", "--allow-empty", "-m", "another head")
                self.github.head = rs.git(self.root, "rev-parse", self.branch)

        self.assertEqual(goalloop.run_loop(self.ctx(), self.goal, 1, 2, nap), 0, self.err)
        self.assertEqual(len(self.held_lines()), 1, self.out + self.err)
        del naps[:], self.out[:], self.err[:]
        self.assertEqual(goalloop.run_loop(self.ctx(), self.goal, 1, 4, nap), 0, self.err)
        # G-0634 changed this on purpose: the said memory is one per process and root, so the second loop does not say the
        # line of the first head again. It says only the new head: once for each head over both loops (1 + 1 = 2).
        self.assertEqual(len(self.held_lines()), 1, self.out + self.err)
        self.assertTrue(all("pull request #7" in line for line in self.held_lines()))
        self.assertEqual(self.starts, [])


class GreenTests(Gate, repair.TwoTaskCi):
    def test_a_task_starts_when_the_pull_request_is_mergeable_and_no_run_failed(self):
        for status, conclusion in (("completed", "success"), ("completed", "cancelled"), ("in_progress", "")):
            with self.subTest(conclusion=conclusion or status):
                self.github.run = {"status": status, "conclusion": conclusion, "attempt": 2}
                del self.starts[:]
                self.assertEqual(self.loop(()), 0, self.err)
                self.assertEqual(self.starts, [self.goal])
                self.assertEqual(self.held_lines(), [])

    def test_ci_runs_that_cannot_be_read_hold_nothing_back(self):
        self.github.broken = {"runs"}
        self.assertEqual(self.loop(()), 0, self.err)
        self.assertEqual(self.starts, [self.goal])


class FailOpenUnreadableTests(Gate, repair.TwoTaskCi):
    def test_a_start_with_unreadable_runs_counts_one_line(self):
        self.assertIn(KIND, trouble.KINDS)
        self.github.broken = {"runs"}
        self.assertEqual(self.loop(()), 0, self.err)
        self.assertEqual(self.starts, [self.goal])
        self.assertEqual(len(self.trouble_lines()), 1)


class FailOpenErrorTests(Gate, repair.TwoTaskCi):
    def test_a_gate_error_starts_and_counts_one_line(self):
        self.assertIn(KIND, trouble.KINDS)
        with mock.patch.object(goalci, "start_block_of", side_effect=RuntimeError("boom")):
            self.assertEqual(self.loop(()), 0, self.err)
        self.assertEqual(self.starts, [self.goal])
        self.assertEqual(len(self.trouble_lines()), 1)


class FailOpenGreenTests(Gate, repair.TwoTaskCi):
    def test_a_green_start_counts_no_line(self):
        self.github.passes()
        self.assertEqual(self.loop(()), 0, self.err)
        self.assertEqual(self.starts, [self.goal])
        self.assertEqual(self.trouble_lines(), [])


class FailOpenSilentTests(Gate, repair.TwoTaskCi):
    def test_a_held_back_start_counts_no_line(self):
        self.assertEqual(self.loop(self.fix_scripts(("fail",))), 0, self.err)
        self.assertEqual(self.starts, [])
        self.assertEqual(self.trouble_lines(), [])

    def test_a_start_with_no_published_pull_request_counts_no_line(self):
        with mock.patch.object(goalci, "_published", lambda ctx: []):
            self.assertEqual(self.loop(()), 0, self.err)
        self.assertEqual(self.starts, [self.goal])
        self.assertEqual(self.trouble_lines(), [])


if __name__ == "__main__":
    unittest.main()
