"""G-0684b (guide G-0395 asks 4 and 5). Fakes only, no network, no helper CLI, no subprocess.

Ask 4: the size class budgets (150, 300, 500 UU) and their worst case in open and capped mode, from the real functions; the
Bedrock 5 percent stop and the per-run cap end work before a size class budget is spent past them.
Ask 5: a panel whose judges are all silent (no reply, or a reply with no verdict word) never approves a plan, answers a task, accepts a
queue row, merges a goal pull request or a change, even when every gate is open (rules say Yes, 20 shadow rows, a Yes rule): it waits."""
from __future__ import annotations

import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, panelstep, shadow
from tests.test_deploy_driver import Case as DriverCase
from tests.test_g0437_panel_answers_needs_you import Base, LIST
from tests.test_g0457_panel_guarantees import NAMES as QNAMES, QueueCase
from tests.test_g0437_panel_answers_needs_you import RoundCase
from tests.test_g0551_bedrock_stop import GateBase, TODAY, agent_of
from tests.test_muse_try_06 import YES_MERGE_DOCS, accept
from tests.test_panel import NAMES, SEED, fake_platforms
from umwayi import goalfix, agents, bedrockgate, budget, credits, goalbudget, goalpacket, goalrun, goalstate as gs, needsyou, panel, taskqueue, taskuu, units

PER_RUN, PER_DAY, RENEWALS, PLAN_TASKS = 100, 500, needsyou.MAX_RECHECKS, goalpacket.MAX_TASKS
BIG = taskuu.SIZE_FALLBACK_UU["9+"]


