"""G-0726a to G-0726c (builder h03a, Modal run e2e49: Q-1796, Q-1797, Q-1822). Fixtures in scratch roots; the clock and the sleep are fakes,
so no test waits. (1) An idle lane wakes at once when another lane changes a goal record or the queue, not after the whole wait. (2) A pass that
took long leaves a short wait. (3) A planning run that did not begin takes no second goal id on its retry."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.test_g0525_stuck_tasks import Stuck
from umwayi import goal as gl, goalfix, goalloop, goalrun as gr, goalstate as gs


def root_with_goals(base, *names):
    goals = Path(base, ".umwayi", "goals")
    goals.mkdir(parents=True)
    for n in names:
        (goals / n).mkdir()
    return base


class Clock:
    """A fake sleep: each call is one second. `at` maps a call number to a function run at that call."""

    def __init__(self, at=None):
        self.n, self.at = 0, at or {}

    def __call__(self, seconds):
        self.n += seconds
        if self.n in self.at:
            self.at[self.n]()


class WaitWake(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = root_with_goals(d.name, "G-0001")
        self.ctx = NS(root=self.root)
        p = mock.patch.object(goalloop, "_halt", return_value=None)
        p.start()
        self.addCleanup(p.stop)

    def touch_state(self):
        Path(self.root, ".umwayi", "goals", "G-0001", "T-01.json").write_text("{}", encoding="utf-8")

    def test_without_an_event_the_whole_wait_is_slept(self):
        clock = Clock()
        self.assertIsNone(goalloop._wait(self.ctx, "all", 60, clock, goalloop.wake_mark(self.root)))
        self.assertEqual(clock.n, 60)

    def test_a_task_record_written_by_another_lane_ends_the_wait_after_the_floor(self):
        mark = goalloop.wake_mark(self.root)
        clock = Clock({8: self.touch_state})
        self.assertIsNone(goalloop._wait(self.ctx, "all", 60, clock, mark))
        self.assertEqual(clock.n, 8)

    def test_an_event_inside_the_floor_wakes_at_the_floor_not_before(self):
        mark = goalloop.wake_mark(self.root)
        clock = Clock({1: self.touch_state})
        goalloop._wait(self.ctx, "all", 60, clock, mark)
        self.assertEqual(clock.n, goalloop.WAKE_FLOOR_S)

    def test_a_queue_row_wakes_the_wait(self):
        mark = goalloop.wake_mark(self.root)
        clock = Clock({6: lambda: Path(self.root, "queue.md").write_text("| Q-1 |\n", encoding="utf-8")})
        goalloop._wait(self.ctx, "all", 60, clock, mark)
        self.assertEqual(clock.n, 6)

    def test_a_new_goal_folder_wakes_the_wait(self):
        mark = goalloop.wake_mark(self.root)
        clock = Clock({7: lambda: Path(self.root, ".umwayi", "goals", "G-0002").mkdir()})
        goalloop._wait(self.ctx, "all", 60, clock, mark)
        self.assertEqual(clock.n, 7)

    def test_an_appended_event_file_does_not_wake_it(self):
        events = Path(self.root, ".umwayi", "goals", "G-0001", "T-01.events.jsonl")
        events.write_text("a\n", encoding="utf-8")
        mark = goalloop.wake_mark(self.root)
        clock = Clock({7: lambda: events.write_text("a\nb\n", encoding="utf-8")})
        goalloop._wait(self.ctx, "all", 60, clock, mark)
        self.assertEqual(clock.n, 60)

    def test_a_stop_still_ends_the_wait_first(self):
        clock = Clock()
        with mock.patch.object(goalloop, "_halt", side_effect=lambda ctx, goal: (0, "stop") if clock.n == 3 else None), \
                mock.patch.object(goalloop, "_say_halt", return_value=0):
            self.assertEqual(goalloop._wait(self.ctx, "all", 60, clock, goalloop.wake_mark(self.root)), 0)
        self.assertEqual(clock.n, 3)

    def test_a_missing_folder_is_an_empty_mark_and_no_fault(self):
        self.assertEqual(goalloop.wake_mark(os.path.join(self.root, "nope")), ())


class BlockerEnds(unittest.TestCase):
    """Q-1796: a task waits on `its files overlap`, the blocker ends in another lane at second 9. How many seconds pass before the next pass?"""

    def run_fixture(self, wake):
        with tempfile.TemporaryDirectory() as base:
            root = root_with_goals(base, "G-0001")
            clock, seen = Clock(), []
            blocked = [True]

            def release():
                blocked[0] = False
                Path(root, ".umwayi", "goals", "G-0001", "T-01.json").write_text('{"state": "in review"}', encoding="utf-8")
            clock.at[9] = release

            def fake_pass(ctx, goal, st):
                st.begin()
                seen.append((len(seen) + 1, clock.n, "starts" if not blocked[0] else "blocked by its files overlap"))
                if blocked[0]:
                    st.idle = True
                    return None
                return 0
            ctx = gl.make_ctx(root, out=lambda *a: None)
            real_wait = goalloop._wait
            with mock.patch.object(goalloop, "_pass", fake_pass), mock.patch.object(goalloop, "_halt", return_value=None), \
                    mock.patch.object(goalloop, "_say_waiting"), mock.patch.object(goalloop, "_flush"), mock.patch.object(goalloop, "_slice_end"), \
                    mock.patch.object(goalloop, "_restart_due", return_value=False), mock.patch.object(goalloop, "_with_spend_tail", lambda c: c), \
                    mock.patch.object(goalloop, "shared_said", return_value=set()), mock.patch.object(goalloop, "_published_now", return_value=set()), \
                    mock.patch.object(goalloop, "_wait", (lambda c, g, w, s, mark=None: real_wait(c, g, w, s, mark if wake else None))):
                goalloop._run_loop(ctx, "all", 60, 5, clock)
            return seen

    def test_the_next_pass_starts_the_task_when_the_blocker_ends(self):
        seen = self.run_fixture(True)
        self.assertEqual(seen[-1][2], "starts")
        self.assertEqual(seen[-1][1], 9, seen)

    def test_with_no_wake_the_old_wait_costs_the_whole_minute(self):
        seen = self.run_fixture(False)
        self.assertEqual(seen[-1][1], 60, seen)


class LongPass(unittest.TestCase):
    def test_a_pass_of_50_seconds_leaves_a_wait_of_10(self):
        with tempfile.TemporaryDirectory() as base:
            root = root_with_goals(base)
            now, waits = [0.0], []

            def fake_pass(ctx, goal, st):
                st.begin()
                now[0] += 50 if not waits else 0
                st.idle = True
                return None
            ctx = gl.make_ctx(root, out=lambda *a: None)
            with mock.patch.object(goalloop, "_pass", fake_pass), mock.patch.object(goalloop, "_mono", lambda: now[0]), \
                    mock.patch.object(goalloop, "_say_waiting"), mock.patch.object(goalloop, "_flush"), mock.patch.object(goalloop, "_slice_end"), \
                    mock.patch.object(goalloop, "_restart_due", return_value=False), mock.patch.object(goalloop, "_with_spend_tail", lambda c: c), \
                    mock.patch.object(goalloop, "shared_said", return_value=set()), mock.patch.object(goalloop, "_published_now", return_value=set()), \
                    mock.patch.object(goalloop, "_wait", lambda c, g, w, s, mark=None: waits.append(w)):
                goalloop._run_loop(ctx, "all", 60, 2, lambda s: None)
            self.assertEqual(waits[0], 10)


class MeasureOfAllLanes(unittest.TestCase):
    """Q-1792: each lane is a process with its own runs. One shared file kept the last writer's runs, so the end floor fell back to the flat 420 s."""

    def test_the_runs_of_every_lane_are_joined_and_the_floor_is_measured(self):
        with tempfile.TemporaryDirectory() as root:
            goalfix.write_measure(root, [448, 300, 200], {("G-1", "T-01")}, "build-1")
            goalfix.write_measure(root, [50], set(), "build-2")  # the last writer: the old shared file would now say [50]
            runs, skip = goalfix.read_measure(root)
            self.assertEqual(sorted(runs), [50, 200, 300, 448])
            self.assertEqual(skip, {("G-1", "T-01")})
            self.assertEqual(goalfix.end_floor(420, runs, 2000), 448)
            self.assertEqual(goalfix.end_floor(420, [50], 2000), 420, "the old read of the last writer alone")

    def test_a_lane_less_loop_keeps_the_one_file_and_a_bad_lane_word_makes_no_path(self):
        with tempfile.TemporaryDirectory() as root:
            goalfix.write_measure(root, [1, 2, 3], set())
            goalfix.write_measure(root, [9], set(), "../evil")  # no path is made from the word: it falls to the one file
            self.assertEqual(goalfix.read_measure(root), ([9], set()))
            self.assertFalse(Path(root, "evil").exists())
            self.assertEqual([p.name for p in goalfix.measure_files(root)], ["loop-measure.json"])

    def test_clear_removes_every_lane_file_and_a_bad_file_does_not_hide_the_others(self):
        with tempfile.TemporaryDirectory() as root:
            goalfix.write_measure(root, [5], set(), "build-1")
            Path(root, ".umwayi", "loop-measure-build-2.json").write_text("{", encoding="utf-8")
            self.assertEqual(goalfix.read_measure(root), ([5], set()))
            goalfix.clear_measure(root)
            self.assertEqual(goalfix.measure_files(root), [])


