"""G-0256 (owner, 2026-12-12): the panel may approve a plan and answer a retry with no terminal, behind the owner's rule.

The commands are the real `goal approve` and `goal answer`; the judges are made up. What is shown: no terminal and no
panel is refused as before; the panel with no Yes rule is refused; the panel with the rule goes through; `merged` never
takes this way; and the panel's own step also needs the never list and 20 matching shadow rows."""
import json
import unittest
from unittest import mock

from pathlib import Path

from deploy import judgecache, panelstep, shadow
from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.test_panel import NAMES, SEED, fake_platforms, line
from umwayi import goal as gl
from umwayi import goalstate as gs
from umwayi import needsyou, panel

YES = "  - id: {id}\n    title: the panel may\n    text: Allowed.\n    verdict: yes\n    matchers:\n      type: {type}\n"


class Case(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.shadow = self.root.parent / "panel-shadow.jsonl"
        self.answers = {}
        from unittest import mock
        for p in (mock.patch.object(panelstep, "_panel_ctx", lambda root, out, action: self.as_panel(action, out)),  # the test's clock and gate
                  mock.patch.object(shadow, "platforms_of", fake_platforms)):
            p.start()
            self.addCleanup(p.stop)

    def allow(self, action):
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(YES.format(id=action.replace("_", "-"), type=action))

    def as_panel(self, action, out=None):
        """The panel's command context with the test's clock and gate. What the command says also goes to `out`, the
        writer the panel step gave, as in the real `_panel_ctx`."""
        self.make_env([])

        def to(keep):
            return (lambda line: (keep.append(line), out(line))[0]) if out else keep.append
        return gl.Ctx(self.root, int(self.clock()), to(self.out), to(self.err), tty=lambda: False, gate=self.gate,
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
        for claim in ("panel_approve", "panel_answer", "merged", "panel_merged", True):  # no --commit: always the owner's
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

    def test_the_settled_row_in_the_file_still_names_both_judges_their_votes_and_the_round(self):
        """Pull request 385 made `shadow.settle` copy the round, the votes, the judges and the builder onto the settled
        row, and no test ran `settle` and read that row: with the copy taken out, every test still passed (a judge said
        so, and it was checked by hand, 2026-12-13). This one runs the real `settle` and reads the file."""
        goal = self.g_start()
        self.answers = {"muse-code": "reject"}  # a split vote: the plan waits for the owner, and both votes are kept
        self.assertNotEqual(self.vote(goal, auto=False), "approved")
        pending = shadow.read_rows(self.shadow)[-1]
        self.assertEqual((pending["id"], pending["match"]), (f"plan:{goal}", None))
        self.assertEqual(len(pending["votes"]), 2)
        self.assertEqual(self.g_approve(goal), 0, self.err)  # the owner approves
        self.assertEqual(shadow.settle(self.root, self.shadow), 1)
        settled = shadow.read_rows(self.shadow)[-1]
        self.assertEqual((settled["id"], settled["owner_merged"]), (f"plan:{goal}", True))
        self.assertIsNotNone(settled["match"])
        self.assertEqual(settled["votes"], pending["votes"])
        self.assertEqual({v["verdict"] for v in settled["votes"]}, {"accept", "reject"})
        self.assertEqual(settled["round"], pending["round"])
        for name in ("judges", "builder", "same_helper", "seed"):
            if name in pending:
                self.assertEqual(settled[name], pending[name], name)
        self.assertEqual(sorted(v["agent"] for v in settled["votes"]), ["muse-code", "opencode"])  # who said what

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

    def test_a_plan_both_judges_accepted_and_that_was_not_approved_then_is_approved_later_with_no_new_vote(self):
        # 2026-12-13: two judges accepted the plan of G-0173 and the approval could not be written; the vote has its
        # row, so the plan was never looked at again and waited for the owner
        self.g_approved()
        goal = self.g_start()
        self.terminal = False
        self.allow("panel_approve")
        self.assertEqual(self.vote(goal, needed=0, approve=lambda *a, **kw: False), "approve")  # the approval failed
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])
        runs = []
        self.judge = lambda *a: runs.append(a)  # a judge that is asked again would be seen here
        self.assertEqual(panelstep.approve_voted(self.root, goal, shadow_file=self.shadow, out=self.out.append, needed=20),
                         "approve")  # the gates hold as in the vote: too few matching rows
        self.assertEqual(panelstep.approve_voted(self.root, goal, shadow_file=self.shadow, out=self.out.append, needed=0),
                         "approved", self.out + self.err)
        self.assertTrue(gs.read_goal(self.root, goal)["approved"])
        self.assertEqual(runs, [])
        self.assertTrue(any("No new vote was taken." in line for line in self.out))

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
        (Path(self.root) / judgecache.FILE).unlink(missing_ok=True)  # G-0640: the answers changed for the same input; a new slice asks again
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        self.assertEqual(self.vote(goal), "refuse")
        self.answers = {}
        called = []
        from unittest import mock
        with mock.patch.object(panelstep, "_plan_files", lambda root, g: ["docs/a.md", "rules.yaml"]):
            self.assertNotEqual(self.vote(goal, approve=lambda *a: called.append(a) or True), "approved")
        self.assertEqual(called, [])
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])


