"""G-0666d (Modal run e2e31): five gap rows held every slot, 20 goals waited for a free row, each row waited for goal creation, and goal
creation waited for a vote with one judge. Real code in planted roots (the Deadlock fixture of tests/test_g0641_gap_deadlock.py); only the
planning run, the clock and the plan lane gates are stood in. Method copied from a work queue with a dead letter queue (SQS, Sidekiq): an
item that shows no change for a fixed number of rounds is parked, visibly, and holds no slot."""
from unittest import mock

from deploy import panelstep
from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0556_gap_waits import fill
from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, roundloop, taskqueue

T0 = 1_800_000_000


class Park(Deadlock):
    def sweep(self, now):
        said = []
        gl.park_stale_rows(gl.make_ctx(self.root, out=said.append, now=now))
        return said

    def closed_titles(self):
        return [r.title for r in taskqueue.list_rows(self.root, "closed", "task")]

    def test_the_round_is_the_goal_creation_round(self):
        self.assertEqual(gapfeed.ROUND_S, roundloop.ROUND_WAIT_S)
        self.assertEqual(gapfeed.ROUNDS_BEFORE_PARK, 3)
        self.assertEqual(gapfeed.MAX_OPEN, 5)

    def test_a_row_with_no_change_is_parked_after_three_rounds_and_frees_its_slot(self):
        fill(self.root, self.when, 2)  # their goals do not exist: the task can never start
        said = []
        for i in range(gapfeed.ROUNDS_BEFORE_PARK):
            said += self.sweep(T0 + i * gapfeed.ROUND_S)
            self.assertEqual(gapfeed.open_count(self.root), 2, "round %d" % i)
        said += self.sweep(T0 + gapfeed.ROUNDS_BEFORE_PARK * gapfeed.ROUND_S)
        self.assertEqual(gapfeed.open_count(self.root), 0)
        self.assertEqual(len(said), 2, said)
        self.assertIn("gap_goal_missing", said[0])
        self.assertEqual(len(self.closed_titles()), 2, "nothing is deleted")
        self.assertEqual(self.sweep(T0 + 9 * gapfeed.ROUND_S), [], "said once")

    def test_calls_inside_one_round_count_once(self):
        fill(self.root, self.when, 1)
        for i in range(20):
            self.sweep(T0 + i)
        self.assertEqual(gapfeed.open_count(self.root), 1)

    def test_a_parked_row_is_not_fed_again(self):
        fill(self.root, self.when, 1)
        title = taskqueue.open_tasks(self.root)[0].title
        for i in range(gapfeed.ROUNDS_BEFORE_PARK + 1):
            self.sweep(T0 + i * gapfeed.ROUND_S)
        self.assertTrue(gapfeed.closed_gap(self.root, title))
        goal, task = title.split(" ")[:2]
        self.assertIsNone(gapfeed.feed_failed(self.root, goal, task, "x", True, self.when))
        self.assertEqual(gapfeed.open_count(self.root), 0)

    def test_a_row_whose_plan_waits_is_never_parked(self):
        fill(self.root, self.when, 1)
        self.plan_row()
        for i in range(gapfeed.ROUNDS_BEFORE_PARK + 3):
            self.sweep(T0 + i * gapfeed.ROUND_S)
        self.assertEqual(len(taskqueue.open_tasks(self.root)), 1)

    def test_a_plan_made_anywhere_is_progress_for_a_row_nobody_planned(self):
        fill(self.root, self.when, 2)
        for i in range(gapfeed.ROUNDS_BEFORE_PARK):
            self.sweep(T0 + i * gapfeed.ROUND_S)
        self.plan_row()  # goal creation works: the second row is only waiting its turn
        self.sweep(T0 + gapfeed.ROUNDS_BEFORE_PARK * gapfeed.ROUND_S)
        self.assertEqual(len(taskqueue.open_tasks(self.root)), 2)

    def test_a_halted_goal_gives_the_halted_word(self):
        goal = self.new_wait()
        taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)
        said = []
        for i in range(gapfeed.ROUNDS_BEFORE_PARK + 1):
            said += self.sweep(T0 + i * gapfeed.ROUND_S)
        self.assertEqual(len(said), 1, said)
        self.assertIn("gap_goal_halted", said[0])

    def test_the_waiting_task_is_fed_when_a_parked_row_frees_a_slot(self):
        fill(self.root, self.when)
        goal = self.new_wait()
        self.assertTrue(self.hand(goal))
        self.assertIsNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))
        # G-0698: a row ages only inside the first DELIVER_WINDOW rows (G-0694b), so the rows behind it are parked in a later set of rounds
        for i in range(2 * (gapfeed.ROUNDS_BEFORE_PARK + 1)):
            self.sweep(T0 + i * gapfeed.ROUND_S)
        self.assertEqual(gapfeed.open_count(self.root), 0)
        self.assertTrue(self.hand(goal))
        self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))


