"""G-0715i (Q-1669, Q-1670, Q-1674, Q-1675, Q-1677, Q-1678, Q-1679, Q-1654; e2e41 E41-30, E41-46, E41-47, E41-31, E41-32, E41-34, E41-35,
E41-36, E41-09): loop and lane robustness. Scratch roots, fake supervisors, no network, no helper. Each test fails on the code of 611433e2."""
from __future__ import annotations

import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import test_goal_loop as tl
from umwayi import budget, goalloop, loopspend, taskqueue
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi.errors import UmwayiError


class OddExitKeepsTheLane(tl.LoopCase):
    """E41-30/46/47: a task that ends as `running` (unlogged) is a fault of that task. The loop marks it, queues a gap row and goes on."""

    def setUp(self):
        super().setUp()
        self.calls = 0

    def fake_supervise(self, env, goal):
        task = gr.next_queued(self.root, goal)
        if task is None:
            return gr.Outcome(0, "in review", "checked", "waiting")
        self.calls += 1
        self.started.append((goal, task))
        gs.change_state(self.root, goal, task, "running", "start", when=self.when, now=self.clock())
        if self.calls == 1:  # the first run ends with no end state and no record: the shape of G-M0138 T-01
            return gr.Outcome(2, "running", "", "unlogged")
        gs.change_state(self.root, goal, task, "in review", "checked", when=self.when, now=self.clock(),
                        branch=f"umwayi/{goal.lower()}-{task.lower()}", tip="b" * 40, spent_uu=10)
        return gr.Outcome(0, "in review", "checked", "in_review")

    def test_odd_exit_is_a_task_fault_not_an_end(self):
        goal = self.g_ready(2)
        with mock.patch.object(goalloop, "TASK_FAULT_WAIT_S", 0, create=True):
            code = self.loop(goal, passes=6)
        self.assertNotEqual(code, goalloop.NO, self.text())  # old code: 2 and "The goal loop ends."
        self.assertNotIn("The goal loop ends.", self.text())
        self.assertGreater(len(self.started), 1, self.started)  # the lane started more work after the fault
        self.assertIn("ended in a way the loop did not expect", self.text())
        self.assertIn("cause unlogged", self.text())

    def test_the_task_is_not_left_running_and_a_gap_row_names_the_cause(self):
        goal = self.g_ready(1)
        with mock.patch.object(goalloop, "TASK_FAULT_WAIT_S", 0, create=True):
            self.loop(goal, passes=1)
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["state"], "running")
        rows = [r for r in taskqueue.list_rows(self.root) if taskqueue.gap_of(r.title) == "task_fault"]
        self.assertEqual(len(rows), 1, [r.title for r in rows])
        self.assertIn("cause unlogged", rows[0].recommendation)

    def test_a_record_word_with_no_state_is_a_task_fault_too(self):
        o = NS(exit=2, state="", reason="", word="record")
        self.assertTrue(goalloop.odd_exit(o, ("G-0001", "T-01")))
        self.assertIsNone(goalloop._after(self.ctx(), o, None, ("G-0001", "T-01")))

    def test_a_plain_failure_still_ends_the_loop(self):
        o = NS(exit=2, state="failed", reason="builder", word="agent_exit_2")
        self.assertFalse(goalloop.odd_exit(o, ("G-0001", "T-01")))
        self.assertEqual(goalloop._after(self.ctx(), o, None, ("G-0001", "T-01"))[0], goalloop.NO)
        self.assertFalse(goalloop.odd_exit(NS(exit=2, state="running", reason="", word="x"), None))  # a plan run has no picked task


