"""G-0658 (e2e30 read1 #3): "task T-02 is failed (scope), so goal G is halted. Nothing queued can start past it. Nothing more of it starts."
read as a stop of every goal and said the same thing twice. The line now says what is halted and that the other goals go on. Fakes only."""
import unittest
from unittest import mock

from tests.goal import test_goal_loop_all as ta
from umwayi import goalloop


class HaltLine(ta.AllCase):
    def test_the_halted_line_names_only_the_goal_and_says_the_others_go_on(self):
        goal = self.g_ready(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "scope")
        with mock.patch.object(goalloop, "_release_uncounted"):  # G-0715i: this fake task ends in free restarts (no_branch); the test pins the halt line of the first pass, not the restarts
            self.loop_all()
        lines = [l for l in self.out if "is halted" in l]
        self.assertEqual(len(lines), 1, self.out)
        self.assertNotIn("Nothing queued can start past it", lines[0])
        self.assertNotIn("Nothing more of it starts", lines[0])
        # G-0686c (R2-09): a failed task with fix tries left says its fix try starts, not "nothing more starts" (the loop starts that try seconds later)
        self.assertIn(f"no later task of goal {goal} starts before it ends, and the other goals go on.", lines[0])
        self.assertNotIn("Nothing more of goal", lines[0])


if __name__ == "__main__":
    unittest.main()
