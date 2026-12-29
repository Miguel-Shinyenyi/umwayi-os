"""N38 (e2e57: G-M0206 T-01 was in review from an earlier run, no pull request was open, and the gap rows waited with no count up to the cap).
A task in review counts as a wait only while a pull request of it is open now. Real code in planted roots; the logbook view, the
repo name and the open pull request list are the stand-ins."""
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0666d_gap_deadlock import T0
from umwayi import gapfeed, goal as gl, taskqueue

VIEWS = {"G-0900": NS(stopped=None, tasks={"T-01": NS(state="in review")})}


def patched(heads, own=(None, True)):
    return (mock.patch.object(gl.gs, "view", return_value=VIEWS), mock.patch("umwayi.goalpush.origin_repo", return_value="o/r"),
            mock.patch("umwayi.goalpr.open_heads", return_value=heads), mock.patch("umwayi.goalpr.own_number_read", return_value=own))


class InReview(Deadlock):
    def setUp(self):
        super().setUp()
        getattr(gl, "_NOPR_SAID", {}).clear()

    def passes(self, n, heads, own=(None, True)):
        said = []
        a, b, c, d = patched(heads, own)
        with a, b, c, d:
            for i in range(n):
                gl.park_stale_rows(gl.make_ctx(self.root, out=said.append, now=T0 + i * 70))
        return said

    def row(self):
        goal = self.new_wait()
        taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)

    def test_no_open_pull_request_the_pass_counts_and_the_rows_park(self):
        self.row()
        said = self.passes(gapfeed.PASSES_BEFORE_PARK + 2, [])
        self.assertEqual(gapfeed.open_count(self.root), 0, said)
        self.assertNotIn("Gap rows wait with no count", " ".join(said))
        self.assertEqual(len([s for s in said if s.startswith("In review with no open pull request")]), 1, said)
        self.assertIn("In review with no open pull request: goal G-0900 task T-01 is not waited for.", said)

    def test_an_open_pull_request_of_the_task_keeps_the_wait(self):
        self.row()
        said = self.passes(30, [(7, "umwayi/g-0900-t-01")])
        self.assertEqual(gapfeed.open_count(self.root), 1, said)
        self.assertEqual(len([s for s in said if s.startswith("Gap rows wait with no count")]), 1, said)

    def test_the_recorded_number_open_keeps_the_wait(self):
        self.row()
        said = self.passes(30, [(7, "umwayi/other")], own=(7, True))
        self.assertEqual(gapfeed.open_count(self.root), 1, said)

    def test_an_unreadable_list_keeps_the_count(self):
        self.row()
        said = self.passes(30, None)
        self.assertEqual(gapfeed.open_count(self.root), 1, said)
        self.assertNotIn("In review with no open pull request", " ".join(said))

    def test_a_busy_logbook_keeps_the_count(self):
        self.row()
        said = self.passes(30, [], own=(None, False))
        self.assertEqual(gapfeed.open_count(self.root), 1, said)

    def test_a_goal_pull_request_counts_for_its_tasks(self):
        self.assertEqual(self.in_review([(9, "umwayi/g-0900")]), [("G-0900", "T-01")])
        self.assertEqual(self.in_review([(9, "umwayi/g-0900-t-02")]), [])

    def in_review(self, heads):
        a, b, c, d = patched(heads)
        with a, b, c, d:
            return gl._in_review(gl.make_ctx(self.root, out=lambda s: None))


if __name__ == "__main__":
    unittest.main()