class RetryKeyReleased(tl.LoopCase):
    """E41-31: a fix try that was not counted gives its key back."""

    def test_an_uncounted_try_releases_the_key(self):
        goal = self.g_ready(1)
        st = goalloop._State()
        key = ("retry", goal, "T-01", 0)
        st.held.add(key)
        with mock.patch.object(goalloop.gl, "_fix_results", return_value=[]):
            goalloop._release_uncounted(self.ctx(), st, key, goal, "T-01", 0, 2)
        self.assertNotIn(key, st.held)  # old code: no such function, the key stayed held for the whole loop run
        self.assertEqual(st.released[key], 1)

    def test_a_counted_try_keeps_its_key(self):
        goal = self.g_ready(1)
        st = goalloop._State()
        key = ("retry", goal, "T-01", 0)
        st.held.add(key)
        with mock.patch.object(goalloop.gl, "_fix_results", return_value=["failed"]):
            goalloop._release_uncounted(self.ctx(), st, key, goal, "T-01", 0, 2)
        self.assertIn(key, st.held)

    def test_a_try_that_answers_ok_or_no_code_keeps_its_key(self):
        goal = self.g_ready(1)
        st = goalloop._State()
        key = ("retry", goal, "T-01", 0)
        for ran in (0, None, mock.MagicMock()):
            st.held.add(key)
            with mock.patch.object(goalloop.gl, "_fix_results", return_value=[]):
                goalloop._release_uncounted(self.ctx(), st, key, goal, "T-01", 0, ran)
            self.assertIn(key, st.held)

    def test_the_release_is_bounded(self):
        goal = self.g_ready(1)
        st = goalloop._State()
        key = ("retry", goal, "T-01", 0)
        with mock.patch.object(goalloop.gl, "_fix_results", return_value=[]):
            for _ in range(goalloop.RELEASE_MAX + 2):
                st.held.add(key)
                goalloop._release_uncounted(self.ctx(), st, key, goal, "T-01", 0, 2)
        self.assertIn(key, st.held)  # the fourth release is refused
        self.assertEqual(st.released[key], goalloop.RELEASE_MAX)


class WaitReason(tl.LoopCase):
    """E41-36: a queued task that no pass started names a reason word."""

    def test_the_fallback_line_names_a_reason(self):
        goal = self.g_ready(1)
        line = goalloop.wait_reason(self.ctx(), goal, "T-01")
        self.assertTrue(line.startswith("reason "), line)
        self.assertNotIn("for its turn", line)

    def test_a_full_window_is_the_reason(self):
        goal = self.g_ready(1)
        with mock.patch.object(goalloop, "_running_count", return_value=99):
            self.assertTrue(goalloop.wait_reason(self.ctx(), goal, "T-01").startswith("reason window"))

    def test_queued_waits_carry_the_reason(self):
        goal = self.g_ready(1)
        lines = goalloop._queued_waits(self.ctx(), set(), set(), set())
        self.assertTrue(lines and all("reason " in x for x in lines), lines)  # old code: "... and waits for its turn."


class RecordCause(unittest.TestCase):
    """E41-32: every RECORD_FAILED site prints a cause line."""

    def test_the_helper_prints_the_fixed_line_and_the_cause(self):
        said = []
        gr.say_record_cause(said.append, "the usage pause entry", UmwayiError("logbook lock held by PID 2555, step check_writable"))
        self.assertEqual(said[0], gr.RECORD_FAILED)
        self.assertIn("Cause of the record failure: the write of the usage pause entry failed (UmwayiError: logbook lock held by PID 2555", said[1])

    def test_a_record_failed_with_a_cause_word_uses_it(self):
        said = []
        gr.say_record_cause(said.append, "step 2 of the fix try", gs.RecordFailed(2, "LogWriteFailed at step 2"))
        self.assertIn("RecordFailed: LogWriteFailed at step 2", said[1])

    def test_no_site_says_the_fixed_line_alone(self):
        text = Path(gr.__file__).read_text(encoding="utf-8")
        import re
        alone = [m.start() for m in re.finditer(r"(?:say|out)\(RECORD_FAILED\)", text)]
        self.assertEqual(len(alone), 2, "only say_record_cause (out) and say_record_failed (self.say) may print the fixed line")


