"""NEW-C-02 with Q-1442 (g0707b): `goalrun.END_ASK` stays set after the loop's end ask (SIGUSR1). A fix try that `goalloop._drain_hold` lets start after
the signal met a route pause or a usage pause and returned `signal` at once, so it ended queued. Rule: a build keeps being released by the end ask,
but a fix try that the drain hold started may wait out a pause up to the time left of the slice (`goalloop._build_left`), never beyond.
Real runs with fake helpers and a fake clock."""
import threading
import unittest
from unittest import mock

from tests.goal.test_usage_pause import PauseCase
from tests.test_g0706a_route_pause import Base, throttled
from umwayi import goalloop, goalrun as gr


class TheEndAskAndTheDrainHold(Base, PauseCase):
    def setUp(self):
        super().setUp()
        self.route_setup()

    def deadline_left(self, seconds):
        end = self.clock() + seconds
        return lambda: int(end - self.clock())

    def test_a_paused_build_is_released_by_the_end_ask(self):
        goal = self.approved(1)
        spent = self.timed_waits()  # CI 575: the whole run's fake time also holds the fake helper's own ticks; only the wait is the release time
        gr.END_ASK.set()
        out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts())
        self.assertTrue(spent, self.out)
        self.assertLess(sum(spent), 5, self.out)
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
        gr.END_ASK.set()
        self.addCleanup(gr.END_ASK.clear)
        self.assertTrue(gr.end_ask_stops())
        with gr.drain_fix(lambda: 5):
            self.assertFalse(gr.end_ask_stops())
        self.assertTrue(gr.end_ask_stops())

    def test_the_drain_hold_marks_the_fix_try_it_starts_and_clears_the_mark(self):
        seen = []
        gr.END_ASK.set()
        self.addCleanup(gr.END_ASK.clear)
        with mock.patch.object(goalloop, "lane", return_value="build"), mock.patch.object(goalloop, "_build_left", return_value=900), \
                mock.patch.object(goalloop, "fix_floor", return_value=60), mock.patch.object(goalloop, "_ready_fix_tries", return_value=1), \
                mock.patch.object(goalloop, "_retry_failed", side_effect=lambda *a: seen.append(gr.end_ask_stops()) or True):
            ctx, st = mock.Mock(), mock.Mock()
            self.assertTrue(goalloop._drain_hold(ctx, "G-0001", st))
        self.assertEqual(seen, [False])  # held while the retry ran
        self.assertTrue(gr.end_ask_stops())  # and cleared after


class TheMarkIsPerLane(unittest.TestCase):
    """The build lanes are threads of one process: the mark of a drain held fix try belongs to its own thread only."""

    def setUp(self):
        gr.END_ASK.set()
        self.addCleanup(gr.END_ASK.clear)

    def in_thread(self, fn):
        out = []
        t = threading.Thread(target=lambda: out.append(fn()))
        t.start()
        t.join(10)
        return out[0]

    def test_a_plain_build_is_released_while_another_lane_holds_a_drain_fix_and_nothing_resets_under_it(self):
        a_in, a_go, a_seen = threading.Event(), threading.Event(), []

        def lane_a():
            with gr.drain_fix(lambda: 900):
                a_seen.append(gr.end_ask_stops())
                a_in.set()
                a_go.wait(10)
                a_seen.append(gr.end_ask_stops())
        ta = threading.Thread(target=lane_a)
        ta.start()
        self.assertTrue(a_in.wait(10))
        self.assertTrue(self.in_thread(gr.end_ask_stops))  # lane B, a plain build: released at once (old code: False, it waited)
        self.assertTrue(gr.end_ask_stops())  # this thread has no mark either
        a_go.set()
        ta.join(10)
        self.assertEqual(a_seen, [False, False])  # lane A kept waiting, also after B asked

    def test_a_lane_that_leaves_does_not_reset_the_mark_of_another_drain_lane(self):
        c_in, a_out, c_seen = threading.Event(), threading.Event(), []

        def lane_a():
            with gr.drain_fix(lambda: 900):
                c_in.wait(10)
            a_out.set()

        def lane_c():
            with gr.drain_fix(lambda: 900):
                c_in.set()
                a_out.wait(10)
                c_seen.append(gr.end_ask_stops())  # lane A has left: C is still held
        ta, tc = threading.Thread(target=lane_a), threading.Thread(target=lane_c)
        ta.start()
        tc.start()
        ta.join(10)
        tc.join(10)
        self.assertEqual(c_seen, [False])  # old code: A's exit cleared the one global mark and C was released
        self.assertTrue(gr.end_ask_stops())


if __name__ == "__main__":
    unittest.main()
