"""G-M0137 (wait cycle): a held gap row whose own goal has every kept task waiting for a free gap row can never free one, so it is closed with
the fixed word `gap_wait_cycle`. Real code in planted roots (the Deadlock fixture); only the task reads of the goal are stood in."""
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, goal as gl, taskqueue

OWN = "G-M0900"  # the goal named by the first row `fill` adds


def task(state, dropped=False):
    return {"state": state, "reason": "fix_cap", "dropped": dropped}


class WaitCycle(Deadlock):
    def setUp(self):
        super().setUp()
        fill(self.root, self.when)
        for t in ("T-01", "T-02"):
            gapfeed.take(self.root, OWN, t, "fix_cap", gapfeed.FULL)

    def expire(self, tasks):
        with mock.patch("umwayi.goalstate.list_tasks", return_value=list(tasks)), \
                mock.patch("umwayi.goalstate.read_task", side_effect=lambda root, g, t: tasks[t]):
            return gl.expire_gap_row(self.root, self.when, self.said.append)

    def row_of(self, goal):
        return next(r for r in taskqueue.open_tasks(self.root) if r.title.startswith(goal + " "))

    def test_every_kept_task_waiting_closes_the_row(self):
        row = self.row_of(OWN)
        got = self.expire({"T-01": task("failed"), "T-02": task("needs owner"), "T-03": task("failed", dropped=True)})
        self.assertEqual(got, row.id)
        closed = [r for r in taskqueue.list_rows(self.root, "closed", "task") if r.id == row.id]
        self.assertEqual(len(closed), 1)
        self.assertIn(gl.CYCLE_WORD, self.said[0])
        self.assertEqual(gl.CYCLE_WORD, "gap_wait_cycle")

    def test_a_running_task_leaves_the_row_open(self):
        row = self.row_of(OWN)
        self.assertIsNone(self.expire({"T-01": task("failed"), "T-02": task("running")}))
        self.assertEqual(self.row_of(OWN).id, row.id)

    def test_a_task_with_no_wait_record_leaves_the_row_open(self):
        self.assertIsNone(self.expire({"T-01": task("failed"), "T-02": task("failed"), "T-03": task("failed")}))

    def test_the_closing_word_is_listed_and_the_row_is_never_fed_again(self):
        self.assertIn("gap_wait_cycle", gapfeed.PARK_WORDS)
        row = self.row_of(OWN)
        self.expire({"T-01": task("failed"), "T-02": task("failed")})
        self.assertTrue(gapfeed.closed_gap(self.root, row.title))

    def test_the_slot_frees_and_the_oldest_waiter_gets_a_row_in_the_same_pass(self):
        gapfeed.take(self.root, "G-M0222", "T-01", "failed_builder", gapfeed.FULL)
        self.assertTrue(gapfeed.is_full(self.root))
        self.expire({"T-01": task("failed"), "T-02": task("failed")})
        self.assertFalse(gapfeed.is_full(self.root))
        with mock.patch("umwayi.goalstate.read_task", return_value={"state": "failed"}):
            self.assertIsNotNone(gapfeed.feed_failed(self.root, "G-M0222", "T-01", "builder", False, self.when))


if __name__ == "__main__":
    import unittest
    unittest.main()
