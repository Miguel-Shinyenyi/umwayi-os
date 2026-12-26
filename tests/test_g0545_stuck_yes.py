"""G-0545 (Modal e2e18): both judges said yes for a `fix_cap` task and the line said `It waits for the owner (fix_cap: not a reason the
panel answers ...)`; the vote row stayed and the next slice only said `already_voted`. The table (docs/panel.md, Stuck tasks and who
answers) says a fix_cap wait that no builder swap answers, and a leftover wait that holds work, go to goal creation as a gap row. The
panel now does that when both judges vote, and says one fixed line when it leaves a wait to the owner. Planted root, fake judges."""
from unittest import mock

from tests.test_g0437_panel_answers_needs_you import Base
from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, taskqueue
from deploy import panelstep


class Stuck(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(gapfeed, "say", lambda line: None)
        p.start()
        self.addCleanup(p.stop)

    def gaps(self):
        return [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]

    def parked(self, make, *args):
        """Park the task with the loop's own feed back switched off, as when no row was ever fed (or the cap of open rows was full)."""
        with mock.patch.object(gapfeed, "feed", lambda *a, **k: None):
            return make(*args)

    def drop_rows(self):
        for r in self.gaps():
            taskqueue.close(self.root, r.id, self.when, reason="test")

    def left(self):
        return [o for o in self.out if "is left to the owner" in o]


class FixCap(Stuck):
    def test_yes_on_a_failed_check_ends_in_the_gap_row_and_the_task_is_handled(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        self.assertEqual(self.gaps(), [])  # no row was fed at the parking: the panel feeds it
        self.assertIsNone(gl.handled_gap(self.root, goal, "T-01", "fix_cap"))
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), (panelstep.HANDED, []), self.out)
        row = self.gaps()[0]
        self.assertIn("%s T-01 parked as fix_cap" % goal, row.title)
        self.assertEqual(gl.handled_gap(self.root, goal, "T-01", "fix_cap")[0], row.id)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        # R1-24 (G-0689b): a rule answer line ends with the research cite (" Rule: no research needed (rule panel_answer)."), so match the start
        self.assertTrue(any(x.startswith(panelstep.LINE_HANDED % (goal, "T-01", "fix_cap", row.id, 1, 6)) for x in self.out), self.out)
        self.assertEqual(self.left(), [])
        self.assertEqual(goalloop.waiting_for_owner(gl.make_ctx(self.root, out=lambda line: None)), [])

    def test_the_row_is_fed_once_a_second_vote_adds_none(self):
        goal = self.cap_goal("exit_code", "exit_code")
        self.run_vote(goal)
        self.run_vote(goal)
        self.assertEqual(len(self.gaps()), 1)

    def test_a_no_vote_does_the_same(self):
        goal = self.cap_goal("exit_code", "exit_code")
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), (panelstep.HANDED, []), self.out)
        self.assertEqual(len(self.gaps()), 1)

    def test_a_helper_fault_still_gets_the_next_builder(self):
        goal = self.cap_goal("no_model", "no_model")
        self.assertEqual(self.run_vote(goal)[0], "answered_yes")

    def test_a_closed_gap_row_is_a_retry_the_panel_answers_itself(self):  # G-0556: it was a wait for the owner for ever (e2e19)
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)
        self.drop_rows()  # now a closed row with that title exists: it is never fed again (G-0503)
        got, given = self.run_vote(goal)
        self.assertEqual((got, given, self.gaps()), ("answered_yes", ["yes"], []))
        self.assertEqual(self.left(), [])
        self.assertTrue(any("yes as a retry, its gap row was closed" in o for o in self.out), self.out)
        self.assertFalse(any("not a reason the panel answers" in o for o in self.out))


class Leftover(Stuck):
    def test_a_leftover_that_holds_work_ends_in_a_gap_row(self):
        goal = self.parked(self.needs_owner, "leftover")
        with mock.patch.object(panelstep, "plain_leftover", lambda root, g, t: False), \
                mock.patch.object(panelstep.needsyou, "clean_leftover", lambda root, g, t: False):
            got, given = self.run_vote(goal)
        self.assertEqual((got, given), (panelstep.HANDED, []), self.out)
        self.assertIn("%s T-01 parked as leftover" % goal, self.gaps()[0].title)
        self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "leftover"))

    def test_a_plain_leftover_is_still_answered(self):
        goal = self.needs_owner("leftover")
        self.assertEqual(self.run_vote(goal), ("answered_yes", ["yes"]))


class NeverPanel(Stuck):
    def test_a_dirty_worktree_is_the_owners_with_one_fixed_line_and_no_row(self):
        goal = self.needs_owner("dirty")
        self.drop_rows()
        got, given = self.run_vote(goal)
        self.assertEqual((got, given, self.gaps()), ("yes", [], []))
        self.assertEqual(self.left(), ["Panel: %s T-01 reason dirty is left to the owner: not_a_panel_reason" % goal])

    def test_too_few_rows_is_one_fixed_word(self):
        goal = Case.needs_owner(self, "busy")
        self.terminal = False
        self.assertEqual(self.vote(goal), "yes")
        self.assertEqual(self.left(), ["Panel: %s T-01 reason busy is left to the owner: too_few_rows" % goal])


class NextSlice(Stuck):
    def test_a_kept_vote_row_is_handed_over_with_no_new_vote(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        with mock.patch.object(panelstep, "_hand_to_goal_creation", lambda *a, **k: "no_gap_row"):
            self.run_vote(goal)  # the e2e18 state: a vote row kept, nothing done
        row = [r for r in panelstep.shadow.read_rows(self.shadow) if r.get("id") == "answer:%s:T-01" % goal][-1]
        self.assertEqual(self.gaps(), [])
        self.assertTrue(panelstep.hand_voted(self.root, goal, "T-01", row, self.when, self.out.append))
        self.assertEqual(len(self.gaps()), 1)
        self.assertFalse(panelstep.hand_voted(self.root, goal, "T-01", row, self.when, self.out.append), "once: the row is open now")
        self.assertFalse(panelstep.hand_voted(self.root, goal, "T-01", dict(row, panel="owner"), self.when, self.out.append))