class NoSecondIdForAnUnstartedPlan(Stuck):
    """Q-1822: `did not start (main_behind_origin)` used a goal id at each retry. The retry takes the goal again."""

    def start_text(self, text, guide="claude-guide"):
        return self.call("start", text, guide, 20, scripts=[])

    def test_two_starts_that_did_not_begin_use_one_goal_id_and_the_third_plans_it(self):
        calls = []

        def not_started(env, goal):
            calls.append(goal)
            return gr.Outcome(gl.ASK, "", "", "stale")
        before = len(gs.list_goals(self.root))
        with mock.patch.object(gr, "run_plan", not_started):
            self.assertEqual(self.start_text("Plan the queue task Q-M0001: x"), gl.ASK)
            self.assertEqual(self.start_text("Plan the queue task Q-M0001: x"), gl.ASK)
        self.assertEqual(len(gs.list_goals(self.root)), before + 1, "one goal id for two starts")
        self.assertEqual(calls[0], calls[1])
        self.assertTrue(any("is tried again" in str(x) for x in self.out + self.said), (self.out, self.said))
        real = gr.run_plan
        code = self.call("start", "Plan the queue task Q-M0001: x", "claude-guide", 20, scripts=[{"steps": [cs.plan_line(2, 40)], "spend": 5}])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(len(gs.list_goals(self.root)), before + 1, "the goal that never began is the one that is planned")
        self.assertIs(gr.run_plan, real)

    def test_another_row_gets_its_own_goal_id(self):
        with mock.patch.object(gr, "run_plan", lambda env, goal: gr.Outcome(gl.ASK, "", "", "stale")):
            self.start_text("Plan the queue task Q-M0001: x")
            self.start_text("Plan the queue task Q-M0002: y")
        self.assertEqual(len(gs.list_goals(self.root)), 2)

    def test_a_refused_plan_is_not_taken_again(self):
        with mock.patch.object(gr, "run_plan", lambda env, goal: gr.Outcome(gl.ASK, "", "", "stale")):
            self.start_text("Plan the queue task Q-M0001: x")
        goal = gs.list_goals(self.root)[-1]
        gs.refuse_plan(self.root, goal, "claude-guide", "scope", when=self.when, now=self.clock())
        with mock.patch.object(gr, "run_plan", lambda env, g: gr.Outcome(gl.ASK, "", "", "stale")):
            self.start_text("Plan the queue task Q-M0001: x")
        self.assertEqual(len(gs.list_goals(self.root)), 2)

    def test_another_guide_makes_a_new_goal(self):
        with mock.patch.object(gr, "run_plan", lambda env, goal: gr.Outcome(gl.ASK, "", "", "stale")):
            self.start_text("Plan the queue task Q-M0001: x")
            self.assertEqual(gl._unstarted_goal(NS(root=self.root), "Plan the queue task Q-M0001: x", "other-guide", 20, "", ""), None)


if __name__ == "__main__":
    unittest.main()
