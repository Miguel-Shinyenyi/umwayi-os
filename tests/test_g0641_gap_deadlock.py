"""G-0641 (R9, Modal run e2e29): five gap rows were held by goal creation goals whose plans wait (for the owner, the plan lane, the panel).
Their rounds never advanced, so the 7 tasks that waited for a free row waited for ever, and `Blocked, the panel cannot free it` was no
queue task. Real code in planted roots; the only stand ins are those of tests/test_g0556_gap_waits.py. Method copied from a job queue
with a dead letter queue (Sidekiq, SQS): a parked job does not hold a worker slot, and the dead letter has an owner row."""
from pathlib import Path
from unittest import mock

from deploy import panelstep
from tests.goal import cmdsupport as cs
from tests.test_g0556_gap_waits import Waits, fill
from umwayi import gapfeed, goal as gl, goalstate as gs, roundloop, taskqueue


class Deadlock(Waits):
    def setUp(self):
        super().setUp()
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        self.said = []

    def qctx(self):
        return gl.make_ctx(self.root, out=self.said.append)

    def plan_row(self):
        """One goal creation round: `goal next` plans the next row that is not in work; the plan waits (not approved)."""
        text = gl._next_text(self.qctx())
        self.assertEqual(self.call("start", text, "claude-guide", 20, scripts=[{"steps": [cs.plan_line(2, 40)], "spend": 5}]), 0, self.err)
        return gs.list_goals(self.root)[-1]

    def held_by_waiting_plans(self, n=gapfeed.MAX_OPEN):
        fill(self.root, self.when, n)
        return [self.plan_row() for _ in range(n)]

    def new_wait(self):
        return self.parked(self.cap_goal, "exit_code", "exit_code")


class Reproduce(Deadlock):
    def test_five_rows_held_by_waiting_plans_do_not_block_a_new_gap(self):
        plans = self.held_by_waiting_plans()
        self.assertEqual([gs.read_goal(self.root, g)["approved"] for g in plans], [False] * 5)
        self.assertEqual(len([r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]), 5)
        goal = self.new_wait()
        self.assertTrue(self.hand(goal), self.out)
        self.assertNotIn("waits for a free gap row", " ".join(self.out))
        self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))

    def test_the_count_and_the_holders_leave_out_a_row_whose_plan_waits(self):
        self.held_by_waiting_plans(2)
        taskqueue.add_row(self.root, "task", gapfeed.title("G-M0950", "T-01", "fix_cap"), "x", self.when, True)  # no goal yet: it holds a slot
        self.assertEqual(gapfeed.open_count(self.root), 1)
        self.assertEqual(len(gapfeed.holders(self.root).split(", ")), 1)

    def test_a_row_whose_plan_is_approved_holds_its_slot(self):
        fill(self.root, self.when, 1)
        goal = self.plan_row()
        self.assertEqual(gapfeed.open_count(self.root), 0)
        gs.write_goal(self.root, goal, dict(gs.read_goal(self.root, goal), approved=True))
        self.assertEqual(gapfeed.open_count(self.root), 1)


class FreedWithoutPlanning(Deadlock):
    def stop_rounds(self, row_id, n=roundloop.ROUNDS):
        for _ in range(n):
            goal = self.plan_row()
            gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))

    def test_a_row_whose_plans_were_all_stopped_is_freed_by_the_sweep_with_no_plan(self):
        fill(self.root, self.when, 1)
        row = taskqueue.open_tasks(self.root)[0]
        self.stop_rounds(row.id)
        self.assertEqual(taskqueue.find_open(self.root, "task", row.title).id, row.id)
        before = len(gs.list_goals(self.root))
        gl.free_held_rows(self.qctx())
        self.assertIsNone(taskqueue.find_open(self.root, "task", row.title))
        self.assertEqual(len(gs.list_goals(self.root)), before, "the sweep makes no plan")

    def test_the_sweep_leaves_a_row_whose_plan_waits_and_a_row_with_no_plan(self):
        fill(self.root, self.when, 2)
        self.plan_row()
        gl.free_held_rows(self.qctx())
        self.assertEqual(len(taskqueue.open_tasks(self.root)), 2)

    def test_the_panel_sweeps_before_it_says_it_waits(self):
        fill(self.root, self.when, gapfeed.MAX_OPEN)
        row = taskqueue.open_tasks(self.root)[0]
        self.stop_rounds(row.id)
        goal = self.new_wait()
        self.assertTrue(self.hand(goal), self.out)
        self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))


class PlanLaneOrder(Deadlock):
    def test_a_held_gap_row_is_planned_before_an_older_plain_row(self):
        plain = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when)
        fill(self.root, self.when, 1)
        held = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        self.assertEqual(taskqueue.open_tasks(self.root)[0].id, plain.id)
        self.assertEqual(gl._next_row(self.qctx()).id, held.id)


class BlockedHasARow(Deadlock):
    def test_the_blocked_line_comes_with_one_queue_task_row(self):
        fill(self.root, self.when)
        goal = self.new_wait()
        said = []
        with mock.patch.object(gapfeed, "say", said.append):
            for _ in range(gapfeed.MAX_FULL_PASSES):
                self.hand(goal)
        self.assertTrue(self.out[0].startswith("Blocked, the panel cannot free it"), self.out)
        rows = [r for r in taskqueue.open_tasks(self.root) if goal in r.title and gapfeed.MARK not in r.title]
        self.assertEqual(len(rows), 1, [r.title for r in taskqueue.open_tasks(self.root)])
        self.assertIn("gap_rows_blocked", rows[0].title)
        queued = [x for x in said if x.startswith("Gap queued")]  # G-0666d: the full once line ("Gap not queued ... N of 5 are open") is said as well, once
        self.assertEqual(queued, ["Gap queued: %s for goal %s task T-01 (reason gap_rows_blocked)" % (rows[0].id, goal)])
        self.hand(goal)  # a later pass adds no second row
        self.assertEqual(len([r for r in taskqueue.open_tasks(self.root) if goal in r.title and gapfeed.MARK not in r.title]), 1)
