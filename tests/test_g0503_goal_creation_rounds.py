"""G-0503 (owner, 2026-12-23): an item that did not reach an accepted plan goes round goal creation, up to 6 rounds, then is discarded.
Planted root with a fake main goal, no network, no helper. A task of a goal parks `needs owner` (a gap), the gap feed makes a queue row,
and `goal next` plans the row again after each stop, with the reason carried, until the fifth round closes it."""
from pathlib import Path
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalstate as gs, roundloop, taskqueue


class RoundLoopPure(Case):
    def test_decide_and_lines(self):
        self.assertEqual([roundloop.decide(n) for n in (0, 5, 6, 7)], ["again", "again", "discard", "discard"])
        self.assertEqual(roundloop.round_line("Q-0001", 0), "Goal creation: row Q-0001 round 1 of 6")
        self.assertEqual(roundloop.discard_line("Q-0001", 6, "plan_stopped"), "Goal creation: row Q-0001 discarded after 6 rounds (reason plan_stopped)")
        self.assertEqual(roundloop.discard_line("Q-0001", 6, "Bad Word!"), "Goal creation: row Q-0001 discarded after 6 rounds (reason plan_stopped)")

    def test_reason_words_and_carry(self):
        self.assertEqual(roundloop.reason_word({"plan_reasons": {"words": {}}}), "judges_refuse")
        self.assertEqual(roundloop.reason_word({"refused": "unclear"}), "plan_refused")
        self.assertEqual(roundloop.reason_word({"refused": None}), "plan_stopped")
        self.assertEqual(roundloop.carry_block(0, {}), "")
        self.assertEqual(roundloop.carry_block(2, {"plan_reasons": {"x": 1}}), "")
        self.assertIn("plan 2 of this row made no plan that could be built (unclear). Round 3 of 6", roundloop.carry_block(2, {"refused": "unclear"}))


class RowRounds(Case):
    def setUp(self):
        super().setUp()
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def qctx(self):
        return gl.make_ctx(self.root, out=self.said.append)

    def rows(self):
        return {r.id: r for r in taskqueue.list_rows(self.root)}

    def plan_again(self):
        text = gl._next_text(self.qctx())
        self.assertEqual(self.call("start", text, "claude-guide", 20, scripts=[{"steps": [cs.plan_line(2, 40)], "spend": 5}]), 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        return goal, text

    def stop(self, goal):
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))

    def test_a_task_that_parks_needs_you_goes_round_five_times_then_is_discarded_and_is_not_fed_again(self):
        parked = self.g_approved()
        gs.change_state(self.root, parked, "T-01", "needs owner", "leftover", when=self.when, now=self.clock())
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        for n in range(1, 7):
            goal, text = self.plan_again()
            self.assertIn(f"Plan the queue task {row.id}:", text)
            self.assertIn(f"Goal creation: row {row.id} round {n} of 6", self.said)
            if n > 1:
                self.assertIn(f"plan {n - 1} of this row was stopped before it was approved. Round {n} of 6", text)
            self.assertEqual(self.rows()[row.id].status, "open")
            self.stop(goal)
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertEqual(self.rows()[row.id].status, "closed")
        self.assertIn(f"Goal creation: row {row.id} discarded after 6 rounds (reason plan_stopped)", self.said)
        self.assertEqual(len(gs.list_goals(self.root)), 7)  # the parked goal and six plans
        # the same gap parks again: it is not queued a second time
        gs.change_state(self.root, parked, "T-01", "queued", "answered", when=self.when, now=self.clock())
        gs.change_state(self.root, parked, "T-01", "needs owner", "leftover", when=self.when, now=self.clock())
        self.assertEqual([r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title], [])

    def test_a_closed_row_leaves_one_logbook_line_with_the_cause_even_when_the_pass_runs_twice(self):
        from umwayi import logbook
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        for _ in range(6):
            goal, _t = self.plan_again()
            self.stop(goal)
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertIsNone(gl._next_row(self.qctx()))  # the second pass
        line = f"Goal creation: row {row} closed after 6 rounds (reason plan_stopped)"
        hits = [e for e in logbook.read_checked(self.root) if line in e.added]
        self.assertEqual(len(hits), 1, [e.added for e in logbook.read_checked(self.root)][-3:])
        self.assertEqual(sum(1 for x in self.said if "discarded after 6 rounds" in x), 1)

    def test_a_row_whose_fifth_plan_is_not_stopped_is_in_work_and_is_not_discarded(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        for _ in range(5):
            goal, _t = self.plan_again()
            self.stop(goal)
        goal, _t = self.plan_again()  # the fifth plan waits for approval
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertEqual(self.rows()[row].status, "open")
        self.assertFalse(any("discarded" in line for line in self.said))

    def test_a_never_panel_cause_is_not_fed_so_it_never_enters_the_loop(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "config", when=self.when, now=self.clock())
        self.assertEqual([r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title], [])
