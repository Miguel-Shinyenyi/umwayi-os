"""NEW-C-02 with Q-1442 (g0707b): `goalrun.END_ASK` stays set after the loop's end ask (SIGUSR1). A fix try that `goalloop._drain_hold` lets start after
the signal met a route pause or a usage pause and returned `signal` at once, so it ended queued. Rule: a build keeps being released by the end ask,
but a fix try that the drain hold started may wait out a pause up to the time left of the slice (`goalloop._build_left`), never beyond.
Real runs with fake helpers and a fake clock."""
import unittest
from unittest import mock

from tests.goal.test_usage_pause import PauseCase
from tests.test_g0706a_route_pause import Base, throttled
from umwayi import goalloop, goalrun as gr


class TheEndAskAndTheDrainHold(Base, PauseCase):
    def setUp(self):
        super().setUp()
        self.route_setup()
        self.addCleanup(lambda: getattr(gr, "_DRAIN_FIX", {}).update(left=None))

    def deadline_left(self, seconds):
        end = self.clock() + seconds
        return lambda: int(end - self.clock())

    def test_a_paused_build_is_released_by_the_end_ask(self):
        goal = self.approved(1)
        start = self.clock()
        gr.END_ASK.set()
        out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts())
        self.assertLess(self.clock() - start, 5, self.out)
        self.assertEqual((out.word, self.children.started()), ("signal_received", 1), out)

    def test_a_drain_held_fix_try_waits_out_the_pause_while_slice_time_is_left(self):
        goal = self.approved(1)
        start = self.clock()
        gr.END_ASK.set()
        with gr.drain_fix(self.deadline_left(900)):
            out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts())
        self.assertGreaterEqual(self.clock() - start, 60, self.out)  # old code: signal at once, the try ended queued
        self.assertNotEqual(out.word, "signal_received", out)
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.out)

    def test_a_drain_held_fix_try_ends_signal_when_the_slice_time_is_out(self):
        goal = self.approved(1)
        start = self.clock()
        gr.END_ASK.set()
        with gr.drain_fix(self.deadline_left(20)):
            out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts())
        self.assertGreaterEqual(self.clock() - start, 19, self.out)  # it waited for the time that was left
        self.assertLess(self.clock() - start, 40, self.out)  # and not for the 60 s of the pause
        self.assertEqual((out.word, self.children.started()), ("signal_received", 1), out)

    def test_the_hold_ends_with_the_try(self):
        self.assertIsNone(gr._DRAIN_FIX["left"])
        with gr.drain_fix(lambda: 5):
            self.assertIsNotNone(gr._DRAIN_FIX["left"])
        self.assertIsNone(gr._DRAIN_FIX["left"])

    def test_the_drain_hold_marks_the_fix_try_it_starts_and_clears_the_mark(self):
        seen = []
        with mock.patch.object(goalloop, "lane", return_value="build"), mock.patch.object(goalloop, "_build_left", return_value=900), \
                mock.patch.object(goalloop, "fix_floor", return_value=60), mock.patch.object(goalloop, "_ready_fix_tries", return_value=1), \
                mock.patch.object(goalloop, "_retry_failed", side_effect=lambda *a: seen.append(gr._DRAIN_FIX["left"]) or True):
            ctx, st = mock.Mock(), mock.Mock()
            self.assertTrue(goalloop._drain_hold(ctx, "G-0001", st))
        self.assertEqual(len(seen), 1)  # one try asked for, with the mark set while it ran
        self.assertIsNotNone(seen[0])
        self.assertIsNone(gr._DRAIN_FIX["left"])


if __name__ == "__main__":
    unittest.main()