MORE_AGENTS = """  - name: claude-build2
    platform: claude-code
    command: claude
    workdir: {work}
  - name: oc-build
    platform: opencode
    command: opencode
    workdir: {work}
    timeout_minutes: 90
    provider: ollama
    model: ollama/m
  - name: muse-reads
    platform: muse
    command: muse
    workdir: {work}
    timeout_minutes: 90
  - name: muse-writes
    platform: muse
    command: muse
    workdir: {work}
    timeout_minutes: 90
    writes: true
  - name: cop-build
    platform: copilot
    command: copilot
    workdir: {work}
    timeout_minutes: 90
    writes: true
  - name: oc-short
    platform: opencode
    command: opencode
    workdir: {work}
    timeout_minutes: 5
    provider: ollama
    model: ollama/m
"""


class BuilderTurnTests(Case):
    """The owner, 2026-12-12: the builders take turns. Before this the panel approved every plan with the builder of the
    last approved goal, so the same helper built every task."""

    def setUp(self):
        super().setUp()
        # G-0447: these tests prove the turn over the project's own list; the extra helpers of `roleseats.pool` are tested in test_g0447
        from unittest import mock
        from umwayi import roleseats
        patch = mock.patch.object(roleseats, "pool", lambda root, kind, listed, environ=None: tuple(listed))
        patch.start()
        self.addCleanup(patch.stop)
        fit = mock.patch.object(panelstep, "_fit_timeout", lambda root, names, need, out, size=None: names)  # G-0599: these tests pin the approval's own refusal and fall back, so a short builder must reach it
        fit.start()
        self.addCleanup(fit.stop)
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + MORE_AGENTS.replace("{work}", str(self.work)),
                        encoding="utf-8")
        self.allow("panel_approve")
        self.said = []

    def approve(self, builders):
        goal = self.g_start()
        ok = panelstep._approve_as_before(str(self.root), goal, self.said.append, builders=builders)
        g = gs.read_goal(self.root, goal)
        packet = gs.read_task(self.root, goal, "T-01")["packet"] if ok else {}
        return ok, g.get("builder"), packet.get("model"), packet.get("effort")

    def test_the_order_of_turns(self):
        names = ("a", "b", "c")
        self.assertEqual(panelstep.next_builders(names, "a"), ["b", "c", "a"])
        self.assertEqual(panelstep.next_builders(names, "c"), ["a", "b", "c"])
        self.assertEqual(panelstep.next_builders(names, "someone-else"), ["a", "b", "c"])
        self.assertEqual(panelstep.next_builders(names, "a", avoid=("b", None)), ["c", "a"])
        self.assertEqual(panelstep.next_builders((), "a"), [])

    def test_each_approval_takes_the_next_builder_and_the_words_the_owner_chose_for_that_helper(self):
        self.g_approved()  # the owner's own approval: claude-build, sonnet, high
        turns = ("claude-build", "oc-build", "claude-build2")
        self.assertEqual(self.approve(turns), (True, "oc-build", "ollama/m", ""))  # OpenCode runs its own model, no effort
        self.assertEqual(self.approve(turns), (True, "claude-build2", "sonnet", "high"))  # what the owner chose for that helper
        # G-0437: claude-build2 and claude-build are one helper, so the helper that built last is not drawn again: OpenCode builds
        self.assertEqual(self.approve(turns), (True, "oc-build", "ollama/m", ""))
        self.assertEqual(sum("take turns" in line for line in self.said), 3)

    def test_a_builder_goal_approve_refuses_is_passed_and_the_next_one_builds(self):
        self.g_approved()
        ok, builder, _model, _effort = self.approve(("claude-build", "oc-short", "claude-build2"))  # oc-short: its timeout is too short
        self.assertEqual((ok, builder), (True, "claude-build2"))
        self.assertTrue(any("oc-short could not be the builder" in line for line in self.said))

    def test_the_guide_and_the_tester_never_take_a_turn_and_no_list_keeps_the_last_builder(self):
        self.g_approved()
        self.assertEqual(self.approve(("claude-guide", "kiro-test"))[0], False)  # the goal's guide and the tester: nobody is left
        self.assertEqual(self.approve(())[:2], (True, "claude-build"))  # no list: as before

    def approve_with(self, builders, testers):
        goal = self.g_start()
        ok = panelstep._approve_as_before(str(self.root), goal, self.said.append, builders=builders, testers=testers)
        g = gs.read_goal(self.root, goal)
        return ok, g.get("builder"), g.get("tester")

    def test_the_testers_take_turns_too_and_never_test_their_own_build(self):
        # the owner, 2026-12-12: all three helpers hold every role; before this the tester of the last goal tested every task
        self.g_approved()  # the owner's own approval: claude-build builds, kiro-test tests
        testers = ("kiro-test", "oc-build", "claude-build2")
        self.assertEqual(self.approve_with((), testers), (True, "claude-build", "oc-build"))  # OpenCode tests, with no model
        self.assertEqual(self.approve_with((), testers), (True, "claude-build", "kiro-test"))  # G-0713a (E39-14): claude-build2 is of the builder's helper, so it sits last while another helper is free
        self.assertTrue(any("the testers of this project take turns" in line for line in self.said))
        # both lists: the builder's turn is taken first, and the tester is never the builder
        ok, builder, tester = self.approve_with(("claude-build", "oc-build"), ("oc-build", "kiro-test"))
        self.assertEqual((ok, builder), (True, "oc-build"))
        self.assertNotEqual(tester, builder)
        # a tester that is not an agent is passed over and the last tester stays
        ok, _builder, tester = self.approve_with((), ("no-such-agent",))
        self.assertEqual((ok, tester is not None and tester != "no-such-agent"), (True, True))

    def test_the_refusal_line_is_the_last_line_said_cut_to_one_line_of_300_characters(self):
        from deploy import panelstep
        self.assertEqual(panelstep._refusal([]), "")
        self.assertEqual(panelstep._refusal(["", "  \n"]), "")
        self.assertEqual(panelstep._refusal(["first line", "No: the builder cannot be gated.\n"]), ": No: the builder cannot be gated.")
        self.assertEqual(len(panelstep._refusal(["x" * 900])), 302)

    def test_a_muse_agent_with_its_shell_off_is_never_the_builder_or_the_tester(self):
        """G-0171 T-01, 2026-12-13: the panel took a Muse agent without `writes: true` as tester. Its shell is off, so it
        could run no test, every check ended unclear and the task waited for the owner. The approval now refuses such a
        builder or tester, for the owner and for the panel, and the panel takes the next one."""
        self.g_approved()  # claude-build builds, kiro-test tests
        ok, builder, tester = self.approve_with((), ("muse-reads", "muse-writes"))
        self.assertEqual((ok, builder), (True, "claude-build"))
        # G-0487: it is never asked, so no refusal line is logged for it (the 2026-12-22 run logged one for each builder)
        self.assertEqual((tester, [ln for ln in self.said if "muse-reads" in ln]), ("muse-writes", []), self.said)
        ok, builder, tester = self.approve_with(("muse-reads", "muse-writes"), ("kiro-test",))
        self.assertEqual((ok, builder, tester), (True, "muse-writes", "kiro-test"), self.said)  # and builds; the other is passed over
        self.assertEqual(self.approve_with(("claude-build",), ("muse-writes",)), (True, "claude-build", "muse-writes"))  # a Muse agent that writes tests
        goal = self.g_start()  # the owner's own approval is refused too, and says why
        for roles in (dict(builder="muse-reads", tester="kiro-test", model=None, effort=None),
                      dict(builder="claude-build", tester="muse-reads")):
            self.err.clear()
            self.assertEqual(self.g_approve(goal, **roles), 2)
            self.assertTrue(any("is a Muse agent that is started read only" in line for line in self.err), self.err)
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])

    def test_a_route_builder_with_no_model_is_approved_and_the_tester_is_not_asked_first_when_it_cannot_test(self):
        """G-0487 (run of 2026-12-22): u-copilot-build was refused for "the model, the effort or a budget" because the packet
        had no model word, and a read only Muse agent was asked as tester again for every builder."""
        self.g_approved()
        ok, builder, tester = self.approve_with(("cop-build",), ("muse-reads", "kiro-test"))
        self.assertEqual((ok, builder, tester), (True, "cop-build", "kiro-test"), self.said)
        self.assertEqual([ln for ln in self.said if "could not be" in ln], [], self.said)
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal, builder="cop-build", tester="kiro-test", model=None, effort=None), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["packet"]["model"], "default")

    def test_a_builders_own_model_beats_the_model_of_a_goal_made_for_another_builder(self):
        from deploy import panelstep
        self.g_approved()  # claude-build on sonnet / high
        approved = [(g, gs.read_goal(self.root, g)) for g in gs.list_goals(self.root)] if hasattr(gs, "list_goals") else None
        if approved is not None:
            words = panelstep._builder_words(str(self.root), "claude-build", approved)
            self.assertEqual(words, ("sonnet", "high"))
            self.assertEqual(panelstep._fit(("sonnet", "high"), ("opus", "low"), "opus"), ("opus", "low"))
            self.assertEqual(panelstep._fit(("sonnet", "high"), ("sonnet", "low"), "sonnet"), ("sonnet", "high"))

    def test_the_panel_step_passes_the_projects_builders_on(self):
        self.g_approved()
        goal = self.g_start()
        what = panelstep.plan(str(self.root), goal, "claude-guide", NAMES, run=self.judge, seed=SEED, shadow_file=self.shadow,
                              auto=True, out=self.said.append, needed=0, builders=("claude-build", "oc-build"))
        self.assertEqual((what, gs.read_goal(self.root, goal)["builder"]), ("approved", "oc-build"))


