"""n49 (Q-1936, Q-1942, Q-1948, Q-1947). Lanes that sit idle while work could run. Fakes: a fake clock, planted state, no network.
Q-1936 a task that needs an answer ends the queue step of the review lane (`ask:G:T` in `open_pull_numbers`)
Q-1948 a task that wakes from a usage pause waits for a running task of another goal that shares its files
Q-1942 the pass after a fix try asks for the next try first, and a gap of 10 s or more is said
Q-1947 a short docs task of an unrelated goal passes every file rule while another goal's task is in review"""
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from deploy import rootstate
from tests import test_deploy_driver as base
from tests.test_g0564_cross_goal import GoalLoopCase
from tests.test_n36_usage_pause_nearby_base import Pause
from umwayi import goalfiles, goalloop, goalpr, goalrun as gr, goalstate as gs, logbook


class Asks(base.Case):
    def state(self, tasks):
        return rootstate.RootState(False, 0, (), tasks, (), {})

    def test_a_task_that_needs_an_answer_is_new_work_for_the_review_lane(self):  # old code: the set held pull requests and plans only
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        d._in_review_lane = True
        with mock.patch.object(rootstate, "read", return_value=self.state({("G-M0207", "T-01"): "running"})):
            d._lane_pulls = d.open_pull_numbers()
            self.assertFalse(d.pull_waits_in_lane())
        with mock.patch.object(rootstate, "read", return_value=self.state({("G-M0207", "T-01"): "needs owner"})):
            self.assertIn("ask:G-M0207:T-01", d.open_pull_numbers())
            self.assertTrue(d.pull_waits_in_lane())  # the queue step stops, the next round votes the answer first

    def test_an_answer_with_a_vote_row_is_no_longer_waiting(self):
        from deploy import shadow
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(rootstate, "read", return_value=self.state({("G-M0207", "T-01"): "needs owner"})):
            self.assertEqual(d.open_pull_numbers(), {"ask:G-M0207:T-01"})
            with mock.patch.object(shadow, "read_rows", return_value=[{"id": "answer:G-M0207:T-01"}]):
                self.assertEqual(d.open_pull_numbers(), set())

    def test_an_ask_that_was_there_at_the_round_start_does_not_stop_the_queue_again(self):
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        d._in_review_lane = True
        with mock.patch.object(rootstate, "read", return_value=self.state({("G-M0207", "T-01"): "needs owner"})):
            d._lane_pulls = d.open_pull_numbers()
            self.assertFalse(d.pull_waits_in_lane())


