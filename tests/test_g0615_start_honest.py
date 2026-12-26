"""G-0615: the start line is true, the report names a task with no builder run, the plan budget wording, the slice end."""
import types
import unittest

from deploy import driver
from umwayi import budget, goal, goalloop


class WordingTest(unittest.TestCase):
    def test_plan_budget_with_something_left_is_not_spent(self):
        line = budget.open_pass_text("plan", 20, 20, 600)
        self.assertIn("the plan budget is 20 UU and none of it has been used, less than the per-run cap of", line)  # G-0655: the line says 'less than the per-run cap', it never said 'under' it and then started with the cap
        self.assertNotIn("is spent", line)

    def test_plan_budget_at_zero_is_spent(self):
        self.assertIn("the plan budget is spent (0 UU left of 20 UU)", budget.open_pass_text("plan", 0, 20, 600))


class ReportTest(unittest.TestCase):
    def test_no_builder_run_says_so(self):
        line = goal._spent_line([], 100, 120)
        self.assertIn("no builder run yet", line)
        self.assertIn("planning run is under The goal", line)

    def test_a_builder_run_keeps_the_old_line(self):
        self.assertEqual(goal._spent_line([{"role": "builder"}], 13, 30), "- Spent: 13 of 30 UU")


class SliceEndTest(unittest.TestCase):
    def test_reasons_are_named(self):
        text = goalloop.slice_end_text(0, 747, 3, 2)
        self.assertEqual(text, "Slice end: no PR because: 3 task(s) wait for your answer at ask; 2 wait for gap rows")  # G-0652: holds first, no clock

    def test_plain_reason_when_nothing_is_known(self):
        self.assertEqual(goalloop.slice_end_text(0, None, 0, 0), "Slice end: no PR because: no task could start")


class PlanLaneTest(unittest.TestCase):
    def test_no_plan_when_no_build_can_start(self):
        notes = []
        st = types.SimpleNamespace(plan_held=[], note=lambda ctx, line: notes.append(line),
                                   note_once=lambda ctx, key, line: notes.append(line))
        old = goalloop._BEGUN[:]
        try:
            goalloop._BEGUN[0], goalloop._BEGUN[1] = 347, goalloop._mono()  # G-0694a: below the 420 s floor (was 747 under 900)
            got = goalloop._keep_ready(None, "G-0001", st)
        finally:
            goalloop._BEGUN[:] = old
        self.assertEqual(got, "skipped")
        self.assertTrue(notes and "no plan is made" in notes[0] and "no build could start" in notes[0])


class DriverTimeTest(unittest.TestCase):
    def test_build_time_ok(self):
        d = types.SimpleNamespace(mono=lambda: 1000.0, _slice_deadline=1300.0, slice_s=3600)  # G-0694a: the floor is 420 s now (was 900)
        self.assertFalse(driver.Driver.build_time_ok(d))
        d._slice_deadline = 1500.0
        self.assertTrue(driver.Driver.build_time_ok(d))
        d._slice_deadline = None
        self.assertTrue(driver.Driver.build_time_ok(d))
        d._slice_deadline, d.slice_s = 1747.0, 1000
        self.assertTrue(driver.Driver.build_time_ok(d))


if __name__ == "__main__":
    unittest.main()
