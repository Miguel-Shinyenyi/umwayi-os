"""G-0652 (Modal run e2e30, cluster C1): 22 minutes with no build. Tasks waited for gap rows, gap rows waited for goal creation, goal
creation was capped by the plans that waited for the owner and never ran in a build lane. Real code in planted roots (the Deadlock
fixture of tests/test_g0641_gap_deadlock.py); only the lane, the planning run and the counts of a goal's tasks are stood in.
Method copied from a Kubernetes work queue: items that block most go first, a retry is rate limited, and the holds are named."""
import types
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, roundloop, taskqueue


class Order(Deadlock):
    def test_the_row_that_blocks_most_goes_first_then_the_oldest(self):
        taskqueue.add_row(self.root, "task", "Shadow: a plain old row", "x", self.when, True)
        fill(self.root, self.when, 3)
        counts = {"G-M0900": 1, "G-M0901": 4, "G-M0902": 4}
        with mock.patch.object(gapfeed, "blocked_by", lambda root, title: counts.get(title.split(" ", 1)[0], 0)):
            row = gl._next_row(self.qctx())
        self.assertTrue(row.title.startswith("G-M0901 "), row.title)  # 4 blocked, and older than G-M0902

    def test_a_gap_row_still_comes_before_a_plain_row(self):
        taskqueue.add_row(self.root, "task", "Shadow: a plain old row", "x", self.when, True)
        fill(self.root, self.when, 1)
        self.assertIn(gapfeed.MARK, gl._next_row(self.qctx()).title)

    def test_blocked_by_counts_the_unfinished_tasks_of_the_goal(self):
        goal = self.new_wait()
        self.assertGreaterEqual(gapfeed.blocked_by(self.root, gapfeed.title(goal, "T-01", "fix_cap")), 1)
        self.assertEqual(gapfeed.blocked_by(self.root, "no goal here"), 0)


class Rounds(Deadlock):
    def refuse_first_round(self):
        fill(self.root, self.when, 1)
        goal = self.plan_row()
        g = gs.read_goal(self.root, goal)
        gs.write_goal(self.root, goal, dict(g, refused="builder"))
        return int(g["created"])

    def test_round_two_waits_for_a_changed_input_or_the_minimum_wait(self):
        made = self.refuse_first_round()
        said = []
        early = gl.make_ctx(self.root, out=said.append, now=made + 16)
        self.assertIsNone(gl._next_row(early))
        self.assertTrue(any("round 2 of 6 waits" in line for line in said), said)
        again = len(said)
        self.assertIsNone(gl._next_row(early))
        self.assertEqual(len(said), again)  # said once per round

    def test_after_the_wait_the_round_starts_and_says_why(self):
        made = self.refuse_first_round()
        said = []
        row = gl._next_row(gl.make_ctx(self.root, out=said.append, now=made + roundloop.ROUND_WAIT_S + 1))
        self.assertIsNotNone(row)
        text = " ".join(said)
        self.assertIn("was refused: the guide made no plan that could be built", text)
        self.assertIn("round 2 of 6", text)


class Lane(Deadlock):
    def test_a_gap_row_next_is_seen_and_a_plain_row_is_not(self):
        self.assertFalse(goalloop._gap_row_next(self.qctx()))
        taskqueue.add_row(self.root, "task", "Shadow: a plain row", "x", self.when, True)
        self.assertFalse(goalloop._gap_row_next(self.qctx()))
        fill(self.root, self.when, 1)
        self.assertTrue(goalloop._gap_row_next(self.qctx()))

    def test_a_build_lane_plans_a_gap_row_and_the_owner_cap_does_not_hold_it(self):
        fill(self.root, self.when, 1)
        st = types.SimpleNamespace(plan_held=[], planned=False, plan_passes=0, plan_misses=0, plan_fail_hist=[], plan_fail_seeded=True,
                                   note=lambda ctx, line: None, note_once=lambda ctx, key, line: None)
        seen = {}

        def wants(ctx, goal, held=None, gap=False):
            seen["gap"] = gap
            return {"g": 1}

        ctx = self.qctx()
        with mock.patch.object(goalloop, "lane", lambda environ=None: goalloop.BUILD_LANE), \
                mock.patch.object(goalloop, "_wants_plan", wants), mock.patch.object(goalloop, "_plan_once", lambda *a: "made"), \
                mock.patch.object(goalloop, "_build_left", lambda: None), mock.patch.object(goalloop, "_owner_waiting_goals", lambda c: ["a"] * 5):
            self.assertEqual(goalloop._keep_ready(ctx, goalloop.ALL, st), "made")
        self.assertTrue(seen["gap"])

    def test_a_build_lane_with_no_gap_row_still_plans_nothing(self):
        st = types.SimpleNamespace(plan_held=[], note=lambda ctx, line: None)
        with mock.patch.object(goalloop, "lane", lambda environ=None: goalloop.BUILD_LANE):
            self.assertEqual(goalloop._keep_ready(self.qctx(), goalloop.ALL, st), "skipped")

    def test_the_owner_cap_holds_a_plain_row_and_not_a_gap_row(self):
        ctx = self.qctx()
        with mock.patch.object(goalloop, "_owner_waiting_count", lambda c: 5), mock.patch.object(goalloop, "_halt", lambda c, g: None):
            self.assertIsNone(goalloop._wants_plan(ctx, goalloop.ALL))


class SliceEnd(Deadlock):
    def test_the_holds_come_first_with_counts(self):
        text = goalloop.slice_end_text(0, 747, 4, 7, 6, 5)
        self.assertEqual(text, "Slice end: no PR because: 4 task(s) wait for your answer at ask; 7 wait for gap rows; "
                               "6 plan(s) wait for the panel or you; 5 goal(s) are halted")
        self.assertNotIn("a build needs", text)

    def test_the_clock_is_named_only_when_it_is_the_only_reason(self):
        self.assertEqual(goalloop.slice_end_text(0, 347, 0, 0),  # G-0694a: the floor is 420 s (was 900)
                         "Slice end: no PR because: no build could start (347 s left, a build needs 420 s)")
