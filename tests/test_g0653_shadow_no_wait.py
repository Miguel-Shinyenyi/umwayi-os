"""G-0653: in shadow mode nothing waits for a user who is not there. A wait the panel cannot answer by a vote goes to the fix path (a gap
row for goal creation), plans that wait do not hold planning back, the plan verdict line does not contradict itself, and a task whose
checks were all unclear gets one more tester on another route. Fakes only."""
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import panelstep
from tests.test_panel_approves import Case
from umwayi import goalloop, needsyou, panel, shadowresolve as sr, taskqueue
from umwayi import goalstate as gs

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
ASK = {"rule": "none", "answer": "Ask me first", "type": "tool_other", "tool": "todowrite"}


class Wait(Case):
    def shadow_on(self):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")

    def gaps(self):
        return taskqueue.list_rows(self.root, status="open", kind="task")

    def fix(self, goal, voted=True, **kw):
        return panelstep.shadow_fix(str(self.root), goal, "T-01", voted=voted, auto=True, out=self.out.append, rows=[], **kw)


class HelperTests(unittest.TestCase):
    def test_which_waits_the_fix_path_may_take(self):
        self.assertTrue(sr.gap_wait_ok("unclear", None))
        self.assertTrue(sr.gap_wait_ok("ask", None))
        self.assertTrue(sr.gap_wait_ok("ask", ASK))
        self.assertFalse(sr.gap_wait_ok("ask", dict(ASK, answer="No")))  # a rule said No: the user
        self.assertFalse(sr.gap_wait_ok("ask", dict(ASK, rule="publish-ask")))  # a named action: the user
        self.assertFalse(sr.gap_wait_ok("fix_cap", None))

    def test_a_retest_needs_every_check_unclear_and_one_try(self):
        self.assertTrue(sr.unclear_retry_ok(0, ["unclear", "unclear"]))
        self.assertFalse(sr.unclear_retry_ok(0, ["unclear", "pass"]))
        self.assertFalse(sr.unclear_retry_ok(0, []))
        self.assertFalse(sr.unclear_retry_ok(1, ["unclear"]))

    def test_may_answer_retest_is_shadow_only_and_once(self):
        self.assertTrue(panel.may_answer("unclear", None, 0, shadow=True, retest=True))
        self.assertFalse(panel.may_answer("unclear", None, 0, shadow=False, retest=True))
        self.assertFalse(panel.may_answer("unclear", None, 1, shadow=True, retest=True))


class FixPathTests(Wait):
    def test_outside_shadow_mode_nothing_changes(self):
        goal = self.needs_owner("unclear")
        n = len(self.gaps())
        self.assertIsNone(self.fix(goal))
        self.assertEqual(len(self.gaps()), n)

    def test_a_voted_unclear_wait_goes_to_goal_creation_with_its_reason_printed(self):
        goal = self.needs_owner("unclear")
        self.shadow_on()
        got = self.fix(goal)
        self.assertEqual(got[0], "handed", (got, self.out))
        rows = self.gaps()
        self.assertEqual(len(rows), 1)
        self.assertIn(f"{goal} T-01 parked as unclear", rows[0].title)
        said = "\n".join(self.out)
        self.assertIn("not to the owner", said)
        self.assertIn("reason unclear", said.replace(",", ""))
        self.assertIn("voted and still waiting", said)
        again = self.fix(goal)  # the row is open: said once, no second row
        self.assertEqual(again[0], "handed")
        self.assertEqual(len(self.gaps()), 1)

    def test_a_wait_no_vote_can_answer_goes_there_with_no_judge(self):
        goal = self.needs_owner("unclear")
        self.shadow_on()
        with mock.patch.object(panelstep, "owner_only", lambda *a, **k: ("unclear", "the owner decides")):  # no vote can answer it
            got = self.fix(goal, voted=False)
        self.assertEqual(got[0], "handed", (got, self.out))
        self.assertIn("no vote can answer it", "\n".join(self.out))

    def test_a_wait_parked_with_its_row_is_handed_with_no_second_row(self):
        goal = self.needs_owner("ask")  # parking an ask already queues its gap row
        self.shadow_on()
        n = len(self.gaps())
        got = self.fix(goal, voted=True)
        self.assertEqual(got[0], "handed")
        self.assertEqual(len(self.gaps()), n)

    def test_a_wait_a_vote_can_still_answer_is_left_for_the_judges(self):
        goal = self.needs_owner("busy")  # a retry word: the vote answers it
        self.shadow_on()
        self.assertIsNone(self.fix(goal, voted=False))

    def test_an_unclear_wait_is_voted_in_shadow_mode_not_skipped(self):
        goal = self.needs_owner("unclear")
        self.shadow_on()
        self.assertIsNone(panelstep.owner_only(str(self.root), goal, "T-01", auto=True, rows=[]))

    def test_a_rule_that_said_no_stays_with_the_user_and_says_why(self):
        goal = self.needs_owner("ask")
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, **{gs.BLOCKED_KEY: {"rule": "cc-no-money", "answer": "No", "type": "tool_bash", "command": "pay"}}))
        self.shadow_on()
        n = len(self.gaps())
        got = self.fix(goal)
        # G-0681b (on purpose): in shadow mode no wait stays with a user. A rule that said No is one queue task row and the wait waits
        # (`panelstep.shadow_fix`), and the reason says so.
        self.assertEqual(got[0], "waits")
        self.assertIn("task row", got[1])
        from umwayi import taskqueue
        self.assertTrue([r for r in taskqueue.open_tasks(self.root) if "rule_blocks_tool" in r.title])  # the blocked tool is a queue row, no person is asked
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")  # and the wait waits for the panel's row
        self.assertLessEqual(len(self.gaps()), n + 1)  # G-0671 (B26): the blocked tool is one queue task row (no gap slot, nothing allowed); nothing else was queued


