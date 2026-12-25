"""G-0506 (owner order, 2026-12-23): needs-you items go back to goal creation and loop until they match the needed intent, until they
are a feature the project needs, or they are discarded in the fifth loop. Planted root, fake main goal, fake judges, no network.
(1) one cap of 6 plans; (2) a row that asks the owner to decide goes round too; (3) a failed task is made again as a new task;
(4) a goal made from the main goal; (5) every round that asks the panel counts once against the 12 a day."""
import datetime
import json
from pathlib import Path
from unittest import mock

from deploy import autocount, maingoal, panelstep
from tests.goal import cmdsupport as cs
from tests.test_g0437_panel_answers_needs_you import RoundCase
from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalstate as gs, needsyou, roundloop, taskqueue

MAIN_GOAL = """# Main goal

Make the average person an agentic engineer.

## Where this ends

A person with no training builds and ships a small project with the helpers.

## Current module

Notes keeper

## Notes keeper

Keep small notes in a file and print them.
"""
GAP_GOAL, GAP_TASK = "G-0001", "T-01"


class OneCap(Case):
    def test_every_cap_is_five_and_the_loop_ends_in_the_fifth_round(self):
        self.assertEqual((gs.MAX_PLAN_ROUNDS, needsyou.MAX_PLAN_ROUNDS, roundloop.ROUNDS), (6, 6, 6))
        self.assertEqual(roundloop.decide(5), roundloop.AGAIN)
        self.assertEqual(roundloop.decide(6), roundloop.DISCARD)


class RowCase(Case):
    def setUp(self):
        super().setUp()
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def qctx(self):
        return gl.make_ctx(self.root, out=self.said.append)

    def row(self, rid):
        return next(r for r in taskqueue.list_rows(self.root) if r.id == rid)

    def plan_again(self):
        text = gl._next_text(self.qctx())
        self.assertEqual(self.call("start", text, "claude-guide", 20, scripts=[{"steps": [cs.plan_line(2, 40)], "spend": 5}]), 0, self.err)
        return gs.list_goals(self.root)[-1], text

    def stop(self, goal):
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))

    def go_round(self, rid, rounds=6):
        texts = []
        for n in range(1, rounds + 1):
            goal, text = self.plan_again()
            texts.append(text)
            self.assertIn(f"Goal creation: row {rid} round {n} of 6", self.said)
            self.assertEqual(self.row(rid).status, "open")
            self.stop(goal)
        return texts


class AskRows(RowCase):
    def test_a_row_that_asks_the_owner_goes_round_five_times_and_is_closed_with_the_ask_word(self):
        row, _ = taskqueue.add_gap(self.root, GAP_GOAL, GAP_TASK, "fix_cap", self.when)
        self.assertTrue(taskqueue.asks_the_owner(row.title))
        texts = self.go_round(row.id)
        self.assertIn("this row asks the owner to decide", texts[0])
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertEqual(self.row(row.id).status, "closed")
        self.assertIn(f"Goal creation: row {row.id} discarded after 6 rounds (reason owner_ask_unanswered)", self.said)

    def test_a_never_panel_ask_stays_a_recommendation_for_the_owner(self):
        row, _ = taskqueue.add_row(self.root, "task", f"Goal {GAP_GOAL} task {GAP_TASK} ended with a known limit",
                                   "Read the part, then decide whether to plan a task for the gap: change the secret key.", self.when, True)
        self.assertTrue(taskqueue.asks_the_owner(row.title))
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertEqual(self.row(row.id).status, "open")
        self.assertFalse(any("round 1 of 6" in line for line in self.said))
        self.assertTrue(any("ask you to decide about a gap" in line for line in self.said))

    def test_a_failed_gap_with_a_never_panel_cause_stays_with_the_owner(self):
        row, _ = taskqueue.add_gap(self.root, GAP_GOAL, GAP_TASK, "failed", self.when, cause="budget_said_ask")
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertEqual(self.row(row.id).status, "open")


class FailedTask(RowCase):
    def test_a_failed_task_is_made_again_as_a_new_task_goes_round_and_is_not_fed_again_when_discarded(self):
        rid = gapfeed.feed_failed(self.root, GAP_GOAL, GAP_TASK, "tests", False, self.when)
        self.assertIsNotNone(rid)
        self.assertEqual(self.row(rid).title, gapfeed.title(GAP_GOAL, GAP_TASK, "failed_tests"))
        texts = self.go_round(rid)
        self.assertIn("failed_tests", texts[0])
        self.assertIn("Round 6 of 6", texts[-1])
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertEqual(self.row(rid).status, "closed")
        self.assertIn(f"Goal creation: row {rid} discarded after 6 rounds (reason plan_stopped)", self.said)
        self.assertIsNone(gapfeed.feed_failed(self.root, GAP_GOAL, GAP_TASK, "tests", False, self.when))  # same failure: no new row
        self.assertEqual(len(gs.list_goals(self.root)), 6)

    def test_a_task_that_used_its_fix_tries_is_fed_with_the_fix_cap_word(self):
        rid = gapfeed.feed_failed(self.root, GAP_GOAL, GAP_TASK, "whatever", True, self.when)
        self.assertIn("fix_cap", self.row(rid).title)
        self.assertIsNone(gapfeed.feed_failed(self.root, GAP_GOAL, GAP_TASK, "budget", False, self.when))  # money is the owner's