class Wake(Pause):
    def plant(self, other_state="running", hit=True):
        views = {"G-0001": NS(stopped=None, tasks={"T-01": NS(state="running")}),
                 "G-0002": NS(stopped=None, tasks={"T-01": NS(state=other_state)})}
        files = {("G-0001", "T-01"): ["umwayi/goalrun.py"], ("G-0002", "T-01"): ["umwayi/goalrun.py" if hit else "docs/x.md"]}
        for p in (mock.patch.object(gs, "view", return_value=views), mock.patch.object(gr, "plan_files", side_effect=lambda r, g, t: files[(g, t)]),
                  mock.patch.object(goalfiles, "lets_go", return_value=False)):
            p.start()
            self.addCleanup(p.stop)

    def test_wake_conflict_names_a_running_task_of_another_goal_that_shares_a_file(self):
        self.plant()
        self.assertEqual(goalfiles.wake_conflict(self.root, "G-0001", "T-01"), ("G-0002", "T-01", ["umwayi/goalrun.py"]))

    def test_wake_conflict_ignores_review_and_unshared_files(self):
        self.plant(other_state="in review")
        self.assertIsNone(goalfiles.wake_conflict(self.root, "G-0001", "T-01"))
        self.plant(hit=False)
        self.assertIsNone(goalfiles.wake_conflict(self.root, "G-0001", "T-01"))

    def test_a_task_that_wakes_waits_for_the_other_writer_then_goes_on(self):  # old code: it went on at once, two goals wrote one file
        hits = [("G-0002", "T-01", ["umwayi/goalrun.py"])] * 3 + [None]
        with mock.patch.object(goalfiles, "wake_conflict", side_effect=lambda *a: hits.pop(0) if hits else None):
            got = self.run.usage_pause("builder", 1, 0, retry=lambda: None)
        self.assertIsNone(got)
        waited = self.clock.slept - usagepause_wait()
        self.assertGreaterEqual(waited, 5)  # looked every 5 s, so it ended on the third look
        self.assertLess(waited, 30)
        self.assertTrue(any("is running and shares umwayi/goalrun.py" in s for s in self.run.said), self.run.said)
        self.assertTrue(any("ended after" in s for s in self.run.said), self.run.said)

    def test_the_wait_is_capped_and_a_stop_ends_it(self):
        hit = ("G-0002", "T-01", ["umwayi/goalrun.py"])
        with mock.patch.object(goalfiles, "wake_conflict", return_value=hit):
            got = self.run.usage_pause("builder", 1, 0, retry=lambda: None)
        self.assertIsNone(got)
        self.assertEqual(self.clock.slept - usagepause_wait(), goalfiles.WAKE_WAIT_S)
        self.assertTrue(any("still runs after" in s for s in self.run.said), self.run.said)
        self.clock.slept = 0
        self.run.env.stop.set()
        with mock.patch.object(goalfiles, "wake_conflict", return_value=hit):
            self.assertEqual(self.run.usage_pause("builder", 1, 0, retry=lambda: None), "signal")

    def test_a_swap_that_took_over_also_checks_the_other_writer(self):
        calls = []
        with mock.patch.object(goalfiles, "wake_conflict", side_effect=lambda *a: calls.append(1)):
            self.run.usage_pause("builder", 1, 0, retry=lambda: ("argv", "prompt", 5, 0, "qwen-next") if self.clock.slept >= 60 else None)
        self.assertEqual(calls, [1])

    def test_the_marker_is_gone_before_the_check(self):  # old order would let a third goal start in the wait
        seen = []
        hit = ("G-0002", "T-01", ["umwayi/goalrun.py"])
        with mock.patch.object(goalfiles, "wake_conflict", side_effect=lambda *a: seen.append(gs.pause_path(self.root, "G-0001", "T-01").exists()) or None):
            self.run.usage_pause("builder", 1, 0, retry=lambda: None)
        self.assertEqual(seen, [False])
        self.assertIsNotNone(hit)


def usagepause_wait():
    from umwayi import usagepause
    return usagepause.PAUSE_S


class FastFix(unittest.TestCase):
    def state(self):
        return goalloop._State(set())

    def test_the_pass_after_a_fix_try_asks_for_the_next_try_before_the_slow_steps(self):  # old code: `_observe` and the publish steps ran first
        st = self.state()
        self.assertFalse(st.fast_fix)
        st.fast_fix = True
        ctx = NS(root="/nowhere", say=lambda line: None, warn=lambda line: None, out=lambda line: None, when="", now=0)
        order = []
        slow = mock.Mock(side_effect=lambda *a, **k: order.append("slow"))
        with mock.patch.object(goalloop, "_halt", return_value=None), mock.patch.object(goalloop.gl, "_guard"), \
                mock.patch.object(goalloop, "_limits_line"), mock.patch.object(goalloop, "lane", return_value=goalloop.BUILD_LANE), \
                mock.patch.object(gs, "take_stale_releases", return_value=[]), mock.patch.object(logbook, "take_hold_lines", return_value=[]), \
                mock.patch.object(goalloop, "_observe", slow), mock.patch.object(goalloop, "_publish", slow), \
                mock.patch.object(goalloop, "_retry_failed", side_effect=lambda *a: order.append("retry") or True), \
                mock.patch.object(goalloop, "_publish_measure"), mock.patch.object(goalpr, "memo_start"), mock.patch.object(goalpr, "memo_end"):
            self.assertIsNone(goalloop._pass_steps(ctx, goalloop.ALL, st))
        self.assertEqual(order, ["retry"])
        self.assertFalse(st.fast_fix)  # once: the next pass is a normal one

    def test_a_gap_of_ten_seconds_or_more_is_said_once(self):
        st = self.state()
        self.assertEqual(goalloop._gap_text(st, "G-1", "T-01", 2), "")  # no earlier try
        st.fix_end[("G-1", "T-01")] = 100.0
        with mock.patch.object(goalloop, "_mono", return_value=126.0):
            line = goalloop._gap_text(st, "G-1", "T-01", 2)
        self.assertEqual(line, "Loop: lane gap: fix try 2 of goal G-1 task T-01 started 26 s after the try before it ended")
        self.assertEqual(goalloop._gap_text(st, "G-1", "T-01", 3), "")
        st.fix_end[("G-1", "T-01")] = 100.0
        with mock.patch.object(goalloop, "_mono", return_value=104.0):
            self.assertEqual(goalloop._gap_text(st, "G-1", "T-01", 2), "")


