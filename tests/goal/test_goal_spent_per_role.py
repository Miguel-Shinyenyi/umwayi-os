"""G-0474: the goal report prints the measured spend of a task per role, read only, and nothing when none is kept."""
import unittest

from umwayi import goal


class SpentPerRoleTests(unittest.TestCase):
    def test_a_task_with_measured_roles_prints_one_line(self):
        t = {"measured_uu": {"builder": 90, "tester": None, "check": 12}}
        self.assertEqual(goal._measured_line(t), ["- Spent per role: builder 90 UU, tester unmeasured, check 12 UU"])

    def test_a_task_with_no_measured_spend_prints_nothing(self):
        self.assertEqual(goal._measured_line({}), [])
        self.assertEqual(goal._measured_line({"measured_uu": {}}), [])
        self.assertEqual(goal._measured_line({"measured_uu": "x"}), [])


if __name__ == "__main__":
    unittest.main()
