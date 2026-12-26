"""G-0514 (e2e fourteen): a fix try started in the second the drain came, with the slice used up, and was cut. No builder
starts when fewer than MIN_BUILD_START_S seconds are left or the loop was asked to end: the picked task build, a fix try of
the loop and a CI repair builder share `goalloop.build_may_start`. A try that was not started is not used."""
import os
import unittest
from unittest import mock

from tests.goal import test_loop_one_waiting as tw
from umwayi import goalci, goalloop


class NoFixStartTests(tw.WaitingCase):
    def setUp(self):
        super().setUp()
        self.now_s = [0.0]
        for p in (mock.patch.object(goalloop, "_mono", lambda: self.now_s[0]),
                  mock.patch.dict(os.environ, {}, clear=False)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(goalloop._DRAIN.clear)
        self.addCleanup(lambda: goalloop._BEGUN.__setitem__(0, None))

    def failed(self):
        goal = self.g_ready(1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "tests")
        return goal

    def retry(self, fixed):
        with mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: fixed.append((g, t))):
            return self.loop_all(passes=3)

    def test_a_fix_try_does_not_start_with_300_s_left_and_the_line_is_said_once(self):
        os.environ[goalloop.LEFT_ENV] = "300"  # G-0694a: the floor is 420 s (was 900)
        self.failed()
        fixed = []
        self.retry(fixed)
        self.assertEqual(fixed, [])
        lines = [x for x in self.out if x.startswith("Loop: no fix try starts, 300 s left")]
        self.assertEqual(lines, ["Loop: no fix try starts, 300 s left, a build needs at least 420 s"])
        self.assertNotIn("starts by itself", self.text())

    def test_enough_time_left_starts_the_fix_try(self):
        os.environ[goalloop.LEFT_ENV] = "1200"
        goal = self.failed()
        fixed = []
        self.retry(fixed)
        self.assertEqual(fixed, [(goal, "T-01")])

    def test_a_drain_before_the_fix_try_stops_it(self):
        self.failed()
        goalloop._DRAIN.set()
        fixed, st = [], goalloop._State()
        st.begin()
        with mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: fixed.append((g, t))):
            self.assertFalse(goalloop._retry_failed(self.ctx([]), goalloop.ALL, st))
        self.assertEqual(fixed, [])
        self.assertEqual(st.held, set())  # not used: a later pass or loop may try it
        self.assertTrue(any("no fix try starts" in x for x in st.now))

    def test_the_ci_repair_builder_does_not_start_near_the_end(self):
        os.environ[goalloop.LEFT_ENV] = "100"
        goalloop._BEGUN[0], goalloop._BEGUN[1] = goalloop._left_from_env(), 0.0
        said, held, out = set(), set(), []
        with mock.patch.object(goalci.gr, "run_fix_try") as run:
            r = goalci._second_failure(self.ctx([]), out.append, held, said, "gh", "o/r", "G-0001", "T-01", 7, "b", "h",
                                       {"databaseId": 1, "attempt": 2}, [], 120)
            goalci._second_failure(self.ctx([]), out.append, held, said, "gh", "o/r", "G-0001", "T-01", 7, "b", "h",
                                   {"databaseId": 1, "attempt": 2}, [], 120)
        self.assertFalse(r)
        run.assert_not_called()
        self.assertEqual(held, set())
        self.assertEqual(out, ["Loop: no fix try starts, 100 s left, a build needs at least 420 s"])

    def test_a_try_cut_by_a_signal_is_not_counted_as_failed(self):
        goal = self.failed()
        cut = mock.Mock(exit=2, word="signal_received", state="failed", reason="signal", )
        with mock.patch.object(goalloop.gr, "run_fix_try", return_value=cut):
            code = goalloop.gl.fix_run(self.ctx([]), goal, "T-01")
        self.assertEqual(code, goalloop.NO)
        text = " ".join(self.err)
        self.assertIn("no fix try of task T-01 of goal", text)
        self.assertIn("Fix tries: 0 (0 failed)", text)


if __name__ == "__main__":
    unittest.main()
