"""G-0705f (E37-01, E37-03, Q-1447, Q-1442 loop part): four faults of the goal loop seen in the e2e37 run and the e2e36 run.

Flow place: goals build in parallel by lanes; the loop picks the work. Each fix makes one pick or one log line true, so the panel
and the owner can trust what the log says. Old code is proven by each test failing on it (see docs/research-g0705f.md)."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.test_g0564_cross_goal import GoalLoopCase
from umwayi import goalfiles, goalloop


class SayCtx:
    def __init__(self, root="r"):
        self.root, self.when, self.said = root, "2026-12-26", []

    def say(self, line):
        self.said.append(line)

    warn = say


class LeafBackOnce(unittest.TestCase):
    """E37-01: e2e37 lines 95-96, `Loop: leaf 1.6.1.1 is back` twice in one second and `2 sent back` for one leaf."""

    def sync(self, applied, passes=1):
        ctx, st = SayCtx(), goalloop._State()
        for _ in range(passes):
            st.begin()
            with mock.patch.object(goalloop.treesync, "run", return_value={"applied": applied}), mock.patch.object(goalloop.logbook, "append"):
                goalloop._tree_sync(ctx, st)
        return ctx.said

    def test_a_leaf_listed_twice_by_the_sync_is_one_line_and_one_count(self):
        said = self.sync([{"node": "1.6.1.1", "kind": "refused", "word": "back"}, {"node": "1.6.1.1", "kind": "refused", "word": "back"}])
        self.assertEqual([s for s in said if "is back" in s], [
            "Loop: leaf 1.6.1.1 is back: its goal is halted. The grow pass vets it again, then it is planned as a new goal."])
        self.assertEqual([s for s in said if "sent back for vetting" in s], ["Loop: tree sync: 0 leaf(s) done, 1 sent back for vetting."])

    def test_two_different_leaves_are_two_lines(self):
        said = self.sync([{"node": "1.1", "word": "back"}, {"node": "1.2", "word": "back"}])
        self.assertEqual(len([s for s in said if "is back" in s]), 2)

    def test_the_same_leaf_in_a_second_pass_of_one_loop_is_not_said_again(self):
        said = self.sync([{"node": "1.1", "word": "back"}], passes=2)
        self.assertEqual(len([s for s in said if "is back" in s]), 1)

    def test_a_second_send_back_after_a_vetting_says_the_line_again(self):
        with tempfile.TemporaryDirectory() as root:
            ctx, st = SayCtx(root), goalloop._State()
            applied = {"applied": [{"node": "1.1", "word": "back"}]}
            for vets in (0, 0, 1, 1):  # pass 1 and 2: the first send back; the grow pass vets once; pass 3 and 4: sent back again
                if vets and not (Path(root) / ".umwayi" / "back-revets.json").exists():
                    (Path(root) / ".umwayi").mkdir()
                    (Path(root) / ".umwayi" / "back-revets.json").write_text('{"1.1": 1}', encoding="utf-8")
                st.begin()
                with mock.patch.object(goalloop.treesync, "run", return_value=applied), mock.patch.object(goalloop.logbook, "append"):
                    goalloop._tree_sync(ctx, st)
            self.assertEqual(len([s for s in ctx.said if "is back" in s]), 2, ctx.said)  # old key: one line for the whole run

    def test_the_line_promises_no_split_that_no_pass_makes(self):
        said = self.sync([{"node": "1.1", "word": "back"}])
        self.assertFalse([s for s in said if "is back" in s and "split" in s])


class OneFixTryClaim(unittest.TestCase):
    """E37-03: e2e37 lines 106-107, build-2 and build-3 both said `Fix try 2 of 3 starts by itself` for G-M0083 T-01 in one second."""

    def lane(self, root, fix, lane_name="build-2", failed_events=()):
        ctx = SayCtx(root)
        st = goalloop._State()
        task = {"id": "T-01", "state": "failed"}
        lp = goalloop
        with mock.patch.object(lp, "_tasks_of_open_goal", return_value=[task]), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                mock.patch.object(lp, "_rules_refuse", return_value=None), mock.patch.object(lp, "_check_module_missing", return_value=None), \
                mock.patch.object(lp.gs, "task_free", return_value=True), mock.patch.object(lp.gl, "_events", return_value=(list(failed_events), None)), \
                mock.patch.object(lp.gl, "fix_run", fix), mock.patch.object(lp.gr, "worktrees_full", return_value=False), \
                mock.patch.object(lp, "_build_left", return_value=None), mock.patch.dict(os.environ, {lp.LOOP_ENV: lane_name}):
            lp._retry_failed(ctx, "G-0001", st)
        return ctx.said

    def test_the_second_lane_says_nothing_and_starts_nothing_while_the_first_holds_the_claim(self):
        with tempfile.TemporaryDirectory() as root:
            second = []

            def first_lane_try(ctx, goal, task):  # lane build-3 meets the loop at the very time lane build-2 runs its try
                second.append(self.lane(root, mock.Mock(), "build-3"))
            first = self.lane(root, first_lane_try, "build-2")
            starts = [s for s in first if "starts by itself" in s]
            self.assertEqual(len(starts), 1, first)  # lane build-2 claimed it first
            self.assertEqual(second, [[]], second)  # old code: build-3 also says `Fix try 1 of 3 starts by itself` (and then waits)

    def test_the_claim_is_dropped_when_the_try_ends(self):
        with tempfile.TemporaryDirectory() as root:
            self.lane(root, mock.Mock(), "build-2")
            again = self.lane(root, mock.Mock(), "build-3")
            self.assertEqual(len([s for s in again if "starts by itself" in s]), 1, again)

    def test_a_lane_that_reads_a_count_the_other_lane_just_raised_starts_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = SayCtx(root)
            st = goalloop._State()
            task = {"id": "T-01", "state": "failed"}
            counts = iter([0, 1])  # read before the claim: 0 tries; after the claim: the other lane has finished one
            lp = goalloop
            fix = mock.Mock()
            with mock.patch.object(lp, "_tasks_of_open_goal", return_value=[task]), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                    mock.patch.object(lp, "_rules_refuse", return_value=None), mock.patch.object(lp, "_check_module_missing", return_value=None), \
                    mock.patch.object(lp.gs, "task_free", return_value=True), mock.patch.object(lp.gl, "_events", return_value=([], None)), \
                    mock.patch("umwayi.goalfix.failed_tries", side_effect=lambda events: next(counts)), mock.patch.object(lp.gl, "fix_run", fix), \
                    mock.patch.object(lp.gr, "worktrees_full", return_value=False), mock.patch.object(lp, "_build_left", return_value=None):
                lp._retry_failed(ctx, "G-0001", st)
            fix.assert_not_called()
            self.assertEqual(ctx.said, [])


class ReleaseReason(GoalLoopCase):
    """Q-1447: the file line release by idle time said `0 failed tries in a row`."""

    def test_an_idle_release_names_the_idle_time_and_no_failed_count(self):
        first, second = self.g_ready(1), self.g_ready(1)  # the same plan files
        self.move(first, "T-01", "running", "start")
        with mock.patch.object(goalfiles, "_clock", return_value=self.clock() + goalfiles.IDLE_RELEASE_S + 65):
            goalloop._guarded_pick(self.ctx(), goalloop._State(), None, ())
        lines = [o for o in self.out if "no longer holds the file line" in o]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn(f"Loop: goal {first} task T-01 no longer holds the file line (no helper and no event for 11 minutes): goals that share its files go ahead", lines[0])
        self.assertNotIn("failed tries", lines[0])  # old code: `(0 failed tries in a row)`

    def test_an_idle_release_is_said_once_although_the_minutes_grow(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.move(first, "T-01", "running", "start")
        st = goalloop._State()
        for extra in (65, 200, 400):
            with mock.patch.object(goalfiles, "_clock", return_value=self.clock() + goalfiles.IDLE_RELEASE_S + extra):
                goalloop._guarded_pick(self.ctx(), st, None, ())
        self.assertEqual(len([o for o in self.out if "no longer holds the file line" in o]), 1, self.out)

    def test_a_failed_streak_release_still_says_the_count(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.move(first, "T-01", "running", "start")
        self.move(first, "T-01", "failed", "builder")
        self.move(first, "T-01", "running", "start", fix_try=True)
        self.move(first, "T-01", "failed", "builder")
        self.move(first, "T-01", "running", "start", fix_try=True)
        goalloop._guarded_pick(self.ctx(), goalloop._State(), None, ())
        self.assertTrue(any(f"goal {first} task T-01 no longer holds the file line (2 failed runs in a row, 0 of them counted fix tries)" in o for o in self.out), self.out)


class FixTryAfterTheSignal(unittest.TestCase):
    """Q-1442 loop part: after SIGUSR1 a ready fix try starts while the slice has time; a build never does."""

    def setUp(self):
        goalloop._DRAIN.set()
        self.addCleanup(goalloop._DRAIN.clear)

    def test_a_fix_try_is_allowed_after_the_signal_above_the_fix_floor(self):
        said = []
        with mock.patch.object(goalloop, "_build_left", return_value=goalloop.MIN_BUILD_START_S + 30):
            self.assertTrue(goalloop.build_may_start(said.append, "fix try", floor=goalloop.fix_floor()), said)  # old code: False, drain refused it

    def test_a_build_is_refused_after_the_signal_whatever_time_is_left(self):
        said = []
        with mock.patch.object(goalloop, "_build_left", return_value=99999):
            self.assertFalse(goalloop.build_may_start(said.append, "build"))
        self.assertEqual(said, [goalloop.NO_NEW_LINE])

    def test_a_fix_try_below_the_floor_or_with_no_slice_clock_is_refused(self):
        for left in (goalloop.MIN_BUILD_START_S - 30, None):
            said = []
            with mock.patch.object(goalloop, "_build_left", return_value=left):
                self.assertFalse(goalloop.build_may_start(said.append, "fix try", floor=goalloop.fix_floor()), left)
            self.assertEqual(said, ["Loop: no fix try starts, the loop was asked to end after the work in hand"])

    def hold(self, tasks, left):
        ctx, st = SayCtx(), goalloop._State()
        fix = mock.Mock()
        lp = goalloop
        with tempfile.TemporaryDirectory() as root:
            ctx.root = root
            with mock.patch.object(lp, "_tasks_of_open_goal", return_value=tasks), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                    mock.patch.object(lp, "_holds_branch", return_value=False), \
                    mock.patch.object(lp, "_rules_refuse", return_value=None), mock.patch.object(lp, "_check_module_missing", return_value=None), \
                    mock.patch.object(lp.gs, "task_free", return_value=True), mock.patch.object(lp.gl, "_events", return_value=([], None)), \
                    mock.patch.object(lp.gl, "fix_run", fix), mock.patch.object(lp.gr, "worktrees_full", return_value=False), \
                    mock.patch.object(lp, "_build_left", return_value=left), mock.patch.object(lp, "lane", return_value=lp.BUILD_LANE):
                got = lp._drain_hold(ctx, "G-0001", st)
        return got, fix, ctx.said

    def test_a_ready_fix_try_starts_after_the_signal_and_the_hold_is_said(self):
        got, fix, said = self.hold([{"id": "T-01", "state": "failed"}], goalloop.MIN_BUILD_START_S + 100)
        self.assertTrue(got)
        fix.assert_called_once()
        self.assertEqual(said[0], f"Loop: slice end held: 1 fix try(s) ready, {goalloop.MIN_BUILD_START_S + 100} s left; they start before the loop ends, no new build starts.")

    def test_no_failed_task_means_the_loop_ends_as_before(self):
        got, fix, said = self.hold([{"id": "T-01", "state": "merged"}], goalloop.MIN_BUILD_START_S + 100)
        self.assertFalse(got)
        fix.assert_not_called()

    def test_no_time_means_the_loop_ends_as_before(self):
        got, fix, said = self.hold([{"id": "T-01", "state": "failed"}], goalloop.MIN_BUILD_START_S - 30)
        self.assertFalse(got)
        fix.assert_not_called()

    def test_the_pass_goes_on_when_the_hold_started_a_try_and_ends_when_not(self):
        ctx, st = SayCtx(), goalloop._State()
        drain = (goalloop.OK, goalloop.DRAIN_LINE)
        with mock.patch.object(goalloop, "_halt", return_value=drain), mock.patch.object(goalloop, "_drain_hold", return_value=True):
            self.assertIsNone(goalloop._pass_steps(ctx, "G-0001", st))  # old code: OK, the loop ended with a fix try ready
        with mock.patch.object(goalloop, "_halt", return_value=drain), mock.patch.object(goalloop, "_drain_hold", return_value=False):
            self.assertEqual(goalloop._pass_steps(ctx, "G-0001", goalloop._State()), goalloop.OK)


class LaneBusyLine(unittest.TestCase):
    def test_a_build_lane_says_its_busy_seconds_once_at_its_end(self):
        ctx, st = SayCtx(), goalloop._State()
        with mock.patch.dict(os.environ, {goalloop.LOOP_ENV: "build-2"}), mock.patch.object(goalloop, "_BUSY", [40]), \
                mock.patch.object(goalloop, "_BEGUN", [None, time.monotonic() - 100]), mock.patch.object(goalloop, "lane", return_value=goalloop.BUILD_LANE):
            goalloop._lane_busy_line(ctx, st)
            goalloop._lane_busy_line(ctx, st)
        self.assertEqual(ctx.said, ["Lane build-2 busy 40 s of 100 s (40 percent)."])  # G-0706d: one shape with the driver's slice end line

    def test_the_plan_lane_says_none(self):
        ctx, st = SayCtx(), goalloop._State()
        with mock.patch.dict(os.environ, {goalloop.LOOP_ENV: "plan-1"}), mock.patch.object(goalloop, "lane", return_value=goalloop.PLAN_LANE):
            goalloop._lane_busy_line(ctx, st)
        self.assertEqual(ctx.said, [])


if __name__ == "__main__":
    unittest.main()
