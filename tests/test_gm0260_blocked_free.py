"""G-M0138: a task blocked by full gap rows frees the oldest held row that no goal works on, so the wait ends instead of
only queuing the blocked row. The new free step closes a held gap row whose goals are all refused, stopped, parked, ghost
or halted. A row whose goal still plans, runs or has merged is never closed. Method copied from a job queue with a
dead letter queue (Sidekiq, SQS): a parked job releases its worker slot so waiting jobs can run."""
import os
import unittest
from pathlib import Path
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, goal as gl, goalstate as gs, taskqueue


class BlockedFreeTests(Deadlock):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)  # the driver sets UMWAYI_CLAIM=1, and a claim needs a remote
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("UMWAYI_CLAIM", None)

    def row_with_stopped_goal(self):
        """One held gap row whose goal is stopped, so no goal of it still works on it."""
        fill(self.root, self.when, 1)
        row = [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title][0]
        text = "Plan the queue task %s: %s" % (row.id, row.title)
        goal = gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=self.clock())
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))
        return row

    def row_with_ghost_goal(self):
        """One held gap row whose goal just started and made no plan (ghost)."""
        fill(self.root, self.when, 1)
        row = [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title][0]
        text = "Plan the queue task %s: %s" % (row.id, row.title)
        gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=self.clock())
        return row

    def test_free_stalled_row_closes_a_stopped_row(self):
        row = self.row_with_stopped_goal()
        result = gl.free_stalled_row(self.root, self.when)
        self.assertEqual(result, row.id, "the stopped row is closed")
        self.assertIsNone(taskqueue.find_open(self.root, "task", row.title), "the row is closed")

    def test_free_stalled_row_closes_a_ghost_row(self):
        row = self.row_with_ghost_goal()
        result = gl.free_stalled_row(self.root, self.when)
        self.assertEqual(result, row.id, "the ghost row is closed")
        self.assertIsNone(taskqueue.find_open(self.root, "task", row.title), "the row is closed")

    def test_free_stalled_row_leaves_rows_with_no_goal_alone(self):
        fill(self.root, self.when)  # all rows held, none have a goal
        result = gl.free_stalled_row(self.root, self.when)
        self.assertIsNone(result, "no row is closed when none has a goal")
        self.assertEqual(len([r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]), gapfeed.MAX_OPEN)

    def test_free_stalled_row_never_closes_a_row_whose_goal_is_approved(self):
        fill(self.root, self.when, 1)
        row = taskqueue.open_tasks(self.root)[0]
        text = "Plan the queue task %s: %s" % (row.id, row.title)
        goal = gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=self.clock())
        gs.write_goal(self.root, goal, dict(gs.read_goal(self.root, goal), approved=True))
        self.assertIsNone(gl.free_stalled_row(self.root, self.when))
        self.assertIsNotNone(taskqueue.find_open(self.root, "task", row.title), "the row stays open")

    def test_the_wait_is_handed_once_the_free_step_closes_a_stalled_row(self):
        fill(self.root, self.when)
        row = taskqueue.open_tasks(self.root)[0]
        text = "Plan the queue task %s: %s" % (row.id, row.title)
        goal = gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=self.clock())
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))
        waiter = self.new_wait()
        for _ in range(gapfeed.MAX_FULL_PASSES - 1):
            self.assertTrue(self.hand(waiter))
            self.assertIsNotNone(taskqueue.find_open(self.root, "task", row.title), "the row is kept until the passes are used")
            self.assertIsNone(gl.handled_gap(self.root, waiter, "T-01", "fix_cap"))
        self.assertTrue(self.hand(waiter), self.out)
        self.assertIsNone(taskqueue.find_open(self.root, "task", row.title), "the stalled row was freed")
        self.assertIsNotNone(gl.handled_gap(self.root, waiter, "T-01", "fix_cap"), "the blocked task's row is fed")


if __name__ == "__main__":
    unittest.main()
