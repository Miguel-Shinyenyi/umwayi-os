"""G-0256 (owner, 2026-12-12): the panel may approve a plan and answer a retry with no terminal, behind the owner's rule.

The commands are the real `goal approve` and `goal answer`; the judges are made up. What is shown: no terminal and no
panel is refused as before; the panel with no Yes rule is refused; the panel with the rule goes through; `merged` never
takes this way; and the panel's own step also needs the never list and 20 matching shadow rows."""
import json
import unittest

from deploy import panelstep, shadow
from tests.goal import cmdsupport as cs
from tests.test_panel import NAMES, SEED, fake_platforms, line
from umwayi import goal as gl
from umwayi import goalstate as gs
from umwayi import panel

YES = "  - id: {id}\n    title: the panel may\n    text: Allowed.\n    verdict: yes\n    matchers:\n      type: {type}\n"


class Case(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.shadow = self.root.parent / "panel-shadow.jsonl"
        self.answers = {}
        from unittest import mock
        for p in (mock.patch.object(panelstep, "_panel_ctx", lambda root, out, action: self.as_panel(action)),  # the test's clock and gate
                  mock.patch.object(shadow, "platforms_of", fake_platforms)):
            p.start()
            self.addCleanup(p.stop)

    def allow(self, action):
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(YES.format(id=action.replace("_", "-"), type=action))

    def as_panel(self, action):
        self.make_env([])
        return gl.Ctx(self.root, int(self.clock()), self.out.append, self.err.append, tty=lambda: False, gate=self.gate,
                      panel=action)

    def approve_args(self, goal):
        return cs.ARGS["approve"](goal, builder="claude-build", tester="kiro-test", model="sonnet", effort="high",
                                  task_budget_uu=30, goal_budget_uu=100)

    def rows(self, kind, n=20):
        for i in range(n):
            shadow.append_row(self.shadow, panel.vote_row(kind, f"G-{9000 + i}", "T-01" if kind == "answer" else None, "merge", True))

    def judge(self, root, agent, prompt):
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        verdict = self.answers.get(agent, "accept")
        return line(nonce, verdict, ["ok"] if verdict == "accept" else ["unclear"], "x")

    def needs_owner(self, reason):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", reason, when=self.when, now=self.clock())
        return goal


class CommandTests(Case):
    def test_approve_with_no_terminal_needs_the_panel_and_the_owners_yes_rule(self):
        goal = self.g_start()
        self.terminal = False
        self.assertEqual(self.g_approve(goal), 2)  # no terminal, no panel: as before
        self.assertEqual(gl.dispatch(self.as_panel("panel_approve"), self.approve_args(goal)), 2)  # the panel, no rule
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])
        self.assertIn("panel_approve", self.logbook_text())  # the rules were asked, and that is on the record
        self.allow("panel_answer")
        self.assertEqual(gl.dispatch(self.as_panel("panel_approve"), self.approve_args(goal)), 2)  # a rule for another action
        self.allow("panel_approve")
        self.assertEqual(gl.dispatch(self.as_panel("panel_answer"), self.approve_args(goal)), 2)  # the wrong claim
        self.assertEqual(gl.dispatch(self.as_panel("panel_approve"), self.approve_args(goal)), 0, self.err)
        self.assertTrue(gs.read_goal(self.root, goal)["approved"])

    def test_answer_with_no_terminal_needs_the_panel_and_the_rule_and_merged_never_takes_this_way(self):
        goal = self.needs_owner("busy")
        self.terminal = False
        args = cs.ARGS["answer"](goal, "T-01", "yes")
        self.assertEqual(gl.dispatch(self.as_panel("panel_answer"), args), 2)
        self.allow("panel_answer")
        self.allow("panel_approve")
        self.assertEqual(gl.dispatch(self.as_panel("panel_approve"), args), 2)
        self.assertEqual(gl.dispatch(self.as_panel("panel_answer"), args), 0, self.err)
        self.assertEqual(self.task_state(goal), ("queued", "answered"))
        merged = cs.ARGS["merged"](goal, "T-01")
        for claim in ("panel_approve", "panel_answer", "merged", True):
            self.assertEqual(gl.dispatch(self.as_panel(claim), merged), 2)

    def test_no_autonomy_can_turn_the_panels_actions_into_a_yes(self):
        from umwayi import rules
        for action in ("panel_approve", "panel_answer", "goal_merge"):
            self.assertIn(action, rules.NEVER_AUTONOMY)


