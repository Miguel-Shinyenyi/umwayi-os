"""G-0501 (e2e thirteen): a loop started with 732 s left began a task build at once and the build was cut. With fewer than
MIN_BUILD_START_S left before the loop's deadline no task build starts; the loop says so once and does its cheap steps."""
import os
import unittest
from unittest import mock

from tests.goal import test_loop_one_waiting as tw
from umwayi import goalloop


class NoBuildStartTests(tw.WaitingCase):
    def setUp(self):
        super().setUp()
        self.open_prs = []
        self.now_s = [0.0]
        for p in (mock.patch.object(goalloop, "_mono", lambda: self.now_s[0]),
                  mock.patch.dict(os.environ, {}, clear=False)):
            p.start()
            self.addCleanup(p.stop)

    def lines(self):
        return [x for x in self.out if x.startswith("Loop: no new build starts")]

    def test_constant(self):
        self.assertEqual(goalloop.MIN_BUILD_START_S, 420)  # G-0694a: 900 before (e2e35: builds took 51 to 403 s)

    def test_400_s_left_starts_no_build_and_says_it_once(self):
        os.environ[goalloop.LEFT_ENV] = "400"  # G-0694a: below the 420 s floor
        goal = self.g_ready(2)
        self.assertEqual(self.loop(goal, passes=3), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertEqual(self.lines(), ["Loop: no new build starts, 400 s left, a build needs at least 420 s"])

    def test_enough_time_left_starts_the_build(self):
        os.environ[goalloop.LEFT_ENV] = "1200"
        goal = self.g_ready(2)
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertEqual(self.lines(), [])

    def test_no_word_from_the_driver_changes_nothing(self):
        os.environ.pop(goalloop.LEFT_ENV, None)
        goal = self.g_ready(2)
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_the_seconds_left_fall_with_the_clock(self):
        os.environ[goalloop.LEFT_ENV] = "1000"
        goalloop._BEGUN[0], goalloop._BEGUN[1] = goalloop._left_from_env(), 0.0
        self.now_s[0] = 150.0
        self.assertEqual(goalloop._build_left(), 850)


if __name__ == "__main__":
    unittest.main()
