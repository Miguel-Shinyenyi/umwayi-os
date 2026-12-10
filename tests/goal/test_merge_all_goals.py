"""G-0061 T-01: a goal run records the merged tasks of every goal under the root, not only the goal it runs.

The supervisor runs for real (`goalrun.supervise`) in a temporary git repo, as in tests/goal/test_stacked_tasks.py.
"""

import unittest

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class MergeAllGoalsTests(StartCase):
    def put(self, goal, task, state, reason, tip):
        t = gs.read_task(self.root, goal, task)
        t["state"], t["reason"], t["tip"] = state, reason, tip
        gs.write_task(self.root, goal, task, t)

    def two_goals(self):
        """Goal one holds a failed task (so its run starts no child); goal two holds one task in review."""
        first = self.approved(1)
        second = self.approved(1)
        self.assertNotEqual(first, second)
        self.put(first, "T-01", "failed", "builder", "")
        return first, second

    def main_tip(self):
        return rs.git(self.root, "rev-parse", "main")

    def run_first(self, first):
        self.make_env([])
        return gr.supervise(self.env, first)

    def merged_entries(self, goal, task):
        return [e for e in self.logbook_kinds() if goal in e and f"task {task}" in e and "merged" in e]

    def test_one_run_of_the_first_goal_records_a_merged_task_of_the_second(self):
        first, second = self.two_goals()
        self.put(second, "T-01", "in review", "checked", self.main_tip())
        self.run_first(first)
        self.assertEqual(self.state(second, "T-01"), "merged")
        self.assertEqual(len(self.merged_entries(second, "T-01")), 1)
        self.assertEqual(self.state(first, "T-01"), "failed")  # the first goal's own task is untouched
        self.assert_no_child()

    def test_a_merged_task_of_the_runs_own_goal_is_recorded_exactly_once(self):
        first, second = self.two_goals()
        self.put(first, "T-01", "in review", "checked", self.main_tip())
        self.run_first(first)
        self.assertEqual(self.state(first, "T-01"), "merged")
        self.assertEqual(len(self.merged_entries(first, "T-01")), 1)

    def test_a_task_that_is_not_merged_is_not_recorded_as_merged(self):
        first, second = self.two_goals()
        rs.git(self.root, "checkout", "-q", "-b", "side")
        (self.root / "side.txt").write_text("side\n", encoding="utf-8")
        rs.git(self.root, "add", "side.txt")
        rs.git(self.root, "commit", "-q", "-m", "side work")
        side = rs.git(self.root, "rev-parse", "HEAD")
        rs.git(self.root, "checkout", "-q", "main")
        self.put(second, "T-01", "in review", "checked", side)
        self.run_first(first)
        self.assertEqual(self.state(second, "T-01"), "in review")
        self.assertEqual(self.merged_entries(second, "T-01"), [])


if __name__ == "__main__":
    unittest.main()
