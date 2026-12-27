"""G-0711a (e2e38 E38-33, 38, 41, 42, 43, 46, 47): the slice end and the review lane. Fake clock, fake loop, planted state: no network, no helper.
E38-42 the slice is counted from the process start, so the end lines come before the container's kill; they are said once and before the late steps
E38-43 the review lane gets the slice deadline (`--deadline`) and stops by it
E38-47 the `Panel phases` line adds the phases of the review lane
E38-46 a pull request or plan that appears while the queue is voted ends the queue step of the lane
E38-33 a plan older than two slices holds no slot of the plan cap
E38-38 the retry of a plan approval needs BUILD_MIN_S of the slice
E38-41 after the end ask an idle lane votes plans instead of idling"""
from __future__ import annotations

import dataclasses
import time
import unittest
from unittest import mock

from deploy import driver, rootstate
from tests import test_deploy_driver as base
from umwayi import goalloop, goalstate as gs


class SliceCount(base.Case):
    def test_the_slice_deadline_is_counted_from_the_process_start(self):  # old code: deadline 3960 (boot 360 s later than the kill clock)
        d = self.driver(slice_s=3600)
        d.root.mkdir(parents=True, exist_ok=True)
        self.clock = 360.0  # sign in, seed and warm up took 360 s before the slice began
        seen = []
        d.once = lambda deadline, drain_at: (seen.append((deadline, drain_at)) or (0, None, 0))
        with mock.patch.object(d, "over_cap", lambda: False), mock.patch.object(d, "watch_main", lambda until: None):
            d.slice()
        self.assertEqual(d._slice_deadline, 3600)
        self.assertEqual(d._reserve_start, 360 + int(3240 * 0.7))
        self.assertEqual(d._reserve_s, 3240 - int(3240 * 0.7))

    def test_a_small_slice_boot_is_never_below_the_smallest_slice(self):
        self.assertEqual(driver.effective_slice_s(100, 0, 90), 60)
        self.assertEqual(driver.effective_slice_s(3600, None, 500), 3600)

    def test_the_end_lines_are_said_once(self):  # old code: no `say_end_lines`
        d = self.driver(slice_s=3600)
        d._slice_from_mono = 0
        d.spent_line = lambda minutes: "Slice spent: 1 runs. Top 3 cost: x"
        d.slice_end_lines = lambda: ["Votes: 1 judge runs for 1 asks in 1 votes."]
        d.say_end_lines()
        d.say_end_lines()
        self.assertEqual(len([l for l in self.out if "Top 3 cost" in l]), 1, self.out)
        self.assertEqual(len([l for l in self.out if "Votes:" in l]), 1, self.out)

    def test_the_end_lines_are_due_five_minutes_before_the_slice_end(self):
        d = self.driver(slice_s=3600)
        d._slice_deadline = 1000
        self.clock = 600.0
        self.assertFalse(d.end_lines_due())
        self.clock = 701.0
        self.assertTrue(d.end_lines_due())


class ReviewLane(base.Case):
    def test_the_review_command_gets_the_slice_deadline(self):  # old code: argv without --deadline, the lane voted 1563 s past the end
        d = self.driver(slice_s=3600)
        d.projects_file = "p.json"
        d._slice_deadline = 3600
        self.clock = 1000.0
        argv = d.review_argv()
        self.assertIn("--deadline", argv)
        epoch = float(argv[argv.index("--deadline") + 1])
        self.assertAlmostEqual(epoch - time.time(), 2600, delta=5)
        self.assertEqual(argv[argv.index("--slice-seconds") + 1], "3600")

    def test_the_lane_stops_votes_at_the_deadline_it_was_given(self):
        lane = self.driver(slice_s=3600)
        lane.set_deadline_epoch(time.time() + 50)
        self.assertAlmostEqual(lane.deadline_left(), 50, delta=5)
        self.assertTrue(lane.vote_before_deadline())  # 50 s are left on the clock
        self.clock = 100.0
        lane._vote_t0 = 0.0
        self.assertFalse(lane.vote_time_ok())  # the fake clock is past the deadline
        self.assertFalse(lane.vote_before_deadline())

    def test_the_main_driver_waits_for_the_lane_only_to_the_slice_end(self):
        d = self.driver(slice_s=3600)
        d._slice_deadline = 1000
        self.clock = 900.0
        got = []

        class Proc:
            def wait(self, timeout=None):
                got.append(timeout)

        class Reader:
            def join(self, t):
                pass
        d._review = (Proc(), None, Reader())
        d.review_wait()
        self.assertEqual(got, [100 + driver.REVIEW_GRACE_S])  # old code: 3600


class Phases(base.Case):
    def test_the_phases_line_adds_the_review_lane(self):  # old code: `review wait 1563 s` only
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        lane = self.driver()
        lane._phase_s = {"plans": 400, "queue": 900, "pull requests": 20}
        lane.save_review_phases()
        lane._phase_s = {"queue": 100}
        lane.save_review_phases()  # a second pass adds
        d._phase_s = {"review wait": 1563}
        line = d.phases_line(1643)
        self.assertIn("review lane (whole lane): pull requests 20 s, plans 400 s, queue 1000 s", line)

    def test_another_slice_is_not_added(self):
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        lane = self.driver(environ={"UMWAYI_SLICE_ID": "old"})
        lane._phase_s = {"plans": 400}
        lane.save_review_phases()
        d.environ["UMWAYI_SLICE_ID"] = "new"
        d._phase_s = {}
        self.assertNotIn("review lane", d.phases_line())


