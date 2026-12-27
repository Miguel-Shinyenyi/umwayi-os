"""G-0716o: faults of the live run e2e42 (Q-1695 to Q-1702). Scratch roots, no network, no helper.
A  E42-06 an unstamped block of an opencode only rule is not blamed on a vibe, aider or claude-code builder;
B  E42-08 a named rule that asks is a free restart in shadow mode, as a No rule is;
C  E42-02 a call with no rule files ONE open question for rules.yaml and the builder is told an allowed alternative;
D  E42-07 a busy logbook lock is tried once more after a short wait;
E  E42-03 the settle of a run is not lost to a busy lock, so the run is not charged the whole cap;
F  E42-05 a run that the helper redirect started under another agent still counts its own spend."""
from __future__ import annotations

import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import agents, budget, goalbudget, goalfix as gf, goalrun as gr, logbook, logwrite, openq, units
from umwayi.errors import UmwayiError

RULES = ("rules:\n  - id: oc-build-no-chain\n    title: t\n    text: x\n    cause: c\n    verdict: no\n"
         "    matchers:\n      platform: opencode\n      type: tool_shell\n")
MINE, OTHER = "a" * 16, "b" * 16


def block(rule="oc-build-no-chain", word="rm"):
    return NS(source=gr.BLOCK_SOURCE, added=f"Rule {rule} gave No; action type: tool_shell; command word: {word}", checked=f"rules matched: {rule}")


class UnstampedOpencodeBlock(unittest.TestCase):
    """The e2e42 shape: several runs active, an entry with no run id and no Matcher fields line, a rule of platform opencode."""

    def kept(self, platform, reserves):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "rules.yaml").write_text(RULES, encoding="utf-8")
            with mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves=reserves, settles={})):
                return gr.own_entries([block()], gr.run_mark(0, {MINE}, platform), t)

    def test_a_vibe_an_aider_and_a_claude_code_builder_are_not_blamed(self):  # old code: [entry] for each (the Blame trace of e2e42)
        for platform in ("vibe", "bedrock-aider", "claude-code"):
            self.assertEqual(self.kept(platform, {MINE: 1, OTHER: 1}), [], platform)

    def test_an_opencode_run_keeps_its_own_block(self):
        self.assertEqual(len(self.kept("opencode", {MINE: 1, OTHER: 1})), 1)

    def test_a_single_active_run_keeps_the_entry_as_before(self):
        self.assertEqual(len(self.kept("vibe", {MINE: 1})), 1)

    def test_the_trace_names_nothing_after_the_drop(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "rules.yaml").write_text(RULES, encoding="utf-8")
            with mock.patch.object(gr.logbook, "read_checked", return_value=[block()]), \
                    mock.patch.object(gr.budget, "parse_ledger", return_value=NS(reserves={MINE: 1, OTHER: 1}, settles={})):
                self.assertIsNone(gr.blame_trace(Path(t), gr.run_mark(0, {MINE}, "vibe")))


class AskRuleIsFree(unittest.TestCase):
    ASK = {"rule": "oc-ask-agent", "answer": "Ask me first", "type": "tool_other", "tool": "question"}

    def run_of(self, shadow=True):
        r = object.__new__(gr._FixRun)
        r.root = Path("/nonexistent")
        patch = mock.patch("umwayi.gapfeed.shadow_on_root", return_value=shadow)
        patch.start()
        self.addCleanup(patch.stop)
        return r

    def test_a_named_ask_rule_is_free_in_shadow_mode(self):  # old code: only a No answer was free, so the ask counted as failed try 1 of G-M0154
        self.assertTrue(self.run_of().block_is_free(self.ASK))

    def test_it_is_not_free_outside_shadow_mode_or_without_a_rule(self):
        self.assertFalse(self.run_of(False).block_is_free(self.ASK))
        self.assertFalse(self.run_of().block_is_free(dict(self.ASK, rule="none")))
        self.assertFalse(self.run_of().block_is_free(dict(self.ASK, rule="owner-path")))

    def test_the_next_packet_names_the_call_and_the_allowed_alternative(self):
        events = [{"kind": "block_free", "data": {"try_n": 1, "blocked": self.ASK}}]
        text = "\n".join(gf.free_block_lines(events))
        self.assertIn("tool_other (tool question)", text)
        self.assertIn(gf.ASK_FORM, text)  # old code: "That call is refused: do not make it again."
        self.assertNotIn("do not make it again", text)

    def test_a_no_chain_block_keeps_its_own_form(self):
        b = {"rule": "oc-build-no-chain", "answer": "No", "type": "tool_shell", "command": "rm"}
        self.assertIn("one command per call", gf.block_form(b).lower())


class NoRuleFilesOneQuestion(unittest.TestCase):
    RUN = {"rule": "none", "answer": "Ask me first", "type": "tool_other", "tool": "run"}

    def test_ask_owner_for_rule_files_one_open_question_and_no_yes_in_code(self):
        with tempfile.TemporaryDirectory() as t:
            root, said = Path(t), []
            (root / "rules.yaml").write_text("rules: []\n", encoding="utf-8")
            r = object.__new__(gr._FixRun)
            r.root, r.goal, r.task, r.env, r.say = root, "G-M0106", "T-01", NS(now=lambda: 1798372000), said.append
            r.ask_owner_for_rule(self.RUN, "codex")
            r.ask_owner_for_rule(self.RUN, "codex")  # the same need is one question for ever
            rows = openq.open_rows(root)
            self.assertEqual(len(rows), 1, rows)
            self.assertEqual((root / "rules.yaml").read_text(encoding="utf-8"), "rules: []\n")  # an owner file is never written
            self.assertIn("need: a Yes rule in the owner file rules.yaml for platform codex, action tool_other (tool run)", said[0])
            self.assertIn(gf.ASK_FORM, said[0])
            self.assertIn("Open question", said[0])

    def test_a_no_rule_ask_block_gets_the_form_in_the_next_packet(self):
        text = "\n".join(gf.free_block_lines([{"kind": "block_free", "data": {"try_n": 1, "blocked": self.RUN}}]))
        self.assertIn(gf.ASK_FORM, text)


