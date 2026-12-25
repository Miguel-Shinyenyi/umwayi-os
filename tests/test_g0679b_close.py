"""G-0679b (RB5, RB12): `rowpass` has no parallel planner and a folder entry covers its files, `goal._next_row` leaves out the rows of
`_BATCH_SKIP`, and goals that wait on files are left out of the ready count and counted again after the holder merges. Fakes only."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from umwayi import goal as gl, goalloop, rowpass


class Row:
    def __init__(self, rid):
        self.id, self.title = rid, "plain row " + rid


class RowpassTests(unittest.TestCase):
    def test_a_folder_entry_covers_the_files_under_it(self):
        files = {"A": {"umwayi/"}, "B": {"umwayi/goal.py"}, "C": {"tests/t.py"}, "D": {"x/y.py"}}
        self.assertEqual(rowpass.batch(list("ABC"), files.get, 9), (["A", "C"], ["B"]))
        self.assertEqual(rowpass.batch(list("BC"), files.get, 9, busy={"umwayi/"}), (["C"], ["B"]))
        self.assertEqual(rowpass.batch(list("D"), files.get, 9, busy={"x/"}), ([], ["D"]))

    def test_there_is_no_parallel_planner(self):
        self.assertFalse(hasattr(rowpass, "run_batch"))


class NextRowSkip(unittest.TestCase):
    def pick(self, skip):
        ctx = SimpleNamespace(root=Path("/nowhere"), when="t", say=lambda *a: None)
        rows = [Row("Q-1"), Row("Q-2"), Row("Q-3")]
        with mock.patch.object(gl, "_row_goals", return_value={}), \
                mock.patch.object(gl.taskqueue, "open_tasks", return_value=rows), \
                mock.patch.object(gl, "_main_module", return_value=None), \
                mock.patch.object(gl, "_say_row_order"), \
                mock.patch.object(gl, "_already_on_main", return_value=""), \
                mock.patch.object(gl.taskqueue, "asks_the_owner", return_value=False):
            if skip is not None:
                gl._BATCH_SKIP[str(ctx.root)] = skip
            try:
                return gl._next_row(ctx)
            finally:
                gl._BATCH_SKIP.pop(str(ctx.root), None)

    def test_rows_in_the_skip_set_are_not_returned(self):
        self.assertEqual(self.pick(None).id, "Q-1")
        self.assertEqual(self.pick({"Q-1"}).id, "Q-2")
        self.assertEqual(self.pick({"Q-1", "Q-2"}).id, "Q-3")
        self.assertIsNone(self.pick({"Q-1", "Q-2", "Q-3"}))
        self.assertEqual(gl._BATCH_SKIP, {})


class ReadyCountLeavesOutFileStuck(unittest.TestCase):
    """Two approved goals each hold a free queued task. G-1 waits on files of a goal that is busy; it is not ready until that goal merges."""

    def count(self, busy):
        ctx = SimpleNamespace(root="/nonexistent")
        task = {"dropped": False, "state": "queued"}
        hold = ("G-9", "T-01", ["a.py"]) if busy else None

        def conflict(root, name, t, b=None):
            return hold if name == "G-1" else None
        with mock.patch.multiple(
                goalloop,
                gs=mock.Mock(list_goals=lambda r: ["G-1", "G-2"], read_goal=lambda r, n: {"approved": True, "stopped": False},
                             list_tasks=lambda r, n: ["T-01"], read_task=lambda r, n, i: task, task_free=lambda r, n, t: True),
                gr=mock.Mock(next_queued=lambda r, n: "T-01", start_past=lambda r, n, t: (True, "")),
                goalfiles=mock.Mock(busy_files=lambda r, g: [("a.py", "G-9", "T-01")] if busy else [], conflict=conflict,
                                    earlier_conflict=lambda *a: None)), \
                mock.patch.object(goalloop, "_over_budget", return_value=None), \
                mock.patch.object(goalloop, "_waiting_plan_count", return_value=0):
            return goalloop._runnable_goal_count(ctx), goalloop._ready_total(ctx)

    def test_stuck_goal_is_left_out_and_counted_again_after_the_holder_merges(self):
        self.assertEqual(self.count(busy=True), (1, 1))
        self.assertEqual(self.count(busy=False), (2, 2))


if __name__ == "__main__":
    unittest.main()