class NewWork(base.Case):
    def state(self, plans=(), pulls=None):
        return rootstate.RootState(False, 0, (), {}, tuple(plans), {}, **({"pulls": pulls} if pulls else {}))

    def test_a_plan_that_appears_while_the_queue_is_voted_ends_the_queue_step(self):  # old code: no `pull_waits_in_lane`
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(rootstate, "read", return_value=self.state()):
            d._in_review_lane = True
            d._lane_pulls = d.open_pull_numbers()
            self.assertFalse(d.pull_waits_in_lane())
        with mock.patch.object(rootstate, "read", return_value=self.state(plans=("G-M0145",))):
            self.assertTrue(d.pull_waits_in_lane())
            d._in_review_lane = False
            self.assertFalse(d.pull_waits_in_lane())  # the main driver's own steps do not stop

    def test_a_pull_request_that_appears_ends_the_queue_step(self):
        d = self.driver()
        d.home.mkdir(parents=True, exist_ok=True)
        d._in_review_lane, d._lane_pulls = True, set()
        state = rootstate.RootState(False, 0, (), {("G", "T-01"): "in review"}, (), {})
        state = dataclasses.replace(state, pulls={("G", "T-01"): 576}) if dataclasses.is_dataclass(state) else state
        with mock.patch.object(rootstate, "read", return_value=state):
            self.assertIn("pr:576", d.open_pull_numbers())
            self.assertTrue(d.pull_waits_in_lane())


class PlanCap(unittest.TestCase):
    def ctx(self, now):
        return mock.Mock(root="r", now=now)

    def test_a_plan_older_than_two_slices_holds_no_slot(self):  # old code: 2 ready, no new plan
        made = {"G-1": 1000, "G-2": 1000 + 3 * 3600}
        now = 1000 + 3 * 3600 + 60
        with mock.patch.object(goalloop, "_split_waiting", lambda ctx: (["G-1", "G-2"], [])), \
                mock.patch.object(goalloop, "_runnable_goal_count", lambda ctx: 0), \
                mock.patch.object(gs, "read_goal", lambda root, name: {"created": made[name]}):
            self.assertEqual(goalloop._ready_total(self.ctx(now)), 1)
            self.assertEqual(goalloop._ready_total(self.ctx(1000 + 3600)), 2)  # both young: both count


class ApprovalRetry(base.Case):
    def test_the_retry_of_an_approval_needs_time_to_build(self):  # old code: approve_voted ran with 100 s left
        from deploy import panelstep, shadow as sh
        from umwayi import panel
        tries = []
        self.home.mkdir(parents=True, exist_ok=True)
        sh.append_row(self.home / driver.SHADOW_FILE, panel.vote_row("plan", "G-0007", None, "merge", None))
        state = rootstate.RootState(False, 0, (), {}, ("G-0007",), {})
        d = self.driver(dataclasses.replace(base.PROJECT, panel=("a", "b", "c"), panel_approves=True, panel_after=0), slice_s=3600)
        d._slice_deadline = 3600
        self.clock = 3500.0  # 100 s left, a build needs 420 s
        plats = mock.patch.object(sh, "platforms_of", lambda root, names: ["claude-code", "opencode", "muse"][:len(names)])
        plats.start()
        self.addCleanup(plats.stop)
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}), \
                mock.patch.object(sh, "settle", lambda root, f: 0), \
                mock.patch.object(panelstep, "approve_voted", lambda root, goal, **kw: tries.append(goal)):
            d.vote_waiting(plan=lambda *a, **kw: None, answer=lambda *a, **kw: None)
        self.assertEqual(tries, [])
        self.clock = 1000.0  # 2600 s left: the retry runs
        with mock.patch.object(rootstate, "read", return_value=state), \
                mock.patch.object(gs, "read_goal", return_value={"guide": "a", "builder": "b"}), \
                mock.patch.object(sh, "settle", lambda root, f: 0), \
                mock.patch.object(panelstep, "approve_voted", lambda root, goal, **kw: tries.append(goal)):
            d.vote_waiting(plan=lambda *a, **kw: None, answer=lambda *a, **kw: None)
        self.assertEqual(tries, ["G-0007"], self.out)


class IdleVote(base.Case):
    def test_after_the_end_ask_a_waiting_plan_gets_a_vote_pass(self):  # old code: no `idle_vote_due`
        d = self.driver(slice_s=3600)
        d._slice_deadline = 3000
        self.clock = 2100.0
        with mock.patch.object(d, "_something_waits", lambda: True):
            self.assertTrue(d.idle_vote_due(2300))   # 200 s to the loop deadline: no build fits
            self.assertFalse(d.idle_vote_due(2700))  # 600 s: a build still fits
            d._review_starts = driver.MAX_IDLE_VOTE_PASSES
            self.assertFalse(d.idle_vote_due(2300))
        d._review_starts = 0
        with mock.patch.object(d, "_something_waits", lambda: False):
            self.assertFalse(d.idle_vote_due(2300))


if __name__ == "__main__":
    unittest.main()
