"""G-0716r (E42-09, e2e42 G-M0163: `the plan of goal G-M0163 was refused (unlogged)` and nothing more): the real cause is printed."""
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goalrun as gr, goalstate as gs, rules

NOTE = "The logbook could not be written (another umwayi command (PID 5565, step check_writable, command agent) holds the lock). Nothing was logged."


class PlanUnlogged(cs.CmdCase):
    def test_e42_09_an_unlogged_plan_start_names_the_logbook_failure(self):
        refused = rules.Decision(rules.ASK, None, NOTE, [])
        with mock.patch.object(gr.rules, "check_and_log", return_value=(refused, False)):
            del self.err[:]
            code = self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [{"exit": 0}], "spend": 1}])
        self.assertEqual(code, 2, self.err)
        goal = gs.list_goals(self.root)[-1]
        self.assertIn(f"No: the plan of goal {goal} was refused (unlogged). The goal stays without packets; start a new goal.", self.err)
        self.assertIn(f"Refused plan of goal {goal}: the rules check of the plan start could not be logged: {NOTE}", self.err)


if __name__ == "__main__":
    unittest.main()
