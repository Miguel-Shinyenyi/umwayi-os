"""G-0603: the class docstring is the first statement, so the run classes carry one (the attribute sits below it)."""
import unittest

from umwayi import goalcombine, goalrun


class ClassDocstringTests(unittest.TestCase):
    def test_each_run_class_has_a_docstring(self):
        for cls in (goalcombine._CombinedTester, goalrun._Run, goalrun._FixRun, goalrun._PlanRun):
            self.assertTrue((cls.__doc__ or "").strip(), cls.__name__)

    def test_the_cap_attributes_are_kept(self):
        self.assertTrue(goalrun._Run.ENDS_AT_TASK_CAP)
        for cls in (goalcombine._CombinedTester, goalrun._FixRun, goalrun._PlanRun):
            self.assertFalse(cls.ENDS_AT_TASK_CAP, cls.__name__)


if __name__ == "__main__":
    unittest.main()