class TaskTurnTests(Case):
    """The owner, 2026-12-13: the helpers take turns for each task. Before this the builder was fixed for a whole goal at
    its approval, so one helper built every task of it: both pull requests of G-0169 (385 and 387) were built by Muse."""

    def setUp(self):
        super().setUp()
        from unittest import mock as _mock
        from umwayi import roleseats as _rs
        _p = _mock.patch.object(_rs, "pool", lambda root, kind, listed, environ=None: tuple(listed))  # G-0447: the turn over the given list
        _p.start()
        self.addCleanup(_p.stop)
        _f = _mock.patch.object(panelstep, "_fit_timeout", lambda root, names, need, out, size=None: names)  # G-0599: the test pins the approval's own refusal
        _f.start()
        self.addCleanup(_f.stop)
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + MORE_AGENTS.replace("{work}", str(self.work)),
                        encoding="utf-8")
        self.allow("panel_approve")
        self.said = []

    def approve(self, builders, testers=(), tasks=3):
        goal = self.g_start(tasks=tasks)
        self.assertTrue(panelstep._approve_as_before(str(self.root), goal, self.said.append, builders=builders, testers=testers),
                        self.err)
        g = gs.read_goal(self.root, goal)
        return goal, [gs.task_roles(g, gs.read_task(self.root, goal, t)) for t in gs.list_tasks(self.root, goal)]

    def test_the_tasks_of_one_goal_are_built_by_the_builders_in_turn_each_with_its_own_words(self):
        self.g_approved()  # the owner's own approval: claude-build, sonnet, high
        builders = ("claude-build", "oc-build", "claude-build2")
        goal, roles = self.approve(builders)
        self.assertEqual([r["builder"] for r in roles], ["oc-build", "claude-build2", "claude-build"])
        self.assertEqual(gs.read_goal(self.root, goal)["builder"], "oc-build")  # the goal names the builder of its first task
        self.assertNotIn(gs.ROLES_KEY, gs.read_task(self.root, goal, "T-01"))  # which keeps no roles of its own
        packets = [gs.read_task(self.root, goal, t)["packet"] for t in ("T-01", "T-02", "T-03")]
        self.assertEqual([(p["model"], p["effort"]) for p in packets], [("ollama/m", ""), ("sonnet", "high"), ("sonnet", "high")])
        self.assertTrue(any("task T-02 of goal" in line and "built by claude-build2" in line for line in self.said))
        for r in roles:
            self.assertNotEqual(r["builder"], r["tester"])
        # the next goal goes on from the builder of the last task, not from the goal's first builder
        # G-0437: and the helper that held the builder seat of the last goal (OpenCode) is not drawn again at once
        _goal, roles = self.approve(builders, tasks=1)
        self.assertEqual([r["builder"] for r in roles], ["claude-build2"])

    def test_the_testers_take_turns_for_each_task_and_never_test_their_own_build(self):
        self.g_approved()
        _goal, roles = self.approve(("claude-build", "claude-build2"), ("kiro-test", "oc-build"), tasks=2)
        self.assertEqual([r["builder"] for r in roles], ["claude-build2", "claude-build"])
        self.assertEqual(len({r["tester"] for r in roles}), 2)
        for r in roles:
            self.assertNotEqual(r["builder"], r["tester"])
            self.assertNotEqual(r["tester"], "claude-guide")

    def test_a_goal_of_one_task_one_builder_or_no_list_is_approved_as_before(self):
        self.g_approved()
        for builders, tasks in ((("claude-build", "oc-build"), 1), (("claude-build2",), 3), ((), 3)):
            goal, roles = self.approve(builders, tasks=tasks)
            self.assertEqual(len({r["builder"] for r in roles}), 1, builders)
            self.assertFalse(any(gs.ROLES_KEY in gs.read_task(self.root, goal, t) for t in gs.list_tasks(self.root, goal)))

    def test_a_further_builder_the_approval_refuses_leaves_the_goal_with_one_builder(self):
        self.g_approved()
        goal, roles = self.approve(("claude-build", "claude-build2", "oc-short"))  # oc-short: its timeout is too short
        self.assertEqual({r["builder"] for r in roles}, {"claude-build2"})
        self.assertTrue(gs.read_goal(self.root, goal)["approved"])

    def test_a_run_reads_the_builder_and_the_tester_of_its_own_task(self):
        from umwayi import goalrun as gr
        self.g_approved()
        goal, roles = self.approve(("claude-build", "oc-build", "claude-build2"), ("kiro-test", "oc-build"))
        env = self.make_env([])
        for task, want in zip(("T-01", "T-02", "T-03"), roles):
            run = gr._Run(env, goal, task)
            self.assertEqual((run.agent_of("builder"), run.agent_of("tester")), (want["builder"], want["tester"]), task)
            self.assertEqual(run.agent_of("guide"), "claude-guide")
            self.assertEqual(gs.builder_of(self.root, goal, task), want["builder"])
        self.assertEqual(gs.read_goal(self.root, goal)["builder"], roles[0]["builder"])  # the goal record is not changed by a run

    def test_the_roles_of_a_task_file_are_checked_and_an_older_file_reads_as_its_goals(self):
        goal = self.g_approved(tasks=2)
        g, t = gs.read_goal(self.root, goal), gs.read_task(self.root, goal, "T-02")
        self.assertEqual(gs.task_roles(g, t)["builder"], g["builder"])  # no key: the goal's
        self.assertEqual(gs.task_roles(g, None)["tester"], g["tester"])
        good = {"builder": "oc-build", "tester": "kiro-test", "tester_model": "", "tester_effort": ""}
        gs.write_task(self.root, goal, "T-02", dict(t, **{gs.ROLES_KEY: good}))
        self.assertEqual(gs.builder_of(self.root, goal, "T-02"), "oc-build")
        self.assertEqual(gs.goal_for_task(g, gs.read_task(self.root, goal, "T-02"))["builder"], "oc-build")
        self.assertEqual(g["builder"], "claude-build")  # a copy: the goal record itself is untouched
        for bad in (dict(good, builder="kiro-test"), dict(good, builder="Bad Name"), {"builder": "oc-build"},
                    dict(good, extra="x"), dict(good, tester_model=3), "oc-build"):
            with self.assertRaises(gs.GoalError, msg=bad):
                gs.write_task(self.root, goal, "T-02", dict(t, **{gs.ROLES_KEY: bad}))
        self.assertIsNone(gs.builder_of(self.root, "G-9999", "T-01"))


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

    def test_the_not_taken_line_names_the_one_cause_that_applies(self):  # G-0542, G-0545
        def left():
            return [x for x in self.out if "is left to the owner:" in x]
        goal = self.needs_owner("busy")
        self.terminal = False
        self.assertEqual(self.vote(goal), "yes")
        self.assertTrue(left()[-1].endswith("too_few_rows"), left())
        self.rows("answer")
        self.assertEqual(self.vote(goal), "yes")
        self.assertTrue(left()[-1].endswith("no_yes_rule"), left())
        self.allow("panel_answer")
        self.terminal = True
        other = self.needs_owner("config")
        self.terminal = False
        self.assertEqual(self.vote(other), "yes")
        self.assertTrue(left()[-1].endswith("not_a_panel_reason"), left())

    def test_any_other_reason_always_goes_to_the_owner(self):
        self.rows("answer")
        self.allow("panel_answer")
        # a leftover wait with something in the way (here a folder at the task's worktree path) is one of them. Until
        # 2026-12-14 every leftover wait was; a plain one is now answered once (the next test)
        in_the_way = mock.patch.object(panelstep, "plain_leftover", lambda root, goal, task: False)
        for reason in ("ask", "unclear", "config", "fix_cap", "dirty", "leftover"):
            goal = self.needs_owner(reason)
            given = []
            with in_the_way:
                self.assertNotIn("answered", self.vote(goal, give=lambda *a: given.append(a) or True), reason)
            self.assertEqual((given, self.task_state(goal)[0]), ([], "needs owner"), reason)
        self.assertEqual(panel.ANSWER_REASONS, ("busy", "stale"))

    def test_a_leftover_wait_with_nothing_in_the_way_is_answered_once(self):
        # the owner, 2026-12-14 (fewer asks): seen on G-0191 T-02 and G-0194 T-02, which waited four times
        self.rows("answer")
        self.allow("panel_answer")
        goal = self.needs_owner("leftover")
        self.terminal = False
        self.assertTrue(panelstep.plain_leftover(self.root, goal, "T-01"), "the real check on the real root")
        self.assertEqual(self.vote(goal), "answered_yes", self.out + self.err)
        self.assertEqual(self.task_state(goal), ("queued", "answered"))
        gs.change_state(self.root, goal, "T-01", "needs owner", "leftover", when=self.when, now=int(self.clock()))
        self.assertEqual(self.vote(goal), "answered_yes", "G-0441: a second such wait is a recheck, the owner gets it after 5")
        for _i in range(4):
            needsyou.bump(self.root, goal, "T-01", "leftover")
        gs.change_state(self.root, goal, "T-01", "needs owner", "leftover", when=self.when, now=int(self.clock()))
        self.assertNotIn("answered", self.vote(goal), "the sixth wait goes to the owner")
        self.assertEqual(self.task_state(goal)[0], "needs owner")