class BlameTrace(unittest.TestCase):
    """E41-34: the real shape of the e2e41 case: a codex builder, an entry of an OpenCode run (its own run id, `platform opencode`) refused by the
    OpenCode only rule `oc-build-no-chain`. The old filters kept it when the other run held no reservation (`several` false)."""
    CODEX_RUN, OC_RUN = "a" * 16, "c" * 16

    def block(self, with_platform=True):
        added = ("Rule oc-build-no-chain gave No; action type: tool_shell; command word: ls"
                 + ("; Matcher fields: platform opencode; type tool_shell" if with_platform else ""))
        return NS(source=gr.BLOCK_SOURCE, added=added, checked=f"rules matched: oc-build-no-chain; supervised run: {self.OC_RUN}")

    def rules(self, root):
        Path(root, "rules.yaml").write_text("rules:\n  - id: oc-build-no-chain\n    title: t\n    text: x\n    cause: c\n    verdict: no\n"
                                            "    matchers:\n      platform: opencode\n      type: tool_shell\n", encoding="utf-8")

    def test_the_entry_of_another_runs_own_id_and_platform_is_dropped_with_one_run_reserved(self):
        with tempfile.TemporaryDirectory() as t:
            self.rules(t)
            # only the codex run holds a reservation: the OpenCode run was a judge or guide run that reserved none, so `several` is false
            with mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves={self.CODEX_RUN: 1}, settles={})):
                got = gr.own_entries([self.block()], gr.run_mark(0, {self.CODEX_RUN}, "codex"), t)
            self.assertEqual(got, [])  # old code: [entry], so the codex builder was blamed

    def test_an_entry_of_this_runs_own_platform_stays(self):
        with tempfile.TemporaryDirectory() as t:
            self.rules(t)
            with mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves={self.CODEX_RUN: 1}, settles={})):
                got = gr.own_entries([self.block()], gr.run_mark(0, {self.CODEX_RUN}, "opencode"), t)
            self.assertEqual(len(got), 1)

    def test_the_trace_line_names_the_entry_and_the_conditions(self):
        with tempfile.TemporaryDirectory() as t:
            self.rules(t)
            entries = [self.block(with_platform=False)]  # an entry with no Matcher fields line: the older filters keep it
            with mock.patch.object(gr.logbook, "read_checked", return_value=entries), \
                    mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves={self.CODEX_RUN: 1}, settles={})):
                line = gr.blame_trace(Path(t), gr.run_mark(0, {self.CODEX_RUN}, "codex"))
        self.assertIn("rule oc-build-no-chain entry run " + self.OC_RUN, line)
        self.assertIn("entry platform unstamped", line)
        self.assertIn("platform codex", line)
        self.assertIn("a_several_runs no", line)
        self.assertIn("e_rule_platform_excludes_run yes", line)
        self.assertIn("d_entry_names_none_of_mine yes", line)


class OwnSeconds(unittest.TestCase):
    """E41-35: each run keeps its own seconds in the end line and in the run table; the ledger agent that differs from the drawn one is said."""

    def test_runs_text_and_run_rows_carry_each_runs_own_seconds(self):
        loopspend._RUNS.clear()
        loopspend._SECONDS.clear()
        try:
            loopspend.note_run("builder", "ab" * 8, 5, 40, "u-codex-build")
            loopspend.note_run("tester", "cd" * 8, 2, 7, "u-codex")
            text = loopspend.runs_text(loopspend.runs_since(0))
            self.assertIn(f"builder {'ab' * 8} 5 UU in 40 s", text)
            line = f"Loop: goal G-M0089 task T-01 run ended after 647 s: failed (tests).{text}"
            rows = budget.run_rows(line)
            self.assertEqual([r["seconds"] for r in rows], [40, 7])  # old code: [647, 647], the whole task on every run
        finally:
            loopspend._RUNS.clear()
            loopspend._SECONDS.clear()
            loopspend._DRAWN.clear()

    def test_a_line_without_own_seconds_keeps_the_attempt_seconds(self):
        line = f"Loop: goal G-M0089 task T-01 run ended after 647 s: failed (tests). Spent 7 UU: builder {'ab' * 8} 5 UU, tester {'cd' * 8} 2 UU."
        self.assertEqual([r["seconds"] for r in budget.run_rows(line)], [647, 647])


class GapRetry(unittest.TestCase):
    """E41-09: queue_gap tries once more after a short wait."""

    def test_a_busy_logbook_is_tried_again_once(self):
        calls, said, slept = [], [], []
        def add_gap(*a, **k):
            calls.append(1)
            if len(calls) == 1:
                raise UmwayiError("the logbook lock is held by PID 2555")
            return (None, True)
        run = types.SimpleNamespace(root="r", goal="G-0001", task="T-01", say=said.append, env=NS(when=lambda: "2026-12-27", sleep=slept.append),
                                    locked=lambda: __import__("contextlib").nullcontext())
        with mock.patch.object(taskqueue, "add_gap", add_gap):
            gr._Run.queue_gap(run, "failed", "tests")
        self.assertEqual((len(calls), said, slept), (2, [], [gr.GAP_RETRY_WAIT_S]))  # old code: one call and the "could not add" line

    def test_two_failures_say_the_cause_once(self):
        said = []
        run = types.SimpleNamespace(root="r", goal="G-0001", task="T-01", say=said.append, env=NS(when=lambda: "d", sleep=lambda s: None),
                                    locked=lambda: __import__("contextlib").nullcontext())
        with mock.patch.object(taskqueue, "add_gap", side_effect=UmwayiError("busy")):
            gr._Run.queue_gap(run, "failed", "tests")
        self.assertEqual(len(said), 1)
        self.assertIn("tried twice", said[0])


if __name__ == "__main__":
    unittest.main()
