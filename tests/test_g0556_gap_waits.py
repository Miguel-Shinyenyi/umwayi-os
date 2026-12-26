"""G-0556 (owner, 2026-12-24: "fix the panel gap first ... users building their projects will only interact with the chat"). Modal run e2e19:
tasks that waited as `fix_cap` or `leftover` were voted accept by both judges, then `Panel: G reason R is left to the owner: gap_rows_full`
(the cap of 5 open gap rows) or `gap_row_not_open` (a generic word for any reason), and nothing was built. Real code in planted roots: the
gap feed, the goal records, the queue file, the owner list, the notice list. The only stand ins are the judges, the main tip of git and
the one `goal answer` call (`give`), as in `tests/test_g0545_stuck_yes.py`. No clock: every call passes `when`."""
import dataclasses
from pathlib import Path
from unittest import mock

from deploy import panelstep, rootstate
from tests.goal import cmdsupport as cs
from tests.test_deploy_driver import Case as DriverCase, PROJECT, needs_usr1
from tests.test_g0503_goal_creation_rounds import RowRounds
from tests.test_g0545_stuck_yes import Stuck
from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, needsyou, panel, taskqueue

KEPT = {"panel": panel.MERGE}  # the vote row both judges left in an earlier slice


def fill(root, when, n=gapfeed.MAX_OPEN):
    """Open `n` gap rows of other tasks, so the cap is full."""
    for i in range(n):
        taskqueue.add_row(root, "task", gapfeed.title("G-M%04d" % (900 + i), "T-01", "fix_cap"), "x", when, True)


class Waits(Stuck):
    def setUp(self):
        super().setUp()
        self.given = []
        self.tip = "aaaaaaaaaaaa"
        p = mock.patch.object(panelstep, "_main_tip", lambda root: self.tip)
        p.start()
        self.addCleanup(p.stop)

    def give(self, root, goal, task, word, out):
        self.given.append(word)
        return True

    def hand(self, goal):
        self.out.clear()
        return panelstep.hand_voted(self.root, goal, "T-01", KEPT, self.when, self.out.append, give=self.give)

    def owner_list(self):
        return goalloop.waiting_for_owner(gl.make_ctx(self.root, out=lambda line: None))

    def handled(self):
        return goalloop.handled_lines(gl.make_ctx(self.root, out=lambda line: None))

    def closed_gap_goal(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)
        self.drop_rows()
        return goal


class RealWord(Waits):
    def test_the_line_names_the_real_reason_not_a_generic_word(self):  # 1)
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        with mock.patch.object(panelstep, "_hand_to_goal_creation", lambda *a, **k: "owner_cause"):
            self.assertFalse(self.hand(goal))
        self.assertEqual(self.out, ["Panel: %s T-01 reason fix_cap is left to the owner: owner_cause" % goal])
        self.assertFalse(any("gap_row_not_open" in o for o in self.out))

    def test_the_owners_causes_stay_the_owners(self):  # 5)
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        with mock.patch.object(needsyou, "owner_cause", lambda *a, **k: "budget_said_ask"):  # G-0653: owner_cause takes shadow=, the mock must accept it
            self.assertFalse(self.hand(goal))
            self.assertEqual(self.out, ["Panel: %s T-01 reason fix_cap is left to the owner: owner_cause" % goal])
        self.assertEqual((self.given, self.gaps(), gapfeed.waits(Path(self.root))), ([], [], {}))
        self.assertEqual(len(self.owner_list()), 1)