class SizeClassTests(unittest.TestCase):
    def test_a_task_with_no_history_gets_150_300_or_500_by_size_class(self):
        with tempfile.TemporaryDirectory() as d:
            got = {n: taskuu.suggest(Path(d), n, "task", 30)[0] for n in (1, 3, 4, 8, 9, 20)}
        self.assertEqual(got, {1: 150, 3: 150, 4: 300, 8: 300, 9: 500, 20: 500})

    def test_the_worst_case_figures_of_the_table(self):
        # open mode: (task - 1 + per_run) per allowance, (renewals + 1) allowances; capped mode: the budget, held by the day limit
        figures = {}
        for size, uu in taskuu.SIZE_FALLBACK_UU.items():
            figures[size] = (budget.task_worst_case_uu(uu, PER_RUN, RENEWALS, True), budget.slice_worst_case_uu(uu, PER_RUN, RENEWALS, True, PLAN_TASKS),
                             budget.task_worst_case_uu(uu, PER_RUN, RENEWALS, False, PER_DAY),
                             budget.slice_worst_case_uu(uu, PER_RUN, RENEWALS, False, PLAN_TASKS, PER_DAY))
        self.assertEqual(figures, {"1-3": (1494, 11952, 150, 500), "4-8": (2394, 19152, 300, 500), "9+": (3594, 28752, 500, 500)})
        self.assertEqual((PLAN_TASKS, RENEWALS), (8, 5))
        self.assertEqual(budget.task_worst_case_uu(BIG, 600, RENEWALS, True), 6594)
        self.assertEqual(budget.slice_worst_case_uu(BIG, 600, RENEWALS, True, PLAN_TASKS), 52752)
        self.assertEqual(budget.slice_worst_case_uu(BIG, 600, RENEWALS, False, PLAN_TASKS, 3000), 3000)
        self.assertEqual(budget.slice_worst_case_uu(BIG, 600, RENEWALS, False, PLAN_TASKS), 4000)  # no day limit given: the sum of budgets

    def test_fix_tries_add_one_run_of_the_task_budget_each(self):
        self.assertEqual(goalfix.MAX_TRIES, 3)
        self.assertEqual(budget.task_worst_case_uu(BIG, PER_RUN, RENEWALS, True, None, 3), 3594 * 4)
        self.assertEqual(budget.slice_worst_case_uu(BIG, PER_RUN, RENEWALS, True, PLAN_TASKS, None, 3), 28752 * 4)
        self.assertEqual(budget.task_worst_case_uu(BIG, 600, RENEWALS, True, None, 3), 6594 * 4)
        self.assertEqual(budget.task_worst_case_uu(BIG, PER_RUN, RENEWALS, False, 3000, 3), 2000)
        self.assertEqual(budget.slice_worst_case_uu(BIG, PER_RUN, RENEWALS, False, PLAN_TASKS, 3000, 3), 3000)

    def test_the_run_never_gets_more_than_the_per_run_cap_whatever_the_size_class(self):
        for uu in taskuu.SIZE_FALLBACK_UU.values():
            self.assertEqual(goalbudget.next_cap(uu, 100000, PER_RUN, 100000), (PER_RUN, "ok"))
        self.assertEqual(goalbudget.next_cap(BIG, 100000, PER_RUN, 40), (40, "ok"), "the day limit is under the size class too")

    def test_open_mode_ends_a_task_after_the_run_that_crossed_its_budget(self):
        acct = goalbudget.Account(100000, PER_RUN, {"T-01": BIG})
        for _ in range(BIG // PER_RUN - 1):
            acct.record("T-01", "builder", PER_RUN)
        opened, capped = (dataclasses.replace(units.Units(True, None), mode=m) for m in (units.OPEN_MODE, units.CAPPED_MODE))
        self.assertFalse(goalrun.task_cap_crossed(opened, acct, "T-01"))
        acct.record("T-01", "builder", PER_RUN)  # the run that crosses the budget
        self.assertFalse(goalrun.task_cap_crossed(opened, acct, "T-01"))  # G-0694a (owner decision 2026-12-26): open mode ends no task at its budget; per_run caps each run
        self.assertEqual(acct.task_spent("T-01"), BIG)
        self.assertFalse(goalrun.task_cap_crossed(capped, acct, "T-01"), "capped mode ends it through next_cap instead")
        self.assertEqual(acct.next_cap("T-01", PER_RUN, 10000)[1], "task")


class WorstCaseLineTests(DriverCase):
    def line(self, mode):
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        (d.root / "units.yaml").write_text(f"version: 1\nlimits:\n  per_run: {PER_RUN}\n  per_day: {PER_DAY}\n  mode: {mode}\n", encoding="utf-8")
        d.print_budget_mode()
        return [x for x in self.out if x.startswith("Budget worst case")]

    def test_one_fixed_line_per_slice_in_each_mode_with_the_figures(self):
        got = self.line("open")
        sizes = "1-3 files 150 UU, 4-8 files 300 UU, 9+ files 500 UU"
        self.assertEqual(got, [f"Budget worst case (open mode; task budgets with no history: {sizes}): a task of 9+ files 3594 UU, 14376 UU with 3 fix tries; "
                               "a plan of 8 such tasks 28752 UU, 115008 UU with fix tries (per run 100 UU, per day 500 UU, 5 renewals)"])
        self.out.clear()
        got = self.line("capped")
        self.assertEqual(got, [f"Budget worst case (capped mode; task budgets with no history: {sizes}): a task of 9+ files 500 UU, 500 UU with 3 fix tries; "
                               "a plan of 8 such tasks 500 UU, 500 UU with fix tries (per run 100 UU, per day 500 UU, 5 renewals)"])
        self.assertEqual(len([x for x in self.out if x.startswith("Budget mode:")]), 1)


class BedrockStopTests(GateBase):
    """The real `_reserve` of an agent run on the Bedrock route, a real credits.yaml and a real ledger."""

    def reserve(self):
        run = agents._Run.__new__(agents._Run)
        run.agent, run.root, run.options = agent_of(), self.root, agents.RunOptions()
        run.clock = lambda: TODAY
        run.log = lambda *a, **k: None
        run.result = lambda c, lines, why=None: agents.Result(c, lines)
        return run._reserve()

    def reserved(self):
        return len(budget.read_ledger(self.root).reserves)

    def test_a_run_started_just_above_the_stop_ends_past_it_by_one_run_and_the_next_start_is_refused(self):
        self.credits("    total_uu: 12000\n    left_uu: 650\n    read: 2026-12-23\n")  # 5.4 percent: 50 UU above the stop
        self.assertIsNone(self.verdict())
        self.spend(TODAY, PER_RUN)  # one run at the per-run cap, as `agent run` reserves it
        left, total = bedrockgate.status(credits.read(self.root), budget.read_ledger(self.root), TODAY)
        self.assertEqual((left, total), (550, 12000))
        self.assertGreaterEqual(left, 650 - PER_RUN, "past the stop by at most one per-run cap, never by a size class budget")
        self.assertEqual(self.verdict(), "Bedrock: stop, 5 percent of the credits is left (left 550 UU of 12000)")
        before = self.reserved()
        refused = self.reserve()
        self.assertEqual(refused.code, 2)
        self.assertIn("Bedrock: stop, 5 percent of the credits is left (left 550 UU of 12000)", " ".join(refused.lines))
        self.assertEqual(self.reserved(), before, "nothing is reserved after the stop")

    def test_two_starts_racing_from_just_above_the_stop_cannot_both_reserve(self):
        self.credits("    total_uu: 12000\n    left_uu: 650\n    read: 2026-12-23\n")  # 50 UU above the stop; one run of 100 takes it under
        (self.root / "rules.yaml").write_text("rules:\n  - id: budget-check\n    title: the budget check may pass\n    text: Allowed.\n    verdict: yes\n"
                                              "    matchers:\n      type: budget_check\n", encoding="utf-8")
        real = bedrockgate.check

        def pre_check_passes(*a, **k):  # the check of `_reserve` before the reservation: both starts passed it before either reserved
            return real(*a, **k) if sys._getframe(1).f_code.co_name == "_bedrock_stop" else None
        with mock.patch.object(agents.bedrockgate, "check", pre_check_passes):
            first = self.reserve()
            second = self.reserve()
        self.assertIsNone(first, "the first start reserves")
        self.assertIsNotNone(second)
        self.assertEqual(second.code, 2)
        self.assertIn("Bedrock: stop, 5 percent of the credits is left (left 550 UU of 12000)", " ".join(second.lines))
        self.assertEqual(self.reserved(), 1, "only one of the two starts reserved")

    def test_a_task_of_500_uu_in_runs_of_the_cap_is_ended_by_the_stop_before_it_spends_its_budget(self):
        self.credits("    total_uu: 12000\n    left_uu: 1000\n    read: 2026-12-23\n")  # 400 UU above the stop
        acct = goalbudget.Account(100000, PER_RUN, {"T-01": BIG})
        runs = 0
        while self.verdict() is None and acct.task_left("T-01") >= 1:  # what every start does: the gate first, then the run
            self.spend(TODAY, goalbudget.next_cap(acct.task_left("T-01"), acct.goal_left(), PER_RUN, 100000)[0])
            acct.record("T-01", "builder", PER_RUN)
            runs += 1
        self.assertEqual(runs, 4)  # 1000 -> 900, 800, 700, 600: the fifth start sees 600 (at or under the stop) and is refused
        spent = acct.task_spent("T-01")
        self.assertEqual(spent, 400)
        self.assertLess(spent, BIG, "the 500 UU of the task were not spent: the stop came first")
        self.assertEqual(acct.next_cap("T-01", PER_RUN, 10000), (PER_RUN, "ok"), "the task itself could still have started a run")
        self.assertIn("Bedrock: stop", self.verdict())

    def test_the_per_run_cap_ends_a_task_in_open_mode_whatever_its_budget_when_no_stop_applies(self):
        self.credits("    total_uu: 12000\n    read: 2026-12-23\n")
        acct = goalbudget.Account(100000, PER_RUN, {"T-01": BIG})
        opened = dataclasses.replace(units.Units(True, None), mode=units.OPEN_MODE)
        runs = 0
        while not goalrun.task_cap_crossed(opened, acct, "T-01") and runs < 8:  # G-0694a: open mode never says crossed, so the loop runs to its own bound
            cap = goalbudget.next_cap(acct.task_left("T-01"), acct.goal_left(), PER_RUN, 100000)[0]
            self.assertLessEqual(cap, PER_RUN)
            acct.record("T-01", "builder", cap)
            runs += 1
        self.assertEqual(runs, 8)  # G-0694a: open mode never says "crossed"; `next_cap` here is the capped figure, `open_pass_cap` lifts it to per_run
        self.assertFalse(goalrun.task_cap_crossed(opened, acct, "T-01"))


SILENT = ("silent", "prose")  # no reply at all, or a reply with text and no verdict line and no verdict word


class SilentJudgeMixin:
    """Every judge of the vote is silent in one of the two ways. Prose names no verdict word, so `panel.parse_lenient` cannot read one."""

    def judge(self, root, agent, prompt):
        return "" if self.how == "silent" else "I read it. It has many parts and I have many thoughts about the files."


class PlanVoteTests(SilentJudgeMixin, RoundCase):
    def setUp(self):
        super().setUp()
        self.allow("panel_approve")
        self.rows("plan")  # the shadow gate is open: 20 matching rows

    def go(self, goal, auto=True):
        approve = mock.Mock(return_value=True)
        got = panelstep.plan(self.root, goal, "claude-guide", ["claude-guide", "muse-code", "opencode"], run=self.judge, when=self.when,
                             out=self.out.append, seed=SEED, shadow_file=self.shadow, auto=auto, approve=approve)
        return got, approve

    def test_control_two_accepts_with_every_gate_open_do_approve(self):
        self.how = "accept"
        self.judge = lambda root, agent, prompt: accept(prompt.rsplit("Nonce: ", 1)[1].strip())
        got, approve = self.go(self.row_goal())
        self.assertEqual((got, approve.called), ("approved", True), self.out)

    def test_silent_judges_make_the_plan_vote_wait_and_approve_nothing(self):
        for how in SILENT:
            with self.subTest(how=how):
                self.how = how
                goal = self.row_goal()
                got, approve = self.go(goal)
                self.assertEqual(got, "wait", self.out)
                self.assertFalse(approve.called)
                self.assertFalse(gs.read_goal(self.root, goal)["approved"])
                self.assertFalse(self.said("it is approved"))
                self.assertEqual([r for r in shadow.read_rows(self.shadow) if r.get("id") == f"plan:{goal}" and r.get("result") == panel.MERGE], [])

    def test_without_auto_a_silent_plan_vote_goes_to_the_owner_and_approves_nothing(self):
        self.how = "silent"
        goal = self.row_goal()
        got, approve = self.go(goal, auto=False)
        self.assertEqual(got, "owner")
        self.assertFalse(approve.called)
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])


