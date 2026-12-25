"""G-0677p (Modal run e2e32): silent judges. A judge ask only reads, so it takes the root run lock shared; a lock refusal is no verdict, no
bad exit and no mark; too few ready helpers is a wait; the draw skips an agent whose check failed. Fakes only, no network."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import judgelog, panelstep, shadow
from tests.budget.support import READ, BudgetCase
from umwayi import agents, budget, panel, roleseats, runlock

BUSY = "Another umwayi run (an AI helper, a job or a workflow) holds the run lock (.umwayi/run.lock). Nothing was done."


def proc(code, out="", err=""):
    return subprocess.CompletedProcess(["x"], code, out, err)


@unittest.skipIf(runlock.fcntl is None, "fcntl is not available on this platform")
class ReaderLockTests(BudgetCase):
    def started(self):
        return len(budget.read_ledger(self.root).reserves)

    def test_a_judge_run_goes_beside_another_reader_or_a_builder_that_holds_it_shared(self):
        with runlock.held(self.root, shared=True):
            p = self.run_agent("reviewer", READ, extra={agents.READ_RUN_ENV: "1"})
        self.assertEqual((p.returncode, self.started()), (0, 1), p.stdout + p.stderr)

    def test_a_run_without_the_mark_is_still_refused_beside_a_reader(self):
        with runlock.held(self.root, shared=True):
            p = self.run_agent("reviewer", READ)
        self.assertEqual((p.returncode, self.started()), (3, 0))

    def test_a_writer_is_refused_beside_a_reader(self):
        with runlock.held(self.root, shared=True):
            with self.assertRaises(runlock.RunLockBusy):
                with runlock.held(self.root):
                    pass

    def test_an_agent_that_writes_is_not_a_read_only_run(self):
        with mock.patch.dict("os.environ", {agents.READ_RUN_ENV: "1"}):
            for writes, want in ((False, True), (True, False)):
                self.assertIs(agents._Run.read_only_run(SimpleNamespace(agent=SimpleNamespace(writes=writes))), want)
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertIs(agents._Run.read_only_run(SimpleNamespace(agent=SimpleNamespace(writes=False))), False)


class LockRefusalTests(unittest.TestCase):
    def test_a_refusal_is_started_once_more_after_a_jittered_wait_and_says_so(self):
        calls = []

        def fake(*a, **k):
            calls.append(k["env"].get("UMWAYI_READ_RUN"))
            return proc(3, BUSY) if len(calls) == 1 else proc(0, "ok")

        with mock.patch.object(shadow.subprocess, "run", fake), mock.patch.object(shadow.time, "sleep") as sl, \
                mock.patch("builtins.print") as pr:
            p = shadow._proc("/r", "u-codex", "hi")
        self.assertEqual((p.returncode, calls), (0, ["1", "1"]))
        self.assertTrue(shadow.LOCK_WAIT_S <= sl.call_args[0][0] <= 2 * shadow.LOCK_WAIT_S)
        self.assertIn("run lock was busy", pr.call_args[0][0])

    def test_only_the_lock_refusal_is_a_lock_busy(self):
        self.assertTrue(shadow.lock_busy(proc(3, BUSY)))
        self.assertFalse(shadow.lock_busy(proc(3, "Ask me first: the kill switch")))
        self.assertFalse(shadow.lock_busy(proc(1, BUSY)))

    def test_a_judge_refused_twice_is_no_verdict_no_bad_run_and_no_mark(self):
        said, marks = [], []
        jl = judgelog.JudgeLog(said.append)
        jl.root = "/r"
        with mock.patch.object(shadow, "last_outcome", lambda: {"why": "ran", "exit": 3, "klass": "lock_busy"}), \
                mock.patch.object(jl, "_not_ready", lambda *a: marks.append(a)):
            jl.last["u-codex"] = SimpleNamespace(verdict="accept", codes=("ok",), reason="")
            jl._say("u-codex", "no nonce here", "", 10.6, None)
        self.assertEqual(marks, [])
        self.assertNotIn("u-codex", jl.bad)
        self.assertIn("u-codex", jl.unavailable)
        self.assertEqual(jl.last["u-codex"].verdict, "accept")  # an earlier real verdict is never overwritten
        self.assertTrue(any("run lock was busy twice" in x for x in said), said)
        self.assertFalse(any("no verdict line" in x for x in said), said)

    def test_a_verdict_refused_for_no_research_is_printed_as_none(self):
        said = []
        jl = judgelog.JudgeLog(said.append)
        jl.asks = 2
        jl.last["u-vibe"] = SimpleNamespace(verdict="accept", codes=("ok",), reason="")
        jl.counts_none("u-vibe")
        jl.summary("plan G-M0127")
        self.assertIn("u-vibe none (no research, counted as none)", said[-1])
        self.assertNotIn("u-vibe accept", said[-1])


class WaitAndDrawTests(unittest.TestCase):
    def test_one_ready_helper_is_a_wait_with_one_fixed_line(self):
        members = [("u-a", "claude-code"), ("u-b", "claude-code")]
        with self.assertRaises(panel.PanelWait) as c:
            panel.pick("a" * 16, "k", "u-a", "claude-code", members)
        self.assertIsInstance(c.exception, panel.PanelError)
        self.assertEqual(c.exception.line(), "the panel waits: only 1 helper ready (u-b)")
        self.assertEqual(panel.PanelWait("x", ("u-a",)).line(), "the panel waits: only 1 helper ready (u-a)")

    def test_the_agent_check_refusal_is_read_from_the_approval_lines(self):
        said = ["Refused: x", "agent check u-hermes-build did not pass, so it cannot be gated. Nothing changed."]
        self.assertEqual(panelstep._check_failed(said), "u-hermes-build")
        self.assertIsNone(panelstep._check_failed(["Another umwayi goal command holds the goal lock"]))  # a lock refusal marks nothing

    def test_a_failed_check_marks_the_agent_so_the_draw_skips_it(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(roleseats.mark_not_ready(d, "u-hermes-build", "exit_2"))
            self.assertIn("u-hermes-build", roleseats.cooling(d))

    def test_a_reserve_that_is_marked_out_does_not_sit_in(self):
        with tempfile.TemporaryDirectory() as d:
            roleseats.mark_not_ready(d, "u-droid", "usage_limit")
            names = ["u-a", "u-b", "u-c", "u-droid"]
            plats = ["claude-code", "opencode", "copilot", "droid"]
            roles = panel.Roles("u-a", ("u-b", "u-c"), False, "u-droid")
            with mock.patch.object(shadow, "platforms_of", lambda r, n: plats), mock.patch.object(shadow, "writers_of", lambda r, n: set()), \
                    mock.patch.object(shadow, "judge_pool", lambda: tuple(plats)), mock.patch.object(shadow, "_limit_names", lambda r, n: set()), \
                    mock.patch.object(shadow, "switched_off", lambda r, n: set()):
                self.assertIsNone(shadow.reseat_next(d, "u-a", names, roles, "u-c"))


if __name__ == "__main__":
    unittest.main()
