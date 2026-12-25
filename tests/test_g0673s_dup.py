"""G-0673 (Q-1325, owner 2026-12-25): near duplicate goals that share plan files are ordered by waiting on QUEUED tasks of the earlier
goal, not only on running or in review ones. A stable order (the lower goal id first) cannot form a cycle, as lock ordering in a
build system. Goals with files of their own still build side by side."""

import unittest

from tests.test_g0564_cross_goal import GoalLoopCase
from umwayi import goalfiles, goalloop
from umwayi import goalstate as gs


class EarlierQueuedTests(GoalLoopCase):
    def test_a_goal_waits_for_a_queued_task_of_an_earlier_goal_on_the_same_files(self):
        first, second = self.g_ready(1), self.g_ready(1)  # the same plan files, nothing started
        hit = goalfiles.earlier_conflict(self.root, second, "T-01")
        self.assertEqual(hit[:2], (first, "T-01"), hit)
        self.assertIn("umwayi/piece1.py", hit[2])

    def test_the_earlier_goal_never_waits_for_the_later_one(self):
        first, _second = self.g_ready(1), self.g_ready(1)
        self.assertIsNone(goalfiles.earlier_conflict(self.root, first, "T-01"))

    def test_goals_with_files_of_their_own_do_not_wait(self):
        self.disjoint()
        second = self.disjoint()
        self.assertIsNone(goalfiles.earlier_conflict(self.root, second, "T-01"))

    def test_a_merged_task_or_a_stopped_goal_of_the_earlier_goal_holds_nothing(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.assertEqual(self.call("stop", first), 0, self.err)
        self.assertIsNone(goalfiles.earlier_conflict(self.root, second, "T-01"))

    def test_a_halted_earlier_goal_with_a_failed_task_holds_nothing(self):
        first, second = self.g_ready(2), self.g_ready(1)
        self.move(first, "T-01", "running", "start")
        self.move(first, "T-01", "failed", "builder", spent_uu=10)
        self.assertIsNone(goalfiles.earlier_conflict(self.root, second, "T-01"))

    def test_the_start_block_says_the_rule_once_for_the_loop_run(self):
        first, second = self.g_ready(1), self.g_ready(1)
        st = goalloop._State()
        ctx = self.ctx()
        self.assertEqual(goalloop._start_block(ctx, st, second, "T-01", None), "files")
        self.assertEqual(goalloop._start_block(ctx, st, second, "T-01", None), "files")
        lines = self.lines("waits: its files overlap")
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith(f"Loop: goal {second} task T-01 waits: its files overlap goal {first} task T-01 ("), lines)
        self.assertIn("goals that share files build one after the other", lines[0])
        self.assertIsNone(goalloop._start_block(ctx, goalloop._State(), first, "T-01", None))

    def test_the_loop_starts_the_earlier_goal_first_and_the_later_one_after_the_merge(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.on_nap = lambda n: self.merge_next.append((first, "T-01"))
        self.assertEqual(self.loop_all(passes=3), 0, self.err)
        self.assertEqual(self.started, [(first, "T-01"), (second, "T-01")])


if __name__ == "__main__":
    unittest.main()
