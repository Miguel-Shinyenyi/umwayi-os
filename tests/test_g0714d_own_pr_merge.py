"""G-0714d (e2e40 E40-13, 01, 10, 05, 06, 07, 09): umwayi merges its own pull request, and the panel answers what waits.
Fake clock, planted state, no network and no helper. Each test fails on the code of fa2f7ec6."""
from __future__ import annotations

import dataclasses
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import types

from deploy import amendlane, shadow
from tests import test_deploy_driver as base
from tests.goal import cmdsupport as cs
from umwayi import goal as gl, goalloop, goalrun as gr, goalstate as gs, needsyou, refusalnote

READY = {"state": "OPEN", "draft": False, "pending": 0, "failed": 0, "green": True, "merge_state": "CLEAN", "owner_stop": False}


def facts(**kw):
    return dict(READY, **kw)


class OwnPrWord(unittest.TestCase):
    def test_a_green_clean_open_pull_request_is_ready(self):  # old code: no `own_pr_word`
        self.assertEqual(shadow.own_pr_word(facts()), ("ready", ""))

    def test_every_other_state_says_why(self):
        self.assertEqual(shadow.own_pr_word(facts(pending=3, green=False))[1], "CI pending 3 check(s)")
        self.assertEqual(shadow.own_pr_word(facts(failed=1, green=False))[1], "CI failed 1 check(s)")
        self.assertIn("draft", shadow.own_pr_word(facts(draft=True, green=False))[1])
        self.assertIn("merge state behind", shadow.own_pr_word(facts(merge_state="BEHIND"))[1])
        self.assertEqual(shadow.own_pr_word(facts(state="MERGED"))[0], "done")
        self.assertEqual(shadow.own_pr_word(None)[0], "wait")

    def test_owner_stop_on_the_first_body_line_is_not_read(self):  # G-0718a (owner order 2026-12-27): old code: `stay`
        self.assertEqual(shadow.own_pr_word(facts(owner_stop=True)), ("ready", ""))


class OwnPrPass(base.Case):
    def lane(self, seq):
        """A driver whose own pull request is 579 and whose facts come from `seq` (the last one repeats)."""
        d = self.driver(project=dataclasses.replace(base.PROJECT, panel_merges=True), slice_s=3600)
        self.asked = []
        d.own_numbers = lambda: [579]
        d.judge_new = lambda *a, **k: self.asked.append("judge") or 1
        d.merge_judged = lambda *a, **k: self.asked.append("merge") or 1
        d.stop_asked = lambda: False
        it = iter(seq)
        self.last = None

        def read(root, number):
            self.last = next(it, self.last)
            return self.last
        return d, read

    def test_a_green_clean_pull_request_gets_the_vote_and_the_merge_at_once(self):  # old code: no `own_pr_pass`
        d, read = self.lane([facts()])
        self.assertGreaterEqual(d.own_pr_pass(facts_of=read), 1)
        self.assertEqual(self.asked[:2], ["judge", "merge"], self.asked)

    def test_a_pull_request_with_pending_checks_is_polled_and_then_merged(self):
        d, read = self.lane([facts(pending=3, green=False), facts(pending=1, green=False), facts()])
        d.own_pr_pass(wait_s=600, facts_of=read)
        self.assertEqual(self.asked[:2], ["judge", "merge"], self.asked)
        self.assertTrue(any("Own PR #579 waits: CI pending 3 check(s)" in x for x in self.out), self.out)
        self.assertEqual(self.clock, 60.0, "two polls of 30 s")

    def test_the_wait_is_bounded_and_the_line_says_what_is_pending(self):
        d, read = self.lane([facts(pending=2, green=False)])
        d.own_pr_pass(wait_s=90, facts_of=read)
        self.assertEqual(self.asked, [])
        self.assertLessEqual(self.clock, 90.0)
        self.assertTrue(any("Own PR #579 waits: CI pending 2 check(s)" in x for x in self.out), self.out)

    def test_an_owner_stop_line_does_not_hold_the_pull_request_back(self):  # G-0718a: old code: left with one line, nothing asked
        d, read = self.lane([facts(owner_stop=True)])
        d.own_pr_pass(facts_of=read)
        self.assertEqual(self.asked[:2], ["judge", "merge"], self.asked)
        self.assertFalse(any("Owner stop" in x for x in self.out), self.out)

    def test_the_review_lane_reads_a_passed_over_pull_request_when_its_checks_end(self):
        d = self.driver(slice_s=3600)
        d.root.mkdir(parents=True, exist_ok=True)
        d._passed_over = {579: "h1"}
        self.ci_runs = {579}
        self.clock = 100.0
        self.assertFalse(d.own_ci_done(), "still running")
        self.ci_runs = set()
        self.clock = 200.0
        self.assertTrue(d.own_ci_done())
        self.assertFalse(d.own_ci_done(), "reported once")


