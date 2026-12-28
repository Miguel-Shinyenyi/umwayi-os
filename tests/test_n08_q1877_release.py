"""Q-1877 (e2e51 lines 299, 304, 435, 450): gap rows parked `gap_goal_halted` stayed parked after their goal was no longer failed, while the failed task
of the row waited for a gap row. Real code in planted roots (the Park fixture of tests/test_g0666d_gap_deadlock.py). Method of a dead letter queue:
the item goes back to the queue once its cause is gone, once."""
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0666d_gap_deadlock import T0
from umwayi import gapfeed, goal as gl, goalstate as gs, taskqueue


class Release(Deadlock):
    def sweep(self, now):
        said = []
        gl.park_stale_rows(gl.make_ctx(self.root, out=said.append, now=now))
        return said

    def park_halted(self):
        goal = self.new_wait()
        taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)
        said = []
        for i in range(gapfeed.ROUNDS_BEFORE_PARK + 1):
            said += self.sweep(T0 + i * gapfeed.ROUND_S)
        self.assertEqual(gapfeed.open_count(self.root), 0, said)
        self.assertIn("gap_goal_halted", said[0])
        return goal

    def release(self):
        said = []
        got = gl.release_parked_rows(gl.make_ctx(self.root, out=said.append, now=T0 + 99 * gapfeed.ROUND_S))
        return got, said

    def test_a_halted_row_stays_parked_while_its_goal_is_still_failed(self):
        self.park_halted()
        self.assertEqual(self.release()[0], [])
        self.assertEqual(gapfeed.open_count(self.root), 0)

    def test_the_row_is_open_again_when_the_goal_is_no_longer_failed_and_its_task_still_waits(self):
        goal = self.park_halted()
        with mock.patch.object(gl, "_goal_halted", return_value=False):
            got, said = self.release()
        self.assertEqual(len(got), 1)
        self.assertEqual(gapfeed.open_count(self.root), 1)
        self.assertIn(goal, said[0])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")

    def test_a_row_is_released_once_only(self):
        self.park_halted()
        with mock.patch.object(gl, "_goal_halted", return_value=False):
            self.assertEqual(len(self.release()[0]), 1)
        row = taskqueue.open_tasks(self.root)[0]
        taskqueue.close(self.root, row.id, "2027-03-01", reason="parked again")
        with mock.patch.object(gl, "_goal_halted", return_value=False):
            self.assertEqual(self.release()[0], [])
        self.assertEqual(gapfeed.open_count(self.root), 0)

    def test_a_row_parked_for_another_word_is_not_released(self):
        from tests.test_g0556_gap_waits import fill
        fill(self.root, self.when, 1)  # its goal does not exist: gap_goal_missing
        for i in range(gapfeed.ROUNDS_BEFORE_PARK + 1):
            self.sweep(T0 + i * gapfeed.ROUND_S)
        with mock.patch.object(gl, "_goal_halted", return_value=False):
            self.assertEqual(self.release()[0], [])

    def test_the_free_slice_sweep_releases_it(self):
        self.park_halted()
        with mock.patch.object(gl, "_goal_halted", return_value=False):
            gl.free_held_rows(gl.make_ctx(self.root, out=[].append, now=T0 + 99 * gapfeed.ROUND_S))
        self.assertEqual(gapfeed.open_count(self.root), 1)

    def test_a_full_cap_releases_nothing(self):
        from tests.test_g0556_gap_waits import fill
        self.park_halted()
        fill(self.root, "2027-03-02", gapfeed.MAX_OPEN)
        with mock.patch.object(gl, "_goal_halted", return_value=False):
            self.assertEqual(self.release()[0], [])

    def test_reopen_refuses_a_row_with_an_answer(self):
        row = taskqueue.add(self.root, "task", "a title", "r", self.when)
        taskqueue.answer(self.root, row.id, "done", self.when)
        with self.assertRaises(Exception):
            taskqueue.reopen(self.root, row.id, self.when)


if __name__ == "__main__":
    import unittest
    unittest.main()
