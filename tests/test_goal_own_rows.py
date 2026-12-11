"""G-0130: a guide start closes only the `could not start` rows of its own goal, each with one logbook line that gives
the reason, and none on a budget reservation alone."""

import unittest

from tests.goal import cmdsupport as cs
from umwayi import budget, logbook, taskqueue
from umwayi import goalrun as gr
from umwayi import goalstate as gs


def title(goal, word="rules_said_ask"):
    return f"Goal {goal} could not start its planning run ({word})"


class OwnRowsTests(cs.CmdCase):
    def seed(self, goal, word="rules_said_ask"):
        return taskqueue.add(self.root, "decision", title(goal, word), "Read it.", self.when).id

    def run_start(self, script=None):
        """`goal start` with a good plan by default. Returns the exit code."""
        script = {"steps": [cs.plan_line()], "spend": 5} if script is None else script
        return cs.gl.dispatch(self.ctx([script]), cs.ARGS["start"](cs.GOAL_TEXT, "claude-guide", 20))

    def row(self, row_id):
        return next(r for r in taskqueue.list_rows(self.root) if r.id == row_id)

    def line_of(self, row_id):
        lines = (self.root / "queue.md").read_bytes().split(b"\n")
        return next(x for x in lines if x.startswith(f"| {row_id} |".encode()))

    def entries(self):
        return logbook.read_checked(self.root)

    def closes(self):
        return [e for e in self.entries() if e.source == "umwayi queue close"]

    def test_a_guide_start_closes_the_open_row_of_its_own_goal(self):
        row = self.seed("G-0001")
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual(gs.list_goals(self.root), ["G-0001"])
        self.assertEqual(self.children.started(), 1)
        self.assertEqual(self.row(row).status, "closed")

    def test_rows_of_a_lower_or_a_higher_goal_stay_open_and_unchanged(self):
        self.assertEqual(self.run_start(), 0, self.err)  # makes G-0001, so the next run is G-0002
        others = [self.seed("G-0001"), self.seed("G-0003"), self.seed("G-0099"), self.seed("G-00002")]
        own = self.seed("G-0002")
        before = {r: self.line_of(r) for r in others}
        self.assertEqual(self.run_start(), 0, self.err)
        self.assertEqual(gs.list_goals(self.root), ["G-0001", "G-0002"])
        self.assertEqual({r: self.line_of(r) for r in others}, before)
        self.assertEqual([self.row(r).status for r in others], ["open"] * 4)
        self.assertEqual(self.row(own).status, "closed")

    def test_each_closed_row_gets_exactly_one_logbook_line_with_the_row_and_the_reason(self):
        rows = [self.seed("G-0001", w) for w in ("rules_said_ask", "run_lock_busy", "agent_cannot_be_gated")]
        seen = len(self.entries())
        self.assertEqual(self.run_start(), 0, self.err)
        reason = "reason: the guide of goal G-0001 started, so its could not start row no longer holds"
        new = self.entries()[seen:]
        for row in rows:
            with self.subTest(row):
                named = [e for e in new if row in e.added]
                self.assertEqual([e.source for e in named], ["umwayi queue close"])
                self.assertTrue(named[0].added.startswith(f"{row} closed on "), named[0].added)
                self.assertTrue(named[0].added.endswith("; " + reason), named[0].added)
        self.assertEqual(len(self.closes()), len(rows))

    def test_a_reservation_with_no_guide_output_and_a_failing_exit_closes_no_row(self):
        row = self.seed("G-0001")
        before = self.line_of(row)
        self.assertEqual(self.run_start({"steps": [{"exit": 2}], "spend": None}), 2)  # reserved, never settled
        self.assertEqual(self.children.started(), 1)
        self.assertEqual([r.agent for r in budget.read_ledger(self.root).reserves.values()], ["claude-guide"])
        self.assertEqual(self.line_of(row), before)
        self.assertEqual(self.closes(), [])

    def test_other_output_or_another_nonce_with_a_failing_exit_closes_no_row(self):
        row = self.seed("G-0001")
        steps = [{"print": "No: the start entry could not be written."},
                 {"result": "UMWAYI-PLAN", "nonce": "wrong"}, {"exit": 2}]
        self.assertEqual(self.run_start({"steps": steps, "spend": 5}), 2)
        self.assertEqual(self.row(row).status, "open")
        self.assertEqual(self.closes(), [])

    def test_a_guide_that_answered_and_then_failed_closes_its_own_row(self):
        row = self.seed("G-0001")
        self.assertEqual(self.run_start({"steps": [cs.plan_line(), {"exit": 2}], "spend": 5}), 2)
        self.assertEqual(self.row(row).status, "closed")

    def test_a_close_without_a_reason_writes_the_entry_as_before(self):
        row = self.seed("G-0001")
        taskqueue.close(self.root, row, self.when)
        self.assertEqual([e.added for e in self.closes()], [f"{row} closed on {self.when} (status open to closed)"])

    def test_a_reason_of_more_than_one_line_is_refused_and_nothing_changes(self):
        row = self.seed("G-0001")
        before = self.line_of(row)
        with self.assertRaises(gr.UsageError):
            taskqueue.close(self.root, row, self.when, reason="one\ntwo")
        self.assertEqual(self.line_of(row), before)
        self.assertEqual(self.closes(), [])


if __name__ == "__main__":
    unittest.main()