class ReadOnlyAskTests(AnswerStepTests):
    """Q-0317 (the owner's yes, 2026-12-13): the panel may answer, once for a task, a wait with the reason `ask` where a
    rule said No to a command that only reads. The answer starts the task again; the rule still says No."""

    def blocked_goal(self, blocked):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "ask", when=self.when, now=self.clock(), blocked=blocked,
                        facts=[gs.blocked_fact(blocked)], recommendation="A rule said No to a call of the builder.")
        return goal

    def answered(self, blocked):
        self.rows("answer")
        self.allow("panel_answer")
        goal = self.blocked_goal(blocked)
        self.terminal = False
        return goal, self.vote(goal)

    def test_a_no_to_a_read_tool_is_answered(self):
        goal, got = self.answered({"rule": "none", "answer": "No", "type": "tool_read"})
        self.assertEqual(got, "answered_yes", self.out)
        self.assertNotEqual(self.task_state(goal)[0], "needs owner")

    def test_a_no_to_a_shell_command_that_only_reads_is_answered(self):
        goal, got = self.answered({"rule": "none", "answer": "No", "type": "tool_bash", "command": "ls"})
        self.assertEqual(got, "answered_yes", self.out)

    def test_a_no_to_any_other_command_or_tool_goes_to_the_owner(self):
        for blocked in ({"rule": "none", "answer": "No", "type": "tool_bash", "command": "rm"},
                        {"rule": "none", "answer": "No", "type": "tool_bash", "command": "git"},
                        {"rule": "none", "answer": "No", "type": "tool_bash", "command": "other"},
                        {"rule": "none", "answer": "No", "type": "tool_bash"},
                        {"rule": "none", "answer": "No", "type": "tool_write"},
                        {"rule": "none", "answer": "No", "type": "tool_webfetch"},
                        {"rule": "none", "answer": "Ask me first", "type": "tool_read"}):
            self.tearDown()
            self.setUp()  # a root of its own for each: the fixture makes one goal for a case
            goal, got = self.answered(blocked)
            self.assertNotIn("answered", got, blocked)
            self.assertEqual(self.task_state(goal)[0], "needs owner", blocked)

    def test_it_is_answered_once_for_a_task_and_the_second_wait_goes_to_the_owner(self):
        blocked = {"rule": "none", "answer": "No", "type": "tool_read"}
        goal, got = self.answered(blocked)
        self.assertEqual(got, "answered_yes")
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "needs owner", "ask", when=self.when, now=self.clock(), blocked=blocked,
                        facts=[gs.blocked_fact(blocked)], recommendation="A rule said No to a call of the builder.")
        self.assertEqual(self.vote(goal), "answered_yes", "G-0441: a recheck")
        for _i in range(4):
            needsyou.bump(self.root, goal, "T-01", "ask")
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "needs owner", "ask", when=self.when, now=self.clock(), blocked=blocked,
                        facts=[gs.blocked_fact(blocked)], recommendation="A rule said No to a call of the builder.")
        self.assertNotIn("answered", self.vote(goal), "after 5 rechecks the owner gets it")
        self.assertEqual(self.task_state(goal)[0], "needs owner")

    def test_it_still_needs_the_owners_yes_rule_and_the_matching_rows(self):
        blocked = {"rule": "none", "answer": "No", "type": "tool_read"}
        goal = self.blocked_goal(blocked)
        self.terminal = False
        self.assertNotIn("answered", self.vote(goal))  # no rows, no rule
        self.assertEqual(self.task_state(goal)[0], "needs owner")

    def test_the_fixed_words_alone_decide(self):
        self.assertTrue(panel.may_answer("ask", {"answer": "No", "type": "tool_grep"}))
        self.assertTrue(panel.may_answer("busy"))
        for blocked in (None, "x", {}, {"answer": "No"}, {"answer": "No", "type": "tool_bash", "command": "cat; rm"}):
            self.assertFalse(panel.may_answer("ask", blocked), blocked)
        self.assertFalse(panel.may_answer("ask", {"answer": "No", "type": "tool_read"}, earlier=1))
        self.assertFalse(panel.may_answer("config", {"answer": "No", "type": "tool_read"}))