class MainGoalRounds(RoundCase):
    """A goal made from the main goal: the guide's row, planned by `goal next`, voted, refused 6 times, then discarded; a task of it that parks
    needs owner re-enters the loop."""

    def setUp(self):
        super().setUp()
        Path(self.root, "main-goal.md").write_text(MAIN_GOAL, encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)
        self.verdicts = {"muse-code": "reject", "opencode": "reject"}

    def make_row(self):
        def run(root, guide, prompt):
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            left = [{"title": "Add a command that prints the notes", "what": "Make `notes print` print the file. Check: a unittest."}]
            return f'{maingoal.TAG} {nonce} ' + json.dumps({"there": False, "left": left})
        answer = maingoal.ask(self.root, "claude-guide", self.when, run=run, out=self.out.append)
        self.assertIsNotNone(answer)
        rows = taskqueue.open_tasks(self.root)
        self.assertEqual(len(rows), 1, self.out)
        self.assertTrue(rows[0].title.startswith(maingoal.ROW_PREFIX))
        return rows[0].id

    def qctx(self):
        return gl.make_ctx(self.root, out=self.out.append)

    def test_a_goal_is_made_from_the_main_goal_voted_refused_five_times_and_discarded(self):
        rid = self.make_row()
        self._row = rid
        for n in range(1, 7):
            row = gl._next_row(self.qctx())
            self.assertIsNotNone(row, (n, self.out))  # a row of the main goal is a row of its current module
            self.assertEqual(row.id, rid)
            goal = self.row_goal()
            self.assertTrue(gs.read_goal(self.root, goal)["text"].startswith(f"Plan the queue task {rid}:"))
            self.assertEqual(self.vote(goal), "replan" if n < 6 else "refuse", (n, self.out))
            self.assertEqual(gs.read_goal(self.root, goal)[gs.ROUNDS_KEY], n)
            self.stop(goal)
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertEqual(next(r for r in taskqueue.list_rows(self.root) if r.id == rid).status, "closed")
        self.assertTrue(any(f"Goal creation: row {rid} discarded after 6 rounds (reason judges_refuse)" in line for line in self.out), self.out)
        self.assertEqual(len(gs.list_goals(self.root)), 6)

    def stop(self, goal):
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))

    def test_a_task_of_it_that_parks_needs_owner_re_enters_the_loop(self):
        rid = self.make_row()
        self._row = rid
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "leftover", when=self.when, now=self.clock())
        gap = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        row = gl._next_row(self.qctx())  # G-0641 (R9): the gap row first (a held slot is planned or freed first), then the main goal row
        self.assertEqual(row.id, gap.id, self.out)
        self.assertIn(f"Goal creation: row {gap.id} round 1 of 6", self.out)
        taskqueue.close(self.root, gap.id, self.when, reason="planned elsewhere in this test")
        row = gl._next_row(self.qctx())
        self.assertEqual(row.id, rid)


class DayCount(RoundCase):
    """Each round that asks the panel counts once like a replan; the 13th does not run and the hard stop line is printed."""

    def setUp(self):
        super().setUp()
        self.day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        self.verdicts = {"muse-code": "reject", "opencode": "reject"}

    def test_a_round_counts_only_when_it_asks_the_panel(self):
        goal = self.row_goal()  # planning a round by `goal next` is no automatic answer
        self.assertEqual(autocount.read_count(self.root, self.day), 0)
        self.verdicts = {"muse-code": "approve", "opencode": "approve"}
        self.assertNotEqual(self.vote(goal), "replan", self.out)  # an accepted plan asks no second round
        self.assertEqual(autocount.read_kinds(self.root, self.day).get("replan", 0), 0)

    def test_round_n_counts_once_and_the_thirteenth_does_not_run(self):
        for n in range(1, 5):
            goal = self.row_goal()
            self.assertEqual(self.vote(goal), "replan", self.out)
            self.assertEqual(autocount.read_count(self.root, self.day), n)
            self.assertEqual(autocount.read_kinds(self.root, self.day)["replan"], n)
            gs.stop_goal(self.root, goal, "owner", when=self.when, now=int(self.clock()))
        folder = Path(self.root) / autocount.MARKER_DIR
        (folder / f"{autocount.COUNT_PREFIX}{self.day}").write_text("12\n", encoding="ascii")
        goal = self.row_goal()
        before = len(self.out)
        self.assertNotEqual(self.vote(goal), "replan", self.out)
        self.assertEqual(autocount.read_count(self.root, self.day), 12)
        self.assertTrue(any("is not made again today" in line for line in self.out[before:]), self.out)  # G-0488: the refusal stands, no hard stop line here
        shown = []
        self.assertFalse(autocount.allowed(self.root, shown.append, self.day))  # the next automatic step prints the hard stop line
        self.assertIn("hard stop of 12", shown[0])
        self.assertIn("(12 today)", shown[0])