class TesterRetryTests(Wait):
    def test_all_unclear_checks_get_one_other_tester(self):
        goal = self.needs_owner("unclear")
        self.shadow_on()
        with mock.patch.object(panelstep, "tester_verdicts", lambda root, g, t: ["unclear", "unclear"]), \
                mock.patch.object(needsyou, "next_tester", lambda *a, **k: "muse-test"):
            self.assertEqual(panelstep._needs_you_step(str(self.root), goal, "T-01", "unclear", ["muse-test"], None, False),
                             (needsyou.TESTER_RETRY, "muse-test"))
            needsyou.mark(self.root, goal, "T-01", needsyou.TESTER_RETRY)  # once
            self.assertEqual(panelstep._needs_you_step(str(self.root), goal, "T-01", "unclear", ["muse-test"], None, False), (None, None))

    def test_a_mixed_result_gets_no_retest(self):
        goal = self.needs_owner("unclear")
        self.shadow_on()
        with mock.patch.object(panelstep, "tester_verdicts", lambda root, g, t: ["unclear", "fail"]), \
                mock.patch.object(needsyou, "next_tester", lambda *a, **k: "muse-test"):
            self.assertEqual(panelstep._needs_you_step(str(self.root), goal, "T-01", "unclear", ["muse-test"], None, False), (None, None))

    def test_swap_tester_gives_the_task_its_own_tester_and_keeps_the_builder(self):
        goal = self.needs_owner("unclear")
        before = gs.task_roles(gs.read_goal(self.root, goal), gs.read_task(self.root, goal, "T-01"))
        self.assertTrue(needsyou.swap_tester(self.root, goal, "T-01", "muse-test"))
        after = gs.task_roles(gs.read_goal(self.root, goal), gs.read_task(self.root, goal, "T-01"))
        self.assertEqual(after["tester"], "muse-test")
        self.assertEqual(after["builder"], before["builder"])
        self.assertFalse(needsyou.swap_tester(self.root, goal, "T-01", before["builder"]))  # the tester is never the builder

    def test_an_unclear_wait_with_no_cause_is_open_in_shadow_mode_only(self):
        goal = self.needs_owner("unclear")
        self.assertEqual(needsyou.owner_cause(self.root, goal, "T-01", "unclear"), "unreadable")
        self.assertIsNone(needsyou.owner_cause(self.root, goal, "T-01", "unclear", shadow=True))


class PlanTests(Wait):
    def test_the_verdict_line_never_says_approve_for_a_plan_that_waits(self):
        goal = self.g_start()
        waits = panelstep.plan_verdict_line(str(self.root), goal, "approve")
        self.assertIn("not approved", waits)
        self.assertIn("goes to the owner", waits)
        self.assertEqual(panelstep.plan_verdict_line(str(self.root), goal, "approved"), f"Panel plan {goal}: approve, approved.")
        self.assertEqual(panelstep.plan_verdict_line(str(self.root), goal, "owner"), f"Panel plan {goal}: owner.")

    def test_the_verdict_line_for_a_plan_that_is_approved_says_so(self):
        goal = self.g_approved()
        self.assertEqual(panelstep.plan_verdict_line(str(self.root), goal, "approve"), f"Panel plan {goal}: approve, approved.")

    def test_plans_waiting_for_the_owner_hold_no_planning_back_in_shadow_mode(self):
        ctx = SimpleNamespace(root=self.root)
        with mock.patch.object(goalloop, "_owner_waiting_count", lambda c: 7):
            self.assertEqual(goalloop._owner_cap_count(ctx), 7)  # outside shadow mode: the cap holds
            self.shadow_on()
            self.assertEqual(goalloop._owner_cap_count(ctx), 0)
            self.assertLess(goalloop._owner_cap_count(ctx), goalloop.MAX_OWNER_PLANS)

    def test_a_plan_on_the_owner_list_names_its_reason_word(self):
        mk = lambda text: SimpleNamespace(added=text)  # noqa: E731
        entries = [mk("Panel vote on the plan of goal G-1: a; result owner (judges_split)"),
                   mk("Panel plan wait for goal G-1 (backup_failed): x"), mk("Panel vote on the plan of goal G-2: a; result approve (needs_person)")]
        self.assertEqual(goalloop.plan_owner_reason(entries, "G-1"), "backup_failed")
        self.assertEqual(goalloop.plan_owner_reason(entries, "G-2"), "needs_person")
        self.assertEqual(goalloop.plan_owner_reason(entries, "G-3"), "no_panel_line")
        self.assertEqual(goalloop.plan_owner_reason(entries[:1], "G-1"), "judges_split")


if __name__ == "__main__":
    unittest.main()
