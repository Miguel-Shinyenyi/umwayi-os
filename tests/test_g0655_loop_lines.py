"""G-0655 (C4): loop lines. A task run ends with a line that says how long it took; a blocked wait says what ends it; the report in shadow mode is three lines. Fakes only."""
import unittest
from unittest import mock

from tests.goal import test_goal_loop_all as ta
from umwayi import goal as gl, goalloop


class RunEndLine(ta.AllCase):
    def test_a_started_task_ends_with_the_seconds_it_took(self):
        """e2e30 read2 N17: a whole 4 minute task run was logged at one second."""
        self.g_ready(1)
        self.publishing = False
        self.assertEqual(self.loop_all(passes=1), 0, self.err)
        ended = [line for line in self.out if "run ended after" in line]
        self.assertEqual(len(ended), 1, self.out)
        self.assertRegex(ended[0], r"^Loop: goal G-\d+ task T-01 run ended after \d+ s: in review")


class ShortReport(unittest.TestCase):
    def test_three_lines_with_the_title_the_state_and_the_file(self):
        """e2e30 read2 N18: a 38 line 'draft for you' report for no reader."""
        lines = ["# Report of goal G-0001", "", "Goal (5 characters, the owner's text): x", "", "State: waiting. Guide g, builder b, tester t."] + ["- more"] * 30
        short = gl.short_report(lines, "G-0001")
        self.assertEqual(len(short), 3)
        self.assertEqual(short[0], "# Report of goal G-0001")
        self.assertTrue(short[1].startswith("State: waiting."))
        self.assertIn(".umwayi/goals/G-0001/report.md", short[2])
        self.assertIn("umwayi goal report G-0001", short[2])


if __name__ == "__main__":
    unittest.main()