class PlanVoteShadowRowTests(Case):
    def vote(self, goal, auto=True, **kw):
        return panelstep.plan(self.root, goal, "claude-guide", ["claude-guide", "muse-code", "opencode"], run=self.judge,
                              when=self.when, out=self.out.append, seed=SEED, shadow_file=self.shadow, auto=auto, **kw)

    def test_split_plan_vote_row_keeps_reason_seed_round_and_votes(self):
        goal = self.g_start()
        self.answers = {"muse-code": "reject"}
        before = len(shadow.read_rows(self.shadow)) if self.shadow.exists() else 0
        self.assertEqual(self.vote(goal), "owner")
        rows = shadow.read_rows(self.shadow)
        self.assertEqual(len(rows), before + 1)
        row = rows[-1]
        self.assertEqual(row["word"], "judges_split")
        self.assertEqual(row["seed"], SEED)
        self.assertEqual(row["round"], 2)
        self.assertEqual({v["verdict"] for v in row["votes"]}, {"accept", "reject"})
        for v in row["votes"]:
            self.assertIn("agent", v)
            self.assertIn(v["verdict"], ("accept", "reject"))
            self.assertTrue(v["codes"])
            self.assertTrue(v["line"])

    def test_plan_owner_paths_keep_same_reason_in_row_and_log(self):
        self.g_approved()
        goal = self.g_start()
        self.rows("plan")
        self.allow("panel_approve")
        self.answers = {"muse-code": "reject", "opencode": "reject"}
        self.out.clear()
        self.assertEqual(self.vote(goal), "refuse")
        row = shadow.read_rows(self.shadow)[-1]
        self.assertEqual(row["word"], "judges_refuse")
        self.assertTrue(any("judges_refuse" in line for line in self.out))
        goal2 = self.g_start()
        self.answers = {}
        self.out.clear()
        calls = []

        def silent_run(root, agent, prompt):
            calls.append(agent)
            nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
            if len(calls) == 1:
                return ""
            return line(nonce, "accept", ["ok"], "fine")
        self.assertEqual(panelstep.plan(self.root, goal2, "claude-guide", ["claude-guide", "muse-code", "opencode"],
                                        run=silent_run, when=self.when, out=self.out.append, seed=SEED,
                                        shadow_file=self.shadow, auto=True), "wait")  # G-0437: a silent judge makes the vote wait
        calls.clear()
        self.assertEqual(panelstep.plan(self.root, goal2, "claude-guide", ["claude-guide", "muse-code", "opencode"],
                                        run=silent_run, when=self.when, out=self.out.append, seed=SEED,
                                        shadow_file=self.shadow, auto=False), "owner")
        row = shadow.read_rows(self.shadow)[-1]
        self.assertEqual(row["word"], "judge_silent")
        self.assertTrue(any("judge_silent" in found for found in self.out))
        goal3 = self.g_start()
        self.out.clear()
        self.answers = {}
        from unittest import mock
        with mock.patch.object(panelstep, "_plan_files", lambda root, g: ["docs/a.md", "rules.yaml"]):
            self.assertEqual(self.vote(goal3), "owner")
        row = shadow.read_rows(self.shadow)[-1]
        never = panel.never_delegated(["docs/a.md", "rules.yaml"])
        self.assertEqual(row["word"], never)
        self.assertTrue(any(never in found for found in self.out))
        goal4 = self.g_start()
        self.out.clear()
        self.answers = {}
        few = self.root.parent / "panel-shadow-few.jsonl"  # no settled rows: too few, whatever the number
        self.assertEqual(panelstep.plan(self.root, goal4, "claude-guide", ["claude-guide", "muse-code", "opencode"],
                                        run=self.judge, when=self.when, out=self.out.append, seed=SEED,
                                        shadow_file=few, auto=True), "approve")
        row = shadow.read_rows(few)[-1]
        self.assertEqual(row["word"], "shadow_not_enough")
        self.assertTrue(any("shadow_not_enough" in found for found in self.out))

    def test_approved_plan_row_keeps_agree_and_each_vote_adds_one_row(self):
        self.g_approved()
        goal = self.g_start()
        self.terminal = False
        self.rows("plan")
        self.allow("panel_approve")
        before = len(shadow.read_rows(self.shadow))
        self.assertEqual(self.vote(goal), "approved", self.out + self.err)
        rows = shadow.read_rows(self.shadow)
        self.assertEqual(len(rows), before + 1)
        self.assertEqual(rows[-1]["word"], "agree")
        self.assertEqual(rows[-1]["seed"], SEED)

    def test_settle_keeps_reason_seed_and_judge_lines(self):
        goal = self.g_start()
        self.answers = {"muse-code": "reject"}
        self.assertEqual(self.vote(goal, auto=False), "owner")
        pending = shadow.read_rows(self.shadow)[-1]
        self.assertEqual(pending["word"], "judges_split")
        self.assertEqual(self.g_approve(goal), 0, self.err)
        self.assertEqual(shadow.settle(self.root, self.shadow), 1)
        settled = shadow.read_rows(self.shadow)[-1]
        self.assertEqual(settled["word"], pending["word"])
        self.assertEqual(settled["seed"], pending["seed"])
        self.assertEqual(settled["votes"], pending["votes"])
        self.assertEqual({v["verdict"] for v in settled["votes"]}, {"accept", "reject"})
        self.assertTrue(all(v["line"] for v in settled["votes"]))