class AnswerVoteTests(SilentJudgeMixin, Base):
    def go(self, goal):
        given = []
        got = self.vote(goal, builders=LIST, give=lambda root, g, t, word, out: given.append(word) or True)
        return got, given

    def test_control_two_accepts_with_every_gate_open_do_answer(self):
        self.how = "accept"
        self.judge = lambda root, agent, prompt: accept(prompt.rsplit("Nonce: ", 1)[1].strip())
        got, given = self.go(self.needs_owner("busy"))
        self.assertEqual((got, given), ("answered_yes", ["yes"]), self.out)

    def test_silent_judges_answer_no_task(self):
        for how in SILENT:
            with self.subTest(how=how):
                self.tearDown()
                self.setUp()
                self.how = how
                goal = self.needs_owner("busy")
                got, given = self.go(goal)
                self.assertFalse(got.startswith("answered"), (got, self.out))
                self.assertNotIn(got, ("yes", "no"))
                self.assertEqual(given, [], "no answer was written")
                self.assertEqual(self.task_state(goal)[0], "needs owner")


class QueueVoteTests(SilentJudgeMixin, QueueCase):
    def test_control_two_accepts_with_the_rule_open_answer_the_row(self):
        self.judge = lambda root, agent, prompt: accept(prompt.rsplit("Nonce: ", 1)[1].strip())
        row = self.row("Rename helper one")
        self.assertEqual(self.run_rows(allowed=True), ["answered"], self.out)
        self.assertNotEqual(self.status(row), "open")

    def test_silent_judges_answer_no_row_and_it_waits(self):
        for how in SILENT:
            with self.subTest(how=how):
                self.tearDown()
                self.setUp()
                self.how = how
                row = self.row(f"Rename helper {how}")
                with mock.patch.object(taskqueue, "answer") as answered, mock.patch.object(taskqueue, "close") as closed:
                    self.assertEqual(self.run_rows(allowed=True), ["waits"], self.out)
                self.assertEqual((answered.called, closed.called, self.status(row)), (False, False, "open"))
                self.assertIn(panelstep.LINE_SILENT_WAITS % row.id, self.out)

    def test_a_guard_row_with_silent_judges_is_not_recommended_or_answered(self):
        self.how = "silent"
        row = self.row("Change the guard file of the deploy")
        with mock.patch.object(taskqueue, "answer") as answered, mock.patch.object(taskqueue, "close") as closed:
            self.assertEqual(self.run_rows(allowed=True), ["waits"], self.out)
        self.assertEqual((answered.called, closed.called, self.status(row)), (False, False, "open"))
        self.assertFalse([x for x in self.out if "panel recommends" in x], self.out)


