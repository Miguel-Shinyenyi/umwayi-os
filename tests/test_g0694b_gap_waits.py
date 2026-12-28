"""G-0694b (Modal run e2e35, S3-02, S3-03, S2-02, S1-11: `0 of 5 open, held by none` and still `waits for a free gap row` to the end of the run; every
waiter merged into one row Q-M0204 that goal creation never planned; 11 gap rows parked after 8 passes before goal creation reached them; the same
lines said again every pass). Real code in planted roots (the Deadlock fixture); only the clock, the task read of a waiter and the judges are stood in.
Each test fails on the code before G-0694b."""
import os
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, goal as gl, taskqueue

T0 = 1_800_000_000


class DeadlockFixed(Deadlock):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)  # the driver sets UMWAYI_CLAIM=1, and a claim needs a remote
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("UMWAYI_CLAIM", None)


class Jam(DeadlockFixed):
    def old_waiter(self, goal="G-M0111", reason="failed_builder", passes=1):
        """A waiter older than every other, recorded as waiting for a free row."""
        with mock.patch.object(gapfeed.time, "time", return_value=1000):
            for _ in range(passes):
                gapfeed.take(self.root, goal, "T-01", reason, gapfeed.FULL)

    def test_a_waiter_whose_own_row_is_closed_blocks_nobody(self):  # S3-02, S2-02: no slot held, still full
        self.old_waiter()
        taskqueue.close(self.root, taskqueue.add_row(self.root, "task", gapfeed.title("G-M0111", "T-01", "failed_builder"), "x", self.when, True)[0].id,
                        self.when, reason="gap_no_progress")
        self.assertEqual(gapfeed.open_count(self.root), 0)
        with mock.patch("umwayi.goalstate.read_task", return_value={"state": "failed"}):
            self.assertIsNotNone(gapfeed.feed_failed(self.root, "G-M0222", "T-01", "builder", False, self.when), "0 of 5 open: the row is queued at once")
            self.assertEqual(gapfeed.diagnose(self.root, "G-M0222", "T-01", "failed_builder"), None)

    def test_a_waiter_that_took_no_free_slot_for_the_passes_is_aged_out(self):  # S2-02: the oldest waiter was never fed and held the line
        self.old_waiter(passes=gapfeed.PASSES_BEFORE_PARK)
        with mock.patch("umwayi.goalstate.read_task", return_value={"state": "failed"}):
            self.assertIsNotNone(gapfeed.feed_failed(self.root, "G-M0222", "T-01", "builder", False, self.when))
        self.assertNotIn("G-M0111 T-01 failed_builder", gapfeed.waits(self.root), "its record is freed")

    def test_a_live_older_waiter_still_goes_first(self):  # the ticket order stays (RB-26)
        self.old_waiter(passes=1)
        gapfeed.take(self.root, "G-M0111", "T-01", "failed_builder", gapfeed.FULL)  # G-0705h: a live head was taken a moment ago
        with mock.patch("umwayi.goalstate.read_task", return_value={"state": "failed"}):
            self.assertIsNone(gapfeed.feed_failed(self.root, "G-M0222", "T-01", "builder", False, self.when))
            self.assertIsNotNone(gapfeed.feed_failed(self.root, "G-M0111", "T-01", "builder", False, self.when))


class Merged(DeadlockFixed):
    def test_the_merged_blocked_row_is_a_row_of_every_module_and_comes_first(self):  # S3-02: Q-M0204 never moved
        fill(self.root, self.when, 1)
        row, _ = taskqueue.add_row(self.root, "task", "G-M0127 T-01 %s: free a held gap row, or plan the wait as a task, so this task no longer waits"
                                   % gapfeed.BLOCKED_WORD, "x", self.when, True)
        self.assertTrue(gl._row_of_module(row, "Shadow mode"), "a module must not hide it from goal creation")
        gap = [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title][0]
        self.assertTrue(gl._gap_first(row))
        self.assertTrue(gl._gap_first(gap))

    def test_the_merge_line_is_said_once_across_passes(self):  # `Q-M0204 row` x11
        said = []
        with mock.patch.object(gapfeed, "say", said.append):
            gapfeed.feed_blocked(self.root, "G-M0127", "T-01", self.when)
            for _ in range(5):
                gapfeed.feed_blocked(self.root, "G-M0128", "T-01", self.when)
        self.assertEqual(len([x for x in said if "already asks" in x]), 1, said)


class Aging(DeadlockFixed):
    def sweep(self, now):
        said = []
        gl.park_stale_rows(gl.make_ctx(self.root, out=said.append, now=now))
        return said

    def test_a_row_goal_creation_has_not_reached_does_not_age(self):  # S3-03: 11 rows parked before a plan was tried
        fill(self.root, self.when, 5)
        for i in range(2 * gapfeed.PASSES_BEFORE_PARK):
            self.sweep(T0 + i * (gapfeed.PASS_S + 10))
        left = [r.id for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]
        self.assertEqual(len(left), 5 - gapfeed.DELIVER_WINDOW + 0, "the rows in front are parked, the rows behind wait unaged")
        # the rows behind move to the front and then park too: nothing starves, nothing is held for ever
        for i in range(3 * gapfeed.PASSES_BEFORE_PARK):
            self.sweep(T0 + 10_000 + i * (gapfeed.PASS_S + 10))
        self.assertEqual([r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title], [])

    def test_the_stale_row_behind_the_window_keeps_its_lease_clean(self):
        fill(self.root, self.when, 5)
        self.sweep(T0)
        self.sweep(T0 + 10 * gapfeed.LEASE_S)  # far later: the rows in front lapse by the lease, the rows behind were never delivered and keep a clean lease
        self.assertEqual(len([r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]), 5 - gapfeed.DELIVER_WINDOW)

    def test_the_cannot_move_line_is_said_once_for_a_state(self):  # `Vote skipped` x12
        said = []
        gapfeed.say_cannot_move_once(self.root, "G-M0119", "T-01", said.append)
        gapfeed.say_cannot_move_once(self.root, "G-M0119", "T-01", said.append)
        self.assertEqual(len(said), 1, said)
        fill(self.root, self.when, 1)
        gapfeed.say_cannot_move_once(self.root, "G-M0119", "T-01", said.append)
        self.assertEqual(len(said), 2, "a changed state is said again")


if __name__ == "__main__":
    import unittest
    unittest.main()