class PlanStepTests(Case):
    def vote(self, goal, auto=True, **kw):
        return panelstep.plan(self.root, goal, "claude-guide", ["claude-guide", "muse-code", "opencode"], run=self.judge,
                              when=self.when, out=self.out.append, seed=SEED, shadow_file=self.shadow, auto=auto, **kw)

    def test_a_vote_is_a_pending_shadow_row_that_the_owners_decision_settles(self):
        goal = self.g_start()
        self.assertEqual(self.vote(goal, auto=False), "owner")  # two accepts, no rule: the owner's
        rows = shadow.read_rows(self.shadow)
        self.assertEqual((rows[0]["id"], rows[0]["panel"], rows[0]["match"]), (f"plan:{goal}", "merge", None))
        self.assertEqual(panel.settled(rows), [])
        self.assertEqual(shadow.settle(self.root, self.shadow), 0)  # still waiting
        self.assertEqual(self.g_approve(goal), 0, self.err)  # the owner approves
        self.assertEqual(shadow.settle(self.root, self.shadow), 1)
        got = panel.settled(shadow.read_rows(self.shadow))
        self.assertEqual((len(got), got[0]["match"]), (1, True))
        self.assertEqual(shadow.settle(self.root, self.shadow), 0)  # once

    def test_the_panel_approves_only_with_two_accepts_twenty_matching_rows_and_the_rule(self):
        self.g_approved()  # what the owner chose last: its roles and budget are used again
        goal = self.g_start()
        self.terminal = False
        self.assertEqual(self.vote(goal), "approve")  # too few rows
        self.rows("plan")
        self.assertEqual(self.vote(goal), "approve")  # rows, but no Yes rule
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])
        self.allow("panel_approve")
        self.assertEqual(self.vote(goal), "approved", self.out + self.err)
        g = gs.read_goal(self.root, goal)
        self.assertEqual((bool(g["approved"]), g["builder"], g["tester"]), (True, "claude-build", "kiro-test"))

    def test_with_the_projects_number_0_a_plan_is_approved_with_no_rows_but_never_without_the_rule(self):
        """The owner, 2026-12-12: `panel_after: 0`. The rows are not asked for; two accepts, the never list and the
        owner's Yes rule still are."""
        self.g_approved()
        goal = self.g_start()
        self.terminal = False
        self.assertEqual(self.vote(goal, needed=0), "approve")  # no Yes rule
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])
        self.allow("panel_approve")
        self.assertEqual(self.vote(goal, needed=0), "approved", self.out + self.err)
        self.assertIn("Panel vote on the plan of goal", (self.root / "LOGBOOK.md").read_text(encoding="utf-8"))

    def test_a_reject_a_split_or_a_file_of_the_never_list_is_not_approved(self):
        self.g_approved()
        goal = self.g_start()
        self.rows("plan")
        self.allow("panel_approve")
        self.answers = {"muse-code": "reject"}
        self.assertEqual(self.vote(goal), "owner")
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        self.assertEqual(self.vote(goal), "refuse")
        self.answers = {}
        called = []
        from unittest import mock
        with mock.patch.object(panelstep, "_plan_files", lambda root, g: ["docs/a.md", "rules.yaml"]):
            self.assertNotEqual(self.vote(goal, approve=lambda *a: called.append(a) or True), "approved")
        self.assertEqual(called, [])
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])


class AnswerStepTests(Case):
    def vote(self, goal, auto=True, **kw):
        return panelstep.answer(self.root, goal, "T-01", "claude-build", ["claude-build", "muse-code", "opencode"],
                                run=self.judge, when=self.when, out=self.out.append, seed=SEED, shadow_file=self.shadow,
                                auto=auto, **kw)

    def test_with_the_projects_number_0_a_retry_is_answered_with_no_rows_but_never_without_the_rule(self):
        goal = self.needs_owner("busy")
        self.terminal = False
        self.assertEqual(self.vote(goal, needed=0), "yes")  # no rows are asked for, but there is no Yes rule
        self.assertEqual(self.task_state(goal)[0], "needs owner")
        self.allow("panel_answer")
        self.assertEqual(self.vote(goal, needed=0), "answered_yes", self.out + self.err)
        rows = shadow.read_rows(self.shadow)
        self.assertEqual(len(rows[-1]["votes"]), 2)  # what each judge said is in the row

    def test_a_retry_is_answered_by_the_panel_with_the_rows_and_the_rule(self):
        goal = self.needs_owner("busy")
        self.terminal = False
        self.assertEqual(self.vote(goal), "yes")  # too few rows
        self.rows("answer")
        self.assertEqual(self.vote(goal), "yes")  # no rule
        self.assertEqual(self.task_state(goal)[0], "needs owner")
        self.allow("panel_answer")
        self.assertEqual(self.vote(goal), "answered_yes", self.out + self.err)
        self.assertEqual(self.task_state(goal), ("queued", "answered"))

    def test_any_other_reason_always_goes_to_the_owner(self):
        self.rows("answer")
        self.allow("panel_answer")
        for reason in ("ask", "unclear", "config", "fix_cap", "dirty", "leftover"):
            goal = self.needs_owner(reason)
            given = []
            self.assertNotIn("answered", self.vote(goal, give=lambda *a: given.append(a) or True), reason)
            self.assertEqual((given, self.task_state(goal)[0]), ([], "needs owner"), reason)
        self.assertEqual(panel.ANSWER_REASONS, ("busy", "stale"))


if __name__ == "__main__":
    unittest.main()