class AnswerOrder(base.Case):
    def test_an_overdue_or_renewed_ask_goes_before_every_other(self):  # old code: `answer_rank` only
        d = self.driver(slice_s=3600)
        d.now = lambda: 1000.0
        reads = {("G-1", "T-01"): {"reason": "ask", "approval": {"deadline": 500, "renewed": True}},
                 ("G-2", "T-01"): {"reason": "leftover", "approval": {"deadline": 9000}},
                 ("G-3", "T-01"): {"reason": "ask", "approval": {"deadline": 400}}}
        with mock.patch("umwayi.goalstate.read_task", lambda root, g, t: reads[(g, t)]):
            order = sorted(reads, key=lambda k: d.answer_order(*k))
        self.assertEqual(order, [("G-3", "T-01"), ("G-1", "T-01"), ("G-2", "T-01")])


class AmendTime(unittest.TestCase):
    def test_the_amendment_votes_stop_when_the_time_share_is_used(self):  # old code: no `time_ok`
        said, voted = [], []
        rows = [("A-1", "new_rule", "r1", "open"), ("A-2", "new_rule", "r2", "open")]
        with mock.patch("deploy.amendlane.amend.list_all", lambda root: rows), mock.patch("deploy.amendlane.amend.stopped", lambda r: False), \
                mock.patch("deploy.amendlane.propose_new", lambda *a: []), mock.patch("umwayi.gapfeed.shadow_on_root", lambda r: True), \
                mock.patch("deploy.amendlane.amend.NEW_RULE", "new_rule"), mock.patch("deploy.amendlane.amend.OPEN", "open"), \
                mock.patch("deploy.amendlane.amend.refuse_never", lambda *a: None), \
                mock.patch("deploy.amendlane.amendvote.start_vote", lambda *a, **k: voted.append(a[1]) or {"status": "refused"}):
            amendlane.run(Path("/x"), ["a", "b"], out=said.append, time_ok=lambda: not voted)
        self.assertEqual(voted, ["A-1"])
        self.assertTrue(any("time share is used up with 1 proposal" in x for x in said), said)


class OtherPlatformRule(unittest.TestCase):
    RUN = "a" * 16

    def test_a_codex_run_is_not_blamed_for_an_opencode_rule(self):  # old code: the entry with no platform stayed
        with tempfile.TemporaryDirectory() as t:
            Path(t, "rules.yaml").write_text("rules:\n  - id: oc-build-no-chain\n    title: t\n    text: x\n    cause: c\n    verdict: no\n"
                                             "    matchers:\n      platform: opencode\n      type: tool_shell\n", encoding="utf-8")
            block = NS(source=gr.BLOCK_SOURCE, added="Rule oc-build-no-chain gave No; action type: tool_shell; command word: git",
                       checked="rules matched: oc-build-no-chain")
            mine = NS(source=gr.BLOCK_SOURCE, added="Rule oc-build-no-chain gave No; action type: tool_shell",
                      checked=f"rules matched: oc-build-no-chain; supervised run: {self.RUN}")
            with mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves={self.RUN: 1, "b" * 16: 1}, settles={})):  # two runs are active, as in e2e40
                codex = gr.own_entries([block, mine], gr.run_mark(0, {self.RUN}, "codex"), t)
                opencode = gr.own_entries([block, mine], gr.run_mark(0, {self.RUN}, "opencode"), t)
            self.assertEqual(codex, [mine], "the entry that names this run stays, the opencode rule's block is dropped")
            self.assertEqual(opencode, [block, mine])

    def test_a_single_run_keeps_the_entry(self):  # one active run: the entry cannot be another run's
        with tempfile.TemporaryDirectory() as t:
            Path(t, "rules.yaml").write_text("rules:\n  - id: oc-build-no-chain\n    title: t\n    text: x\n    cause: c\n    verdict: no\n"
                                             "    matchers:\n      platform: opencode\n      type: tool_shell\n", encoding="utf-8")
            block = NS(source=gr.BLOCK_SOURCE, added="Rule oc-build-no-chain gave No; action type: tool_shell; command word: git", checked="rules matched: oc-build-no-chain")
            with mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves={self.RUN: 1}, settles={})):
                self.assertEqual(gr.own_entries([block], gr.run_mark(0, {self.RUN}, "codex"), t), [block])


