"""E36-17 / Q-1480 (g0706e): lane lines and a free lane for a ready fix try.

e2e36 and e2e37: two goals at once with three build loops, and no line said which lane was busy with what. Now each lane says
`Lane build-N: goal G task T started` and `Lane build-N: goal G task T ended (S s)` for a build and for a fix try, and three loops start
three pieces of work when three disjoint goals and three failed goals with a fix try ready exist. Flow place: tasks built in parallel,
unrelated goals fill every loop. Real loop passes on a planted root; only the helpers are made up."""
from __future__ import annotations

import os
import re
import unittest
from unittest import mock

from tests.test_g0564_cross_goal import GoalLoopCase
from umwayi import goalloop
from umwayi import goalstate as gs


class Lanes(GoalLoopCase):
    def lane_pass(self, lane):
        """One pass of one loop named `lane`: the loop runs its own passes with its own state, as the driver's loops do."""
        with mock.patch.dict(os.environ, {goalloop.LOOP_ENV: lane, goalloop.LANE_ENV: "build"}):
            return self.loop_all(passes=1)

    def hold(self, goal, task):
        """The lane keeps the lock of its task while it works, as a supervisor does, so no other lane takes the same task."""
        lock = gs.task_lock(self.root, goal, task)
        lock.__enter__()
        self.addCleanup(lock.__exit__, None, None, None)

    def running_fix(self, ctx, goal, task):
        self.fix_started.append((goal, task))
        self.move(goal, task, "running", "start", fix_try=True)
        self.hold(goal, task)

    def failed_goal(self):
        goal = self.disjoint()
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        return goal

    def setUp(self):
        super().setUp()
        self.fix_started = []
        self.ending = "running"
        patch = mock.patch.object(goalloop.gl, "fix_run", self.running_fix)
        patch.start()
        self.addCleanup(patch.stop)

    def fake_supervise(self, env, goal):
        # a build that is still going when the slice looks again: the lane stays busy
        from umwayi import goalrun as gr
        task = gr.next_queued(self.root, goal)
        if task is None:
            return gr.Outcome(0, "in review", "checked", "waiting")
        self.started.append((goal, task))
        self.move(goal, task, "running", "start")
        self.hold(goal, task)
        return gr.Outcome(0, "running", "start", "in_review")

    def test_three_loops_start_three_pieces_of_work_with_three_goals_and_three_failed_goals(self):
        builds = [self.disjoint() for _ in range(3)]
        fails = [self.failed_goal() for _ in range(3)]
        for lane in ("build-1", "build-2", "build-3"):
            self.assertEqual(self.lane_pass(lane), 0, self.err)
        work = {*self.started, *self.fix_started}
        self.assertEqual(len(work), 3, (self.started, self.fix_started))
        self.assertEqual(len({goal for goal, _t in work}), 3)
        self.assertTrue({goal for goal, _t in work} <= set(builds + fails))

    def test_a_free_lane_takes_a_ready_fix_try_while_the_goals_wait_on_a_file(self):
        first, second = self.g_ready(1), self.g_ready(1)  # the same plan files: the second waits for the first
        self.to_review(first, "T-01")
        failed = self.failed_goal()
        self.lane_pass("build-1")
        self.assertEqual(self.fix_started, [(failed, "T-01")])

    def test_each_lane_says_which_goal_and_task_it_started(self):
        self.disjoint()
        self.lane_pass("build-2")
        (goal, task), = self.started
        self.assertIn(f"Lane build-2: goal {goal} task {task} started", self.out)

    def test_each_lane_says_how_long_a_build_took(self):
        self.disjoint()
        self.lane_pass("build-2")
        (goal, task), = self.started
        self.assertEqual(len([l for l in self.out if re.fullmatch(rf"Lane build-2: goal {goal} task {task} ended \(\d+ s\)", l)]), 1, self.out)

    def test_a_fix_try_has_both_lane_lines(self):
        failed = self.failed_goal()
        self.lane_pass("build-3")
        self.assertIn(f"Lane build-3: goal {failed} task T-01 started", self.out)
        self.assertEqual(len([l for l in self.out if re.fullmatch(rf"Lane build-3: goal {failed} task T-01 ended \(\d+ s\)", l)]), 1, self.out)

    def test_a_loop_with_no_name_says_no_lane_line(self):
        self.disjoint()
        self.loop_all(passes=1)
        self.assertEqual([l for l in self.out if l.startswith("Lane ") and "started" in l], [])


if __name__ == "__main__":
    unittest.main()