class BusyLogbook(unittest.TestCase):
    def entry(self):
        return logbook.Entry("2026-12-27", "umwayi budget", "open pass test", "checked", "nothing")

    def hold(self, root, seconds):
        ready = threading.Event()

        def run():
            with logbook._lock(Path(root)):
                ready.set()
                time.sleep(seconds)
        th = threading.Thread(target=run)
        th.start()
        ready.wait(5)
        self.addCleanup(th.join)

    def test_a_write_that_meets_a_lock_held_for_one_second_succeeds_with_one_retry(self):  # old code: logbook.append raised LogbookBusy, the run ended (exit 2)
        with tempfile.TemporaryDirectory() as t, mock.patch.object(logbook, "LOCK_WAIT_SECONDS", 0.2):
            self.hold(t, 1.0)
            logwrite.append(Path(t), self.entry(), wait_s=1.2)
            self.assertEqual(len(logbook.read_checked(Path(t))), 1)

    def test_the_old_call_fails_on_the_same_lock(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(logbook, "LOCK_WAIT_SECONDS", 0.2):
            self.hold(t, 1.0)
            with self.assertRaises(logbook.LogbookBusy):
                logbook.append(Path(t), self.entry())

    def test_a_second_busy_answer_goes_up_unchanged_and_other_errors_at_once(self):
        waited = []
        with mock.patch.object(logbook, "append", side_effect=logbook.LogbookBusy("busy")):
            with self.assertRaises(logbook.LogbookBusy):
                logwrite.append(Path("/x"), self.entry(), sleep=waited.append)
        self.assertEqual(waited, [logwrite.RETRY_WAIT_S])
        waited.clear()
        with mock.patch.object(logbook, "append", side_effect=UmwayiError("broken")):
            with self.assertRaises(UmwayiError):
                logwrite.append(Path("/x"), self.entry(), sleep=waited.append)
        self.assertEqual(waited, [])

    def test_the_open_mode_pass_entry_goes_through_the_retry(self):
        text = Path(gr.__file__).read_text(encoding="utf-8")
        i = text.index("def _say_open_pass")
        self.assertIn("logwrite.append(run.root, budget.open_pass_entry", text[i:i + 1500])


class SettleSurvivesABusyLock(unittest.TestCase):
    """The real ledger shape: one reserve entry, then the settle entry of the run meets a lock held for one second."""

    def test_the_settle_is_written_and_the_reserve_is_released(self):  # old code: the settle failed, the reserve counted in full (600 UU for a 68 s run)
        with tempfile.TemporaryDirectory() as t, mock.patch.object(logbook, "LOCK_WAIT_SECONDS", 0.2), mock.patch.object(logwrite, "RETRY_WAIT_S", 1.2):
            root = Path(t)
            run = "c" * 16
            logbook.append(root, budget.entry("2026-12-27", budget.reserve_text(run, "u-builder", "claude-code", 6_000_000), "checked", "Nothing is spent."))
            ready = threading.Event()

            def hold():
                with logbook._lock(root):
                    ready.set()
                    time.sleep(1.0)
            th = threading.Thread(target=hold)
            th.start()
            self.addCleanup(th.join)
            ready.wait(5)
            holder = object.__new__(agents._Run)
            holder.root, holder.clock = root, lambda: "2026-12-27"
            reading = units.Reading(units.DECLARED, 1_000_000, "declared")
            why = holder._budget_log(budget.settle_text(run, "u-builder", "claude-code", 6_000_000, reading, None),
                                     "checked", budget.SETTLE_NOT_DONE)
            self.assertIsNone(why)
            ledger = budget.parse_ledger(logbook.read_checked(root))
            self.assertIn(run, ledger.settles)
            self.assertEqual(ledger.settles[run].micros, 1_000_000)


class RedirectedRunSpend(unittest.TestCase):
    def test_the_spend_of_a_run_that_the_ledger_names_for_another_agent_is_counted(self):  # old code: 0 UU, the window held only runs of the drawn agent
        run = "d" * 16
        before = frozenset()
        reserve = NS(agent="u-guide2", micros=6_000_000, parent=None)
        ledger = NS(reserves={run: reserve}, settles={run: NS(micros=1_000_000, tag="declared")})
        counted = goalbudget.own_before(before, ledger, "u-builder", run)
        self.assertEqual(goalbudget.spent_uu(counted, ledger, "u-builder", run), 100)
        self.assertEqual(goalbudget.spent_micros(counted, ledger, "u-builder", run), 1_000_000)

    def test_without_the_run_id_the_old_window_is_unchanged(self):
        ledger = NS(reserves={"e" * 16: NS(agent="u-guide2", micros=5, parent=None)}, settles={})
        self.assertEqual(goalbudget.spent_micros(frozenset(), ledger, "u-builder", None), 0)


if __name__ == "__main__":
    unittest.main()
