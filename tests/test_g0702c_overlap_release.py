"""G-0702c (E36-50, E36-39): a task that failed twice in a row holds no file line, and the wait line is said once.

e2e36 07:41 to 07:52: G-M0128 failed again and again (tool block, tester usage_limit, builder usage_limit). Its running state held
`umwayi/gapfeed.py` for 11 minutes, so G-M0067, G-M0121, G-M0127 and G-M0109 waited, and the same four wait lines were said each pass.
Flow place: goals in order by shared files. The earlier goal holds, but a goal that cannot finish must not hold the line."""
import unittest
import unittest.mock

from tests.test_g0564_cross_goal import GoalLoopCase
from umwayi import goalfiles, goalloop


class ReleaseCase(GoalLoopCase):
    def fail_twice_and_run_again(self, goal, task="T-01"):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "failed", "builder")
        self.move(goal, task, "running", "start", fix_try=True)
        self.move(goal, task, "failed", "builder")
        self.move(goal, task, "running", "start", fix_try=True)


class FileLine(ReleaseCase):
    def pick(self):
        """The pick of the loop for a free lane: (pick, state). The supervisor lock recovery of a whole loop is not in this test."""
        st = goalloop._State()
        return goalloop._guarded_pick(self.ctx(), st, None, ()), st

    def test_a_running_task_that_failed_twice_holds_no_line(self):
        first, second, third = self.g_ready(1), self.g_ready(1), self.g_ready(1)  # the same plan files
        self.fail_twice_and_run_again(first)
        self.assertEqual(goalfiles.failed_streak(self.root, first, "T-01"), 2)
        self.assertEqual([b for b in goalfiles.busy_files(self.root, None) if b[1] == first], [])  # old code: the files of `first` are busy
        picked, st = self.pick()
        self.assertEqual(picked, (second, "T-01"))  # old code: None, every later goal waits on the failing goal
        self.assertTrue(any(f"goal {first} task T-01 no longer holds the file line (2 failed runs in a row, 0 of them counted fix tries)" in o for o in self.out), self.out)
        self.assertEqual(self.lines("waits: its files overlap"), [])

    def test_a_task_that_failed_once_still_holds_its_line(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.move(first, "T-01", "running", "start")
        self.move(first, "T-01", "failed", "builder")
        self.move(first, "T-01", "running", "start", fix_try=True)
        self.assertEqual(goalfiles.failed_streak(self.root, first, "T-01"), 1)
        # Q-1445 (on purpose): a quiet running task is released after 10 minutes of the clock of goalfiles; the fixture clock is not the real one
        with unittest.mock.patch.object(goalfiles, "_clock", self.clock):
            self.assertTrue([b for b in goalfiles.busy_files(self.root, None) if b[1] == first])  # one failure: it holds
            picked, _st = self.pick()
        self.assertIsNone(picked)
        self.assertEqual(len(self.lines("waits: its files overlap")), 1)

    def test_a_task_that_passed_after_two_failures_holds_its_line_again(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.fail_twice_and_run_again(first)
        self.move(first, "T-01", "in review", "checked", branch="umwayi/g-0001-t-01", tip="b" * 40, spent_uu=10)
        self.assertEqual(goalfiles.failed_streak(self.root, first, "T-01"), 0)
        self.assertTrue([b for b in goalfiles.busy_files(self.root, None) if b[1] == first])

    def test_the_wait_line_for_one_blocker_is_said_once_in_a_run(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")  # a task in review holds its line as before
        st = goalloop._State()
        for _ in range(4):
            self.assertIsNone(goalloop._guarded_pick(self.ctx(), st, None, ()))
        self.assertEqual(len(self.lines("waits: its files overlap")), 1, self.out)  # old code: four lines


class LaneWidth(ReleaseCase):
    def test_three_lanes_all_start_when_three_goals_can_run_beside_a_failing_one(self):
        """E36-17 (Q-1425): 3 build loops, a failing goal on lane 1, two more goals: the lanes 2 and 3 must both get one."""
        first, second = self.g_ready(1), self.g_ready(1)  # the same plan files
        third = self.disjoint()
        self.fail_twice_and_run_again(first)  # lane 1 holds a fix try that fails again and again
        picks = []
        for _lane in (2, 3):
            picked = goalloop._guarded_pick(self.ctx(), goalloop._State(), None, ())
            picks.append(picked)
            if picked:
                self.move(picked[0], picked[1], "running", "start")
        self.assertEqual(picks, [(second, "T-01"), (third, "T-01")])  # old code: [(third, "T-01"), None], lane 3 idle
        self.assertEqual(len({goal for goal, _task in picks} | {first}), 3)  # three goals at once

    def test_a_fix_try_names_its_lane_in_both_lines(self):
        """E36-54: the fix try start and end lines carry the loop name as the build lines do."""
        import os
        from unittest import mock
        goal = self.g_ready(1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        c = self.ctx()
        with mock.patch.dict(os.environ, {goalloop.LOOP_ENV: "build-2"}), mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: None):
            goalloop._retry_failed(c, goal, goalloop._State())
        text = "\n".join(self.out)
        self.assertIn(f"Loop: goal {goal} task T-01 failed. Fix try 1 of 3 starts by itself, on the task's own branch. (loop build-2)", text)
        self.assertRegex(text, r"Loop: fix try 1 of goal G-0001 task T-01 ended after \d+ s\. \(loop build-2\)")


if __name__ == "__main__":
    unittest.main()