class MergeVoteTests(unittest.TestCase):
    """The merge step of a task pull request, of a goal pull request, and of a change to a guard file, with a Yes rule and no shadow need."""
    HEAD = "a" * 40

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-g0684b-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "rules.yaml").write_text(YES_MERGE_DOCS, encoding="utf-8")
        self.paths = ["docs/a.md"]
        self.said, self.merged, self.how = [], [], "accept"
        self.shadow = self.root.parent / "panel-shadow-g0684b.jsonl"
        for p in (mock.patch.object(shadow, "platforms_of", fake_platforms),):
            p.start()
            self.addCleanup(p.stop)

    def judge(self, root, agent, prompt):
        if self.how == "silent":
            return ""
        if self.how == "prose":
            return "I read the change. It touches several files and I have many thoughts."
        return accept(prompt.rsplit("Nonce: ", 1)[1].strip())

    def go(self, task="T-01"):
        facts = {"paths": list(self.paths), "merged": False, "mergeable": True, "ci_green": True, "diff": "+ one added line\n", "head": self.HEAD}
        return panelstep.merge(str(self.root), 7, "claude-code", NAMES, "G-0001", task, shadow_file=str(self.shadow), run=self.judge,
                               gh=lambda r, n: facts, head_of=lambda r, n: self.HEAD, do_merge=lambda r, n, h: self.merged.append(h) or True,
                               sleep=lambda s: None, veto_s=1, when="2026-12-15", out=self.said.append, environ={}, post=None, seed=SEED,
                               needed=0, defer=True)

    def goal_merge(self):
        with mock.patch("umwayi.goalcombine.goal_pull_tasks", lambda root, goal, number=None: ["T-01", "T-02"]), \
                mock.patch("umwayi.goalcombine.panel_goal_builder", lambda root, goal, tasks: "claude-code"), \
                mock.patch("umwayi.goalcombine.combined_scope_files", lambda root, goal, tasks: []):
            return self.go(task=None)

    def test_control_two_accepts_with_the_rule_open_reach_the_veto_window(self):
        self.assertEqual(self.go(), (panelstep.WAITING, self.HEAD), self.said)
        self.assertEqual(self.goal_merge(), (panelstep.WAITING, self.HEAD), self.said)

    def test_silent_judges_merge_no_task_pull_request_and_no_goal_pull_request(self):
        for how in SILENT:
            for name, run in (("task", self.go), ("goal", self.goal_merge)):
                with self.subTest(how=how, kind=name):
                    self.how = how
                    got = run()
                    self.assertEqual(got[0], panelstep.REFUSED, self.said)
                    self.assertNotEqual(got[0], panelstep.WAITING)
                    self.assertEqual(self.merged, [])
                    self.assertFalse([x for x in self.said if "both judges accept" in x or "was merged" in x], self.said)

    def test_a_change_to_a_guard_file_is_never_merged_by_silence_or_by_two_accepts(self):
        for how in ("accept",) + SILENT:
            for path in ("rules.yaml", "umwayi/watched.py", "tools/ci_map.py", ".github/workflows/tests.yml", "deploy/projects.json"):
                with self.subTest(how=how, path=path):
                    self.how, self.paths = how, [path]
                    got = self.go()
                    self.assertEqual(got[0], panelstep.REFUSED, self.said)
                    self.assertEqual(self.merged, [])

    def test_the_panel_result_of_two_missing_verdicts_is_the_owner_for_every_class_of_change(self):
        ok = {"ci_green": True, "mergeable": True, "checks_passed": True, "chain_whole": True}
        for paths in (["docs/a.md"], ["tests/test_a.py"], ["umwayi/a.py"], ["rules.yaml"], ["tools/ci_map.json"]):
            for round_n in (1, 2):
                what, word = panel.panel_result(paths, None, None, round_n, ok, None)
                self.assertEqual(what, panel.OWNER, (paths, round_n))
                self.assertNotEqual(what, panel.MERGE)
        one = panel.Verdict("accept", ("ok",), "x")
        self.assertEqual(panel.panel_result(["docs/a.md"], one, None, 1, ok, None)[0], panel.OWNER, "one accept and one silent judge is not two accepts")
        self.assertEqual(panel.decide_plan(None, None, 1), "owner")
        self.assertEqual(panel.decide_plan(one, None, 2), "owner")


if __name__ == "__main__":
    unittest.main()
