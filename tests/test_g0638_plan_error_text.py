"""G-0638 (R6, e2e29): "Loop: no plan was made. a value of the change is outside its pattern" named no field, value or goal.
The GoalError names the goal and the field, and the loop adds one queue row for it through the gap mechanism. Fakes only."""
import tempfile
import unittest
from pathlib import Path

from umwayi import gapfeed, goalstate as gs, taskqueue


class FieldNameTests(unittest.TestCase):
    def test_a_bad_agent_name_is_named(self):
        with self.assertRaises(ValueError) as cm:
            gs.plan_refused_entry("2026-12-25 03:55", "G-M0114", "U Bad Name", "scope")
        self.assertIn("name 'U Bad Name' is outside its pattern", str(cm.exception))

    def test_a_bad_word_is_named(self):
        with self.assertRaises(ValueError) as cm:
            gs.plan_refused_entry("2026-12-25 03:55", "G-M0114", "u-judge", "not_the_goal")
        self.assertIn("word 'not_the_goal'", str(cm.exception))

    def test_a_bad_goal_id_is_named(self):
        with self.assertRaises(ValueError) as cm:
            gs.plan_refused_entry("2026-12-25 03:55", "goal-7", "u-judge", "scope")
        self.assertIn("g id 'goal-7'", str(cm.exception))

    def test_a_long_value_is_cut(self):
        with self.assertRaises(ValueError) as cm:
            gs.plan_refused_entry("2026-12-25 03:55", "G-M0114", "x" * 90 + "!", "scope")
        self.assertLess(len(str(cm.exception)), 120)

    def test_the_goal_error_names_goal_and_task(self):
        e = gs.pattern_error(ValueError("name 'X' is outside its pattern"), "G-M0114", "T-01")
        self.assertIsInstance(e, gs.GoalError)
        self.assertIn("goal G-M0114 task T-01", str(e))
        self.assertIn("name 'X'", str(e))


class RowTests(unittest.TestCase):
    def test_a_plan_value_error_queues_one_row_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = gapfeed.feed_plan(root, "G-M0114", "plan_value", "2026-12-25")
            again = gapfeed.feed_plan(root, "G-M0114", "plan_value", "2026-12-25")
            self.assertIsNotNone(first)
            self.assertIsNone(again)
            rows = taskqueue.open_tasks(root)
            self.assertEqual(len(rows), 1)
            self.assertIn("G-M0114 plan parked as plan_value", rows[0].title)

    def test_a_bad_goal_id_adds_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(gapfeed.feed_plan(Path(tmp), "nope", "plan_value", "2026-12-25"))


class LoopTextTests(unittest.TestCase):
    def test_the_loop_text_names_the_goal_and_adds_the_row(self):
        from types import SimpleNamespace
        from unittest import mock

        from umwayi import goalloop
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(root=Path(tmp), when="2026-12-25")
            err = gs.pattern_error(ValueError("name 'X Y' is outside its pattern"), "G-M0114")
            with mock.patch.object(goalloop.gs, "list_goals", return_value=["G-M0114"]):
                text = goalloop._plan_error_text(ctx, err, set(), None)
            self.assertIn("goal G-M0114", text)
            self.assertIn("name 'X Y'", text)
            self.assertEqual(len(taskqueue.open_tasks(Path(tmp))), 1)

    def test_another_error_is_unchanged_and_adds_no_row(self):
        from types import SimpleNamespace

        from umwayi import goalloop
        with tempfile.TemporaryDirectory() as tmp:
            ctx = SimpleNamespace(root=Path(tmp), when="2026-12-25")
            self.assertEqual(goalloop._plan_error_text(ctx, ValueError("a disk is full"), set(), None), "a disk is full")
            self.assertEqual(taskqueue.open_tasks(Path(tmp)), [])


if __name__ == "__main__":
    unittest.main()