class MergedRecordTests(Case):
    """Q-0238 (the owner, 2026-12-12: "let the loop record a merged pull request"). `goal merged` with no terminal goes
    through only as `panel_merged`, only with the commit named, only with the owner's Yes rule, and never for a commit
    that is not on the local main."""

    def in_review(self):
        goal = self.g_approved()
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}]
        self.assertEqual(self.call("run", goal, scripts=scripts), 0, self.err)
        rs.git(self.root, "merge", "-q", "--squash", "umwayi/g-0001-t-01")
        rs.git(self.root, "commit", "-q", "-m", "squash")
        return goal, rs.git(self.root, "rev-parse", "HEAD")

    def test_a_merge_that_happened_is_recorded_with_the_rule_and_not_without_it(self):
        goal, sha = self.in_review()
        self.terminal = False
        self.assertFalse(panelstep.record_merged(self.root, goal, "T-01", sha, self.out.append))  # no Yes rule
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.allow("panel_merged")
        tip = gs.read_task(self.root, goal, "T-01")["tip"]
        self.assertFalse(panelstep.record_merged(self.root, goal, "T-01", tip, self.out.append))  # on the branch only
        self.assertFalse(panelstep.record_merged(self.root, goal, "T-01", "a" * 40, self.out.append))  # no such commit
        self.assertEqual(gl.dispatch(self.as_panel("panel_merged"), cs.ARGS["merged"](goal, "T-01")), 2)  # no commit named
        self.assertEqual(gl.dispatch(self.as_panel("panel_answer"), cs.ARGS["merged"](goal, "T-01", sha)), 2)  # another claim
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.assertTrue(panelstep.record_merged(self.root, goal, "T-01", sha, self.out.append), self.out + self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["commit"]), ("merged", sha))
        self.assertIn("panel_merged", (self.root / "LOGBOOK.md").read_text(encoding="utf-8"))

    def test_the_kill_switch_stops_the_record(self):
        goal, sha = self.in_review()
        self.terminal = False
        self.allow("panel_merged")
        from umwayi import kill
        kill.turn_on(self.root, self.when, "test")
        self.assertTrue(kill.stopped(kill.state(self.root)))
        self.assertFalse(panelstep.record_merged(self.root, goal, "T-01", sha, self.out.append))


if __name__ == "__main__":
    unittest.main()