class CapFull(Waits):
    def test_a_full_cap_is_handed_with_one_fixed_line_and_no_owner_step(self):  # 2)
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        self.assertTrue(self.hand(goal))
        self.assertEqual(self.out, ["Handled, no action for you: goal %s task T-01 waits for a free gap row (5 of 5 open, held by %s)" % (goal, gapfeed.holders(self.root))])
        self.assertEqual(self.given, [])
        self.assertEqual(self.owner_list(), [])
        self.assertEqual(self.handled(), ["goal %s task T-01 (fix_cap): waits for a free gap row (5 of 5 open, held by %s)" % (goal, gapfeed.holders(self.root))])
        self.assertTrue(rootstate._handled(Path(self.root), goal, "T-01", "fix_cap"), "the Needs you notice does not count it")
        gate = goalloop._gate_all(gl.make_ctx(self.root, out=lambda line: None))[0]
        self.assertTrue(gate[0].startswith("Handled, no action for you: goal %s task T-01 waits for a free gap row (5 of 5 open, held by %s)" % (goal, gapfeed.holders(self.root))), gate)

    def test_the_vote_in_the_same_slice_does_the_same(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), (panelstep.WAITING, []), self.out)  # G-0666d: no gap row is open, so not `handed_to_goal_creation`
        self.assertEqual(self.left(), [])
        self.assertIn("Handled, no action for you: goal %s task T-01 waits for a free gap row (5 of 5 open, held by %s)" % (goal, gapfeed.holders(self.root)), self.out)

    def test_it_is_fed_as_soon_as_a_row_frees(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        self.hand(goal)
        taskqueue.close(self.root, self.gaps()[0].id, self.when, reason="test")  # a row frees
        self.assertTrue(self.hand(goal))
        self.assertEqual(len(self.gaps()), gapfeed.MAX_OPEN)
        self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))
        self.assertEqual(gapfeed.waits(Path(self.root)), {}, "the record is dropped once the row is open")
        self.assertEqual(self.owner_list(), [])

    def test_the_passes_are_counted_for_the_bound(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        for _i in range(gapfeed.MAX_FULL_PASSES + 3):
            self.assertTrue(self.hand(goal))
        self.assertEqual(gapfeed.waits(Path(self.root))["%s T-01 fix_cap" % goal]["passes"], gapfeed.MAX_FULL_PASSES + 3)

    def test_the_switch_word_zero_gives_the_owner_the_wait_again(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        self.hand(goal)
        with mock.patch.dict("os.environ", {needsyou.ENV: "0"}):
            self.assertEqual(len(self.owner_list()), 1)


class DeadLetter(RowRounds):
    """A row whose six rounds are used and that nobody discarded holds the cap. After MAX_FULL_PASSES the panel closes the oldest such row."""

    def park_with_full_cap(self):
        parked = self.g_approved()
        with mock.patch.object(gapfeed, "feed", lambda *a, **k: None):
            gs.change_state(self.root, parked, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        fill(self.root, self.when)
        return parked

    def test_the_oldest_row_with_all_rounds_used_is_closed_and_the_waiting_task_is_fed(self):
        parked = self.park_with_full_cap()
        old = taskqueue.open_tasks(self.root)[0]
        for _n in range(6):  # six refused plans of the oldest row: its rounds are used, nobody discarded it
            text = gl._next_text(self.qctx())
            self.assertIn("Plan the queue task %s:" % old.id, text)
            self.assertEqual(self.call("start", text, "claude-guide", 20, scripts=[{"steps": [cs.plan_line(2, 40)], "spend": 5}]), 0, self.err)
            self.stop(gs.list_goals(self.root)[-1])
        self.assertIsNone(gl.handled_gap(self.root, parked, "T-01", "fix_cap"))
        # G-0641: the panel frees a row whose rounds are used in its first pass (the sweep), it no longer waits MAX_FULL_PASSES passes
        self.said.clear()
        self.assertEqual(panelstep._settle_gap(self.root, parked, "T-01", "fix_cap", self.when, self.said.append), "handed", self.said)
        self.assertEqual([r.id for r in taskqueue.list_rows(self.root, "closed", "task")], [old.id])
        self.assertIsNotNone(gl.handled_gap(self.root, parked, "T-01", "fix_cap"))

    def test_a_row_still_in_its_rounds_is_never_closed(self):
        self.park_with_full_cap()
        self.assertIsNone(gl.expire_gap_row(self.root, self.when))
        self.assertEqual(sum(gapfeed.MARK in r.title for r in taskqueue.open_tasks(self.root)), gapfeed.MAX_OPEN)


class ClosedRow(Waits):
    def test_a_closed_row_is_one_retry_per_new_main_tip(self):  # 3)
        goal = self.closed_gap_goal()
        self.assertTrue(self.hand(goal))
        self.assertEqual(self.given, ["yes"])
        # R1-24 (G-0689b): the answer line ends with the research cite " Rule: no research needed (rule panel_answer)."
        self.assertTrue(self.out[-1].startswith(panelstep.LINE_RETRY % (goal, "T-01", "fix_cap", "aaaaaaaaaaaa")), self.out[-1])
        self.assertEqual(needsyou.recheck_count(self.root, goal, "T-01", "fix_cap"), 1)
        self.assertTrue(self.hand(goal))  # the same tip: the panel waits and asks nobody
        self.assertEqual(self.given, ["yes"])
        self.assertEqual(self.out, [panelstep.LINE_NEW_TIP % (goal, "T-01", 1, 5)])
        self.assertEqual(self.owner_list(), [])
        self.assertEqual(self.handled(), ["goal %s task T-01 (fix_cap): waits for the panel to retry it on a new main tip (1 of 5 rechecks used)" % goal])
        self.tip = "bbbbbbbbbbbb"
        self.assertTrue(self.hand(goal))
        self.assertEqual(self.given, ["yes", "yes"])

    def test_the_retries_are_bounded_and_the_end_is_no_never_the_owner(self):
        goal = self.closed_gap_goal()
        for n in range(needsyou.MAX_RECHECKS):
            self.tip = "%012d" % n
            self.assertTrue(self.hand(goal))
        self.assertEqual(self.given, ["yes"] * needsyou.MAX_RECHECKS)
        self.tip = "%012d" % 99
        self.assertTrue(self.hand(goal))
        self.assertEqual(self.given[-1], "no")
        self.assertEqual(len(self.given), needsyou.MAX_RECHECKS + 1)
        self.assertTrue(self.out[-1].startswith(panelstep.LINE_NO % (goal, "T-01", "fix_cap", needsyou.MAX_RECHECKS)), self.out[-1])  # R1-24: plus the research cite
        self.assertFalse(any("is left to the owner" in o for o in self.out))

    def test_the_vote_path_ends_in_no_with_no_new_vote_once_the_retries_are_used(self):
        goal = self.closed_gap_goal()
        for n in range(needsyou.MAX_RECHECKS):
            self.tip = "%012d" % n
            self.hand(goal)
        self.out.clear()
        self.given.clear()
        got = self.vote(goal, builders=("x",), give=self.give)
        self.assertEqual((got, self.given), ("answered_no", ["no"]), self.out)

    def test_the_real_goal_answer_stops_the_task_visibly(self):
        goal = self.closed_gap_goal()
        for _n in range(needsyou.MAX_RECHECKS):
            needsyou.bump(self.root, goal, "T-01", "fix_cap")
        self.assertFalse(needsyou.recheck_left(self.root, goal, "T-01", "fix_cap"))
        self.assertTrue(panelstep.hand_voted(self.root, goal, "T-01", KEPT, self.when, self.out.append), self.out)  # the real `goal answer`
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "owner"), self.out)

    def test_a_closed_gate_is_said_with_its_real_word_and_the_owner_keeps_the_wait(self):
        goal = self.closed_gap_goal()
        with mock.patch.object(panelstep, "_yes_rule", lambda *a: False):
            self.assertFalse(self.hand(goal))
        self.assertEqual(self.out, ["Panel: %s T-01 reason fix_cap is left to the owner: no_yes_rule" % goal])
        self.assertEqual(self.given, [])
        self.assertEqual(len(self.owner_list()), 1)


class NoRow(Waits):
    def test_a_row_that_could_not_be_written_is_tried_again_then_ends_as_a_closed_one(self):  # 4)
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        with mock.patch.object(gapfeed, "feed_failed", lambda *a, **k: None):
            for n in range(1, needsyou.MAX_RECHECKS + 1):
                self.assertTrue(self.hand(goal))
                self.assertEqual(self.out, [panelstep.LINE_ROW_AGAIN % (goal, "T-01", n, needsyou.MAX_RECHECKS)])
                self.assertEqual(self.owner_list(), [])
            self.assertEqual(self.given, [])
            self.assertTrue(self.hand(goal))
        self.assertEqual(self.given, ["no"])

    def test_the_row_is_written_when_the_next_pass_can(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        with mock.patch.object(gapfeed, "feed_failed", lambda *a, **k: None):
            self.assertTrue(self.hand(goal))
        self.assertTrue(self.hand(goal))
        self.assertEqual(len(self.gaps()), 1)
        self.assertEqual(self.given, [])


class NoIsAllowed(Waits):
    def test_the_table_and_the_gate_name_no_word(self):
        """`needsyou.TABLE` row `fix_cap` is PANEL and the recheck reasons hold `fix_cap` and `leftover`; `_yes_rule` asks the owner's rule for the
        action `panel_answer` with no word, and `goal answer` asks again with the word. `rules.yaml` is not changed."""
        self.assertEqual(needsyou.who("fix_cap"), needsyou.PANEL)
        self.assertTrue(needsyou.recheckable("fix_cap") and needsyou.recheckable("leftover"))


class GuardRows(Waits):
    def row(self, goal, task="T-01", path=".github/"):
        return taskqueue.add_row(self.root, "decision", "Guard: change to %s for task %s-%s needs the owner" % (path, goal, task), "x", self.when, True)[0]

    def open_guards(self):
        return [r.id for r in taskqueue.list_rows(self.root, "open", "decision") if r.title.startswith("Guard:")]

    def close(self, files):
        self.out.clear()
        return panelstep.close_stale_guards(self.root, self.when, self.out.append, files=files)

    def test_no_goal_no_task_or_no_branch_closes_with_one_line(self):
        goal = self.needs_owner("busy")
        missing = self.row("G-M0014")  # no such goal
        no_task = self.row(goal, "T-09")
        no_branch = self.row(goal)  # the task exists, no branch
        self.assertEqual(self.close(lambda r, g, t: None), [missing.id, no_task.id, no_branch.id])
        self.assertIn("Guard decision %s closed: no change found for goal G-M0014 task T-01" % missing.id, self.out)
        self.assertEqual(self.open_guards(), [])

    def test_a_branch_with_no_diff_under_the_path_closes(self):
        goal = self.needs_owner("busy")
        row = self.row(goal)
        self.assertEqual(self.close(lambda r, g, t: ["umwayi/x.py", ".githubx/y"]), [row.id])

    def test_a_real_guarded_change_stays_the_owners(self):
        goal = self.needs_owner("busy")
        row = self.row(goal)
        self.assertEqual(self.close(lambda r, g, t: ["umwayi/x.py", ".github/workflows/ci.yml"]), [])
        self.assertEqual(self.open_guards(), [row.id])

    def test_the_real_git_diff_with_no_branch_is_none(self):
        goal = self.needs_owner("busy")
        self.assertIsNone(panelstep._branch_files(self.root, goal, "T-01"))


@needs_usr1
class LoopRestart(DriverCase):
    """6) The loop ended by itself (no task it could start). The panel step then made a task startable: the loop starts again in the same slice.
    The real Driver.run with a fake clock and the fake loop of the driver tests, as `tests/test_g0496_loop_restart.py`."""

    def build(self, queued_after):
        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c")), slice_s=1800)
        self.modes("exit 0", "drain", "drain")
        d._work_kind, d._work_pr, d._work_done = None, None, False
        state = {"queued": frozenset()}

        def judge():
            self.clock += 160
            state["queued"] = queued_after

        for p in (mock.patch.object(d, "queued_tasks", lambda: state["queued"]), mock.patch.object(d, "loop_has_work", lambda: True),
                  mock.patch.object(d, "loop_interrupted", lambda ran_s: False),
                  mock.patch.object(d, "judge_new", judge), mock.patch.object(d, "merge_judged", lambda: 0),
                  mock.patch.object(d, "vote_waiting", lambda **kw: 0)):
            p.start()
            self.addCleanup(p.stop)
        return d

    def test_a_task_the_panel_made_startable_restarts_the_loop(self):
        d = self.build(frozenset({("G-0001", "T-01")}))
        d.run()
        self.assertGreaterEqual(len(self.spawned), 2, self.out)
        self.assertTrue(any(line.startswith("Loop: started again for the rest of the slice") for line in self.out), self.out)

    def test_a_loop_that_ended_with_nothing_new_does_not_restart(self):
        d = self.build(frozenset())
        r = d.run()
        self.assertEqual((len(self.spawned), r.reason), (1, "loop_ended"), self.out)


if __name__ == "__main__":
    import unittest
    unittest.main()
