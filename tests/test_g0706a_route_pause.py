"""G-0706a (e2e37: NEW-C-01, NEW-C-02, NEW-A-01; lines 422, 458, 675, 697, 704, 706). A Bedrock route pause held two lanes for the full 30 minutes
while other platforms could build, ended only by a kill 7.6 minutes after the loop's end ask. Real git in a planted root, fake helpers as child
processes, a fake clock. Each test fails on the code before: the pause was a fixed wait, the draw kept the Bedrock agents, and the end ask
(SIGUSR1) did not reach a paused build."""
import json
import os
import signal
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.goal.test_limit_swap_guide import GuideSwapCase
from tests.goal.test_limit_swap import SwapCase
from tests.goal.test_usage_pause import PauseCase
from umwayi import goalfix as gf, goalloop, goalrun as gr, goalstate as gs, roleseats, usagepause

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
THROTTLE = "An error occurred (ThrottlingException) when calling the Converse operation: Too many requests, please wait before trying again."


def throttled():
    return {"steps": [{"print": THROTTLE}, {"exit": 1}], "spend": 1}


def end_ask_cleanup(case):
    case.addCleanup(lambda: getattr(gr, "END_ASK", mock.Mock()).clear())


class Base:
    def route_setup(self):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        for p in (mock.patch.dict(gr._ROUTE_PAUSE, {"until": 0}), mock.patch.object(gr, "_LIMIT_END", None),
                  mock.patch.object(roleseats, "bedrock_names", return_value=frozenset({"claude-build"}))):
            p.start()
            self.addCleanup(p.stop)
        end_ask_cleanup(self)

    def timed_waits(self):
        """CI 575: the fake clock also advances while the real fake helper starts and ends (one watch tick per poll), so on a slow machine the whole
        run took 5 to 6 fake seconds before any pause began. The wait loops already check the end ask every second. Returns a list that gets the
        fake seconds spent INSIDE `route_wait` and `usage_pause`, which is the release time this pin is about."""
        spent = []
        for name in ("route_wait", "usage_pause"):
            orig = getattr(gr._Run, name)

            def timed(run, *a, _orig=orig, **k):
                began = self.clock()
                try:
                    return _orig(run, *a, **k)
                finally:
                    spent.append(self.clock() - began)
            p = mock.patch.object(gr._Run, name, timed)
            p.start()
            self.addCleanup(p.stop)
        return spent

    def route_file(self):
        return roleseats.route_pause_read(self.root) if hasattr(roleseats, "route_pause_read") else None


class SwapOnPauseTests(Base, SwapCase):
    def setUp(self):
        super().setUp()
        self.route_setup()

    def test_a_throttled_builder_goes_on_at_once_with_a_non_bedrock_agent(self):
        goal = self.approved(1)
        start = self.clock()
        out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        started = self.agents_started()
        self.assertEqual(started[0], "claude-build")
        self.assertIn(started[1], ("oc-build", "cx-build"))  # old code: the same Bedrock agent started again after the wait
        self.assertLess(self.clock() - start, 55)  # a plain run takes about 31 s of the fake clock; the pause alone is 60 s (old code: 1800 s in a slice)
        self.assertEqual(gf.try_results(self.events(goal)), [])
        self.assertEqual(sum(x.startswith("Bedrock route paused") for x in self.out), 1, self.out)
        self.assertTrue(any(x.startswith("Route swap:") and "No try is counted" in x for x in self.out), self.out)

    def test_the_draw_leaves_the_bedrock_agents_out_while_the_pause_runs_and_takes_them_back_after(self):
        now = int(self.clock())
        self.assertIn("claude-build", roleseats.eligible(self.root, "builder", now=now))
        roleseats.route_pause_write(self.root, now + 600, 1)
        self.assertNotIn("claude-build", roleseats.eligible(self.root, "builder", now=now))
        self.assertIn("oc-build", roleseats.eligible(self.root, "builder", now=now))
        self.assertNotIn("claude-build", roleseats.pool(self.root, "builder", ["claude-build", "oc-build"], now=now))
        self.assertFalse(roleseats.bedrock_clear(self.root))  # no Bedrock preference during the pause
        self.assertIn("claude-build", roleseats.eligible(self.root, "builder", now=now + 601))  # the deadline passed
        roleseats.route_pause_write(self.root, 0, 0)
        self.assertIn("claude-build", roleseats.eligible(self.root, "builder", now=now))