class GuardName(unittest.TestCase):
    def test_a_guard_refusal_names_the_guard(self):  # old code: no `guard_words`
        self.assertEqual(gr.guard_words(NS(guard=("rules.yaml", "units.yaml"), broker_lost=False, unchecked=0)),
                         "guard file changed: rules.yaml, units.yaml")
        self.assertIn("broker", gr.guard_words(NS(guard=(), broker_lost=True, unchecked=0)))
        self.assertIn("no check entry", gr.guard_words(NS(guard=(), broker_lost=False, unchecked=2)))
        line = refusalnote.describe("u-guide", "claude-code", "guard", None, None, gr.guard_words(NS(guard=("rules.yaml",), broker_lost=False, unchecked=0)))
        self.assertIn("cause: guard: guard file changed: rules.yaml", line)

    def test_the_replan_gets_a_hint_for_the_guard_word(self):
        self.assertIn("guard", gr.REFUSAL_HINTS)
        self.assertTrue(gr.refusal_lines("guard", []), "the guide of the replan is told")


class NamedPaths(unittest.TestCase):
    def test_two_scan_rows_on_one_file_share_it(self):  # old code: a row that is no gap row named no file
        a = NS(title="Scan: tidy docs/enforce-audit-design.md headings", text="")
        b = NS(title="Scan: fix the table in docs/enforce-audit-design.md", text="")
        self.assertEqual(goalloop._named_paths(a), ("docs/enforce-audit-design.md",))
        from umwayi import rowpass
        taken, waiting = rowpass.batch(["a", "b"], lambda i: goalloop._named_paths({"a": a, "b": b}[i]), 3)
        self.assertEqual((taken, waiting), (["a"], ["b"]))

    def test_the_files_of_a_row_in_work_hold_the_other_rows(self):
        from umwayi import rowpass
        taken, waiting = rowpass.batch(["b"], lambda i: ("docs/enforce-audit-design.md",), 3, busy={"docs/enforce-audit-design.md"})
        self.assertEqual((taken, waiting), ([], ["b"]))


class ShadowWords(cs.CmdCase):
    def test_a_wait_only_the_owner_decides_says_the_panel_decides_next_in_shadow_mode(self):  # old code: `Waiting for you ... umwayi goal answer`
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "unclear", when=self.when, now=self.clock())
        ctx = types.SimpleNamespace(root=self.root, now=0.0, when=self.when)
        with mock.patch.object(gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value="budget_said_ask"):
            gate = goalloop._gate_all(ctx)[0]
        self.assertTrue([x for x in gate if "The panel decides next" in x and goal in x], gate)
        self.assertFalse([x for x in gate if "Waiting for you" in x or "umwayi goal answer" in x], gate)
        with mock.patch.object(gl, "_shadow_run", return_value=False), mock.patch.object(needsyou, "owner_cause", return_value="budget_said_ask"):
            self.assertTrue([x for x in goalloop._gate_all(ctx)[0] if "Waiting for you" in x])


if __name__ == "__main__":
    unittest.main()