class FreeBackoff(GoalLoopCase):
    def failed(self):
        goal = self.g_ready(1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "builder")
        return goal

    def test_the_back_off_of_a_free_restart_holds_the_task_and_not_the_lane(self):  # old code: the lane slept 10 to 40 s inside the fix try
        goal = self.failed()
        c, st = self.ctx(), goalloop._State()
        key = (str(self.root), goal, "T-01")
        calls = []
        with mock.patch.dict(gr._FREE_NOT_BEFORE, {key: c.env().now() + 30}), mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: calls.append(t)):
            self.assertTrue(goalloop._retry_failed(c, goal, st))  # one goal loop: it waits and does not end
            self.assertEqual(calls, [])
            self.assertTrue(st.idle and st.soon)  # the idle wait is the short one
            self.assertTrue(any("back-off after a free restart" in s for s in self.out), self.out)
            st2 = goalloop._State()
            self.assertFalse(goalloop._retry_failed(c, goalloop.ALL, st2))  # loop all: the task is passed over, other work goes on
            self.assertEqual(calls, [])
        with mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: calls.append(t)):
            goalloop._retry_failed(c, goal, goalloop._State())
        self.assertEqual(calls, ["T-01"])

    def test_a_fix_try_sets_the_fast_pass_and_the_gap_is_said_at_the_next_start(self):
        goal = self.failed()
        c, st = self.ctx(), goalloop._State()
        with mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: None):
            goalloop._retry_failed(c, goal, st)
        self.assertTrue(st.fast_fix)
        self.assertIn((goal, "T-01"), st.fix_end)
        st.fix_end[(goal, "T-01")] -= 26  # the next try starts 26 s later
        self.move(goal, "T-01", "running", "start", fix_try=True)
        self.move(goal, "T-01", "failed", "builder")
        st.held.clear()
        with mock.patch.object(goalloop.gl, "fix_run", lambda ctx, g, t: None):
            goalloop._retry_failed(c, goal, st)
        self.assertTrue(any(s.startswith("Loop: lane gap: fix try 1 of goal") and " s after the try before it ended" in s for s in self.out), self.out)


class Unrelated(unittest.TestCase):
    def test_a_short_docs_task_of_an_unrelated_goal_has_no_file_blocker_while_another_goal_is_in_review(self):
        views = {"G-0203": NS(approved=True, stopped=None, tasks={"T-01": NS(state="in review")}),
                 "G-0300": NS(approved=True, stopped=None, tasks={"T-01": NS(state="queued")})}
        files = {("G-0203", "T-01"): ["docs/enforce-audit-design.md", "umwayi/goalrun.py"], ("G-0300", "T-01"): ["docs/other.md"]}
        with mock.patch.object(gs, "view", return_value=views), mock.patch.object(gr, "plan_files", side_effect=lambda r, g, t: files[(g, t)]), \
                mock.patch.object(goalfiles, "lets_go", return_value=False), mock.patch.object(goalfiles, "goal_stuck", return_value=False):
            busy = goalfiles.busy_files("/nowhere", "G-0300")
            self.assertEqual({g for _f, g, _t in busy}, {"G-0203"})  # the goal in review holds its files ...
            self.assertIsNone(goalfiles.conflict("/nowhere", "G-0300", "T-01", busy))  # ... and the unrelated task is free to start


if __name__ == "__main__":
    unittest.main()