class WaitTests(Base, PauseCase):
    def setUp(self):
        super().setUp()
        self.route_setup()

    def test_the_pause_ends_when_the_proxy_answers_200_again_not_after_a_fixed_wait(self):
        goal = self.approved(1)
        start, cleared = self.clock(), []
        p = mock.patch.object(usagepause, "PAUSE_S", 1800)  # the fixed wait of the old route pause (the slice value)
        p.start()
        self.addCleanup(p.stop)

        def sleep(seconds):
            if self.pauses() and not cleared and self.clock() - start >= 2:  # another lane's run got an answer 200
                cleared.append(1)
                gr._ROUTE_PAUSE["until"] = 0
                roleseats.route_pause_write(self.root, 0, 0)
            self.sleep(seconds)
        out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts(), sleep=sleep)
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        self.assertLess(self.clock() - start, 100)  # a plain run takes about 31 s; old code waited the fixed 1800 s
        self.assertEqual(self.children.started(), 4)

    def test_the_wait_is_a_back_off_that_a_success_resets(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        said = [x for x in self.out if x.startswith("Bedrock route paused")]
        self.assertEqual(len(said), 1)
        self.assertIn("starts again in 60 s, or when the proxy answers 200 again", said[0])
        self.assertEqual(self.route_file(), (0, 0))  # the success of the restarted run ended the pause and its level
        self.assertTrue(any(x.startswith("Bedrock route open again") for x in self.out), self.out)

    def test_a_second_pause_with_no_answer_between_waits_twice_as_long_and_is_capped(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [throttled(), throttled()] + self.good_scripts())
        self.assertEqual((out.exit, self.task_state(goal)), (0, ("in review", "checked")), self.out)
        said = [x for x in self.out if x.startswith("Bedrock route paused")]
        self.assertEqual(len(said), 2, self.out)
        self.assertIn("starts again in 60 s", said[0])
        self.assertIn("starts again in 120 s", said[1])
        self.assertEqual(min(gr.ROUTE_PAUSE_MAX_S, gr.ROUTE_PAUSE_BASE_S * 2 ** 9), 600)

    def test_the_end_ask_releases_a_paused_route_build_at_once(self):
        goal = self.approved(1)
        spent = self.timed_waits()

        def sleep(seconds):
            if self.pauses():
                os.kill(os.getpid(), signal.SIGUSR1)  # the real handler of the loop
            self.sleep(seconds)
        with goalloop._drain_signal():
            out = self.run_task(goal, "T-01", [throttled()] + self.good_scripts(), sleep=sleep)
        self.assertTrue(spent, self.out)
        self.assertLess(sum(spent), 5, self.out)  # old code: the signal only set the drain flag and the wait ran its full length
        self.assertEqual(self.children.started(), 1)
        self.assertNotEqual(self.task_state(goal), ("in review", "checked"))
        self.assertEqual(out.word, "signal_received", out)

    def test_the_end_ask_releases_a_usage_limit_pause_too(self):
        goal = self.approved(1)
        spent = self.timed_waits()
        limit = {"steps": [{"print": "You've hit your limit · resets 3pm"}, {"exit": 1}], "spend": 1}

        def sleep(seconds):
            if self.pauses():
                os.kill(os.getpid(), signal.SIGUSR1)
            self.sleep(seconds)
        with goalloop._drain_signal():
            self.run_task(goal, "T-01", [limit] + self.good_scripts(), sleep=sleep)
        self.assertTrue(spent, self.out)
        self.assertLess(sum(spent), 5, self.out)
        self.assertEqual(self.children.started(), 1)

    def test_a_new_loop_starts_with_the_end_ask_cleared(self):
        gr.END_ASK.set()
        with mock.patch.object(goalloop, "_run_loop", return_value=0):
            goalloop.run_loop(mock.Mock(), "G-0001")
        self.assertFalse(gr.END_ASK.is_set())


class GuideAndJudgeTests(GuideSwapCase):
    def setUp(self):
        super().setUp()
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        for p in (mock.patch.dict(gr._ROUTE_PAUSE, {"until": 0}), mock.patch.object(gr, "_LIMIT_END", None),
                  mock.patch.object(roleseats, "bedrock_names", return_value=frozenset({"claude-guide"}))):
            p.start()
            self.addCleanup(p.stop)
        end_ask_cleanup(self)

    def test_a_throttled_planning_guide_swaps_at_once_to_a_non_bedrock_guide(self):
        first = {"steps": [{"print": THROTTLE}, {"exit": 1}], "spend": 1}
        second = {"steps": [cs.plan_line(tasks=1)], "spend": 3}
        code, goal = self.plan_start([first, second])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(self.started(), ["claude-guide", "oc-build"])  # old code: the same guide again after the wait
        self.assertIsNotNone(gs.read_goal(self.root, goal)["plan"])
        self.assertTrue(any(l.startswith("Route swap:") and "guide work" in l for l in self.out), self.out)

    def test_every_seat_draw_leaves_a_paused_bedrock_agent_out_judges_too(self):
        now = int(self.clock())
        self.assertNotIn("claude-guide", roleseats.draw_gone(self.root, "judge", now))
        roleseats.route_pause_write(self.root, now + 300, 1)
        self.assertIn("claude-guide", roleseats.draw_gone(self.root, "judge", now))  # G-0707a: every draw reads `draw_gone`, not `out_today`
        self.assertNotIn("claude-guide", roleseats.out_today(self.root, now=now))  # a route pause is no usage limit
        roleseats.route_pause_write(self.root, 0, 0)
        self.assertNotIn("claude-guide", roleseats.draw_gone(self.root, "judge", now))


if __name__ == "__main__":
    unittest.main()
