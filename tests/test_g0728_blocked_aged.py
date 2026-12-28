"""G-M0170 T-01: the aged-row sweep also closes a `gap_rows_blocked` row whose named task is merged or dropped. Planted root; only the task read is stood in."""
from __future__ import annotations

import dataclasses
import os
from unittest import mock

from tests.test_g0525_stuck_tasks import Stuck
from umwayi import gapfeed, goal as gl, taskqueue

BLOCKED = "G-M0089 T-01 %s: free a held gap row, or plan the wait as a task, so this task no longer waits" % gapfeed.BLOCKED_WORD
PARKED = "G-M0089 T-01%sfix_cap: the task is stuck" % gapfeed.MARK


class BlockedRows(Stuck):
    def add(self, text):
        row, _added = taskqueue.add_row(self.root, "task", text, "Plan this gap as a task.", self.when, True)
        return row

    def sweep(self, **state):
        task = dict({"state": "queued", "dropped": False}, **state)
        ctx = dataclasses.replace(self.qctx(), now=1000)
        with mock.patch.object(gl.gs, "read_task", lambda root, g, t: task), mock.patch.dict(os.environ, {"UMWAYI_SLICE_SECONDS": "100"}):
            return gl.park_aged_rows(ctx)

    def open_ids(self):
        return [r.id for r in taskqueue.open_tasks(self.root)]

    def reasons(self):
        return [line for line in self.said if gapfeed.MERGED_WORD in line]

    def test_a_blocked_row_of_a_merged_task_is_closed(self):
        row = self.add(BLOCKED)
        self.assertEqual(self.sweep(state="merged"), [row.id])
        self.assertNotIn(row.id, self.open_ids())
        self.assertTrue(self.reasons(), self.said)

    def test_a_blocked_row_of_a_dropped_task_is_closed(self):
        row = self.add(BLOCKED)
        self.assertEqual(self.sweep(dropped=True), [row.id])
        self.assertNotIn(row.id, self.open_ids())
        self.assertTrue(self.reasons(), self.said)

    def test_a_blocked_row_of_a_waiting_task_younger_than_the_limit_stays_open(self):
        row = self.add(BLOCKED)
        self.assertEqual(self.sweep(), [])
        self.assertIn(row.id, self.open_ids())

    def test_a_parked_as_row_of_a_merged_task_is_still_closed(self):
        row = self.add(PARKED)
        self.assertEqual(self.sweep(state="merged"), [row.id])
        self.assertNotIn(row.id, self.open_ids())
        self.assertTrue(self.reasons(), self.said)