class HandWord(Deadlock):
    def test_the_word_is_handed_only_when_a_row_is_open(self):
        fill(self.root, self.when)
        goal = self.new_wait()
        self.hand(goal)
        self.assertEqual(panelstep.hand_word(self.root, goal, "T-01"), panelstep.WAITING)
        taskqueue.close(self.root, taskqueue.open_tasks(self.root)[0].id, self.when, reason="test")
        self.hand(goal)
        self.assertEqual(panelstep.hand_word(self.root, goal, "T-01"), panelstep.HANDED)

    def test_a_goal_that_cannot_be_read_is_waiting(self):
        self.assertEqual(panelstep.hand_word(self.root, "G-M0001", "T-01"), panelstep.WAITING)


class HaltedGetsARowOrOneLine(Deadlock):
    def test_a_full_cap_says_once_why_a_failed_goal_has_no_row(self):
        fill(self.root, self.when)
        said = []
        with mock.patch.object(gapfeed, "say", said.append):
            for _ in range(3):
                self.assertIsNone(gapfeed.feed_failed(self.root, "G-M0011", "T-01", "scope", False, self.when))
        self.assertEqual(len(said), 1, said)
        self.assertIn("5 of 5 gap rows are open", said[0])

    def test_a_freed_slot_takes_the_failed_goal(self):
        fill(self.root, self.when)
        with mock.patch.object(gapfeed, "say", lambda line: None):
            self.assertIsNone(gapfeed.feed_failed(self.root, "G-M0011", "T-01", "scope", False, self.when))
            taskqueue.close(self.root, taskqueue.open_tasks(self.root)[0].id, self.when, reason="test")
            self.assertIsNotNone(gapfeed.feed_failed(self.root, "G-M0011", "T-01", "scope", False, self.when))


class Twins(Deadlock):
    def two_rows(self):
        """One goal with two tasks of the same files, both parked as fix_cap: two rows of one cause."""
        goal = self.g_approved(2)
        for task in ("T-01", "T-02"):
            gs.change_state(self.root, goal, task, "needs owner", "fix_cap", when=self.when, now=self.clock())
            taskqueue.add_row(self.root, "task", gapfeed.title(goal, task, "fix_cap"), "x", self.when, True)
        return goal, "T-01", "T-02"

    def test_two_rows_of_one_cause_and_files_make_one_goal(self):
        goal, first, second = self.two_rows()
        t = gs.read_task(self.root, goal, second)
        t["packet"] = dict(t["packet"], files=list(gs.read_task(self.root, goal, first)["packet"]["files"]))
        gs.write_task(self.root, goal, second, t)
        files = [tuple(sorted(gs.read_task(self.root, goal, t)["packet"]["files"])) for t in (first, second)]
        self.assertEqual(files[0], files[1])
        self.assertTrue(files[0])
        self.plan_row()
        said = []
        self.assertIsNone(gl._next_row(gl.make_ctx(self.root, out=said.append)))
        self.assertTrue(any("has the same cause and the same files" in s for s in said), said)
        again = len(said)
        gl._next_row(gl.make_ctx(self.root, out=said.append))
        self.assertEqual(len(said), again, "said once")

    def test_rows_with_other_files_or_other_causes_are_both_planned(self):
        goal, first, second = self.two_rows()
        t = gs.read_task(self.root, goal, second)
        t["packet"] = dict(t["packet"], files=["umwayi/other.py"])
        gs.write_task(self.root, goal, second, t)
        self.plan_row()
        self.assertIsNotNone(gl._next_row(gl.make_ctx(self.root, out=lambda line: None)))


class ReadyCap(Deadlock):
    def test_a_gap_row_passes_a_waiting_plan_but_not_the_cap_of_ready_plans(self):
        fill(self.root, self.when, 1)
        ctx = self.qctx()
        with mock.patch.object(goalloop, "_halt", lambda c, g: None), mock.patch.object(goalloop, "_gate", lambda c: False), \
                mock.patch.object(goalloop, "_end_all", lambda c, s: (None, set())), \
                mock.patch.object(goalloop, "_recorded_planner", lambda c, g: {"g": 1}), \
                mock.patch.object(goalloop, "lane", lambda environ=None: goalloop.PLAN_LANE):
            with mock.patch.object(goalloop, "_ready_total", lambda c: goalloop._max_ready_plans() - 1):
                self.assertEqual(goalloop._wants_plan(ctx, goalloop.ALL, gap=True), {"g": 1})
            held = []
            with mock.patch.object(goalloop, "_ready_total", lambda c: goalloop._max_ready_plans()):
                self.assertIsNone(goalloop._wants_plan(ctx, goalloop.ALL, held=held, gap=True))
            self.assertEqual(held, ["enough plans ready"])
