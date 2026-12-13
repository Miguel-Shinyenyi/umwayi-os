"""Concurrency step 2 (owner, 2026-12-11): an entry names the supervised run that made it, and the supervisor's readers
leave out only the entries that are certainly another run's. Entries with no id still count."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.budget.support import READ, BudgetCase
from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import budget, goalbudget, logbook, rules, units
from umwayi import goalrun as gr

WHEN = "2026-12-11"
MINE, OTHER, GONE = "a" * 16, "b" * 16, "c" * 16
BLOCK = "No rule gave Ask me first; action type: tool_bash; command word: {}"


class TwoRunsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def add(self, source, added, run=None):
        logbook.append(self.root, logbook.Entry(WHEN, source, added, "x" + logbook.supervised_mark(run), "x"))

    def reserve(self, run, agent="reviewer"):
        logbook.append(self.root, budget.entry(WHEN, budget.reserve_text(run, agent, "claude-code", 100), "x", "x"))

    def settle(self, run, agent="reviewer"):
        reading = units.Reading(units.MEASURED, 100, "x")
        logbook.append(self.root, budget.entry(WHEN, budget.settle_text(run, agent, "claude-code", 100, reading, None), "x", "x"))

    def mark(self, run=MINE):
        return gr.run_mark(gr.logbook_mark(self.root), {run})

    def block(self, word, run=None):
        self.add("umwayi check", BLOCK.format(word), run)

    def test_the_entries_of_two_interleaved_runs_are_told_apart(self):
        self.reserve(OTHER)  # started before mine and still running
        mine, theirs = self.mark(MINE), self.mark(OTHER)
        self.reserve(MINE)
        self.block("git", MINE)
        self.block("curl", OTHER)
        self.block("rm", OTHER)
        self.add("umwayi agent run", "Unchecked tool calls during the run of agent reviewer: 2", MINE)
        self.add("umwayi agent run", "Unchecked tool calls during the run of agent reviewer: 5", OTHER)
        self.add("umwayi agent run", "Enforcement broker lost during the run of agent reviewer", OTHER)
        self.assertEqual(gr.block_since(self.root, mine)["command"], "git")
        self.assertEqual(gr.block_since(self.root, theirs)["command"], "rm")
        self.assertEqual((gr.count_since(self.root, mine), gr.count_since(self.root, theirs)), ((0, 1), (0, 2)))
        self.assertEqual((gr.unchecked_since(self.root, mine), gr.unchecked_since(self.root, theirs)), (2, 5))
        self.assertEqual((gr.broker_lost_since(self.root, mine), gr.broker_lost_since(self.root, theirs)), (False, True))

    def test_an_entry_that_cannot_be_attributed_still_counts(self):
        self.reserve(GONE)
        self.settle(GONE)
        mine = self.mark()
        self.reserve(MINE)
        self.block("git")  # no id: a hand run, an older logbook, a hook that got no variable
        self.block("curl", "d" * 16)  # an id with no reservation
        self.block("rm", GONE)  # the id of a run that had ended before this one started
        self.assertEqual(gr.count_since(self.root, mine), (0, 3))
        logbook.append(self.root, logbook.Entry(WHEN, "umwayi check", BLOCK.format("sed"),
                                                logbook.supervised_mark(OTHER) + logbook.supervised_mark(MINE), "x"))
        self.assertEqual(gr.block_since(self.root, mine)["command"], "sed")  # two ids name no run

    def test_another_runs_refusal_does_not_say_that_mine_did_not_start(self):
        mine = self.mark()
        self.reserve(OTHER)
        self.reserve(MINE)
        led = budget.read_ledger(self.root)
        self.add("umwayi agent run", "Agent reviewer did not start: x", OTHER)
        self.assertTrue(gr.helper_started(self.root, mine, frozenset(), led, "reviewer"))
        self.add("umwayi agent run", "Agent reviewer did not start: x")
        self.assertFalse(gr.helper_started(self.root, mine, frozenset(), led, "reviewer"))

    def test_spend_still_counts_every_new_run_of_the_agent(self):
        self.reserve(MINE)
        self.reserve(OTHER)
        self.assertEqual(goalbudget.spent_micros(frozenset(), budget.read_ledger(self.root), "reviewer"), 200)

    def test_a_run_started_inside_a_run_counts_for_it_whatever_its_agent_and_a_strangers_does_not(self):
        def reserve(run, agent, parent=None):
            e = budget.entry(WHEN, budget.reserve_text(run, agent, "claude-code", 100), "x" + logbook.supervised_mark(parent), "x")
            logbook.append(self.root, e)

        reserve(MINE, "reviewer")
        reserve(OTHER, "reviewer")  # a sibling run of the same agent: not mine
        reserve(GONE, "helper", parent=MINE)  # started inside mine by another agent
        reserve("d" * 16, "reviewer", parent=OTHER)
        led = budget.read_ledger(self.root)
        self.assertEqual(goalbudget.spent_micros(frozenset(), led, "reviewer", MINE), 200)
        self.assertEqual(goalbudget.spent_micros(frozenset({GONE}), led, "reviewer", MINE), 100)  # before the window
        self.assertFalse(goalbudget.window_measured(frozenset(), led, "reviewer", MINE))

    def test_the_id_is_for_its_own_root_only(self):
        value = {logbook.SUPERVISED_RUN: logbook.supervised_value(self.root, MINE)}
        self.assertEqual(logbook.supervised_run(self.root, value), MINE)
        self.assertIsNone(logbook.supervised_run(self.root / "elsewhere", value))
        for bad in ("", MINE, "x:" + str(self.root)):
            self.assertIsNone(logbook.supervised_run(self.root, {logbook.SUPERVISED_RUN: bad}))

    def test_a_check_entry_names_the_run_before_the_autonomy_text(self):
        d = rules.Decision(rules.NO, None, "r", autonomy_text="; autonomy: x")
        self.assertTrue(rules.log_entry(d, WHEN, MINE).checked.endswith(f"; supervised run: {MINE}; autonomy: x"))
        self.assertNotIn("supervised run", rules.log_entry(d, WHEN).checked)


class ChildTests(BudgetCase):
    def given(self, run, name="reviewer", *steps):
        return self.umwayi("run", name, "--prompt", "Do the task", "--run-id", run, extra=self.script(*steps))

    def test_agent_run_reserves_and_logs_under_the_given_id(self):
        self.given(MINE, "reviewer", READ)
        self.assertEqual(list(budget.read_ledger(self.root).reserves), [MINE])
        named = {e.source for e in self.entries() if logbook.supervised_run_of(e.checked) == MINE}
        self.assertEqual(named, {"umwayi agent run", "umwayi check"})
        self.given(MINE)  # the id is taken: a fresh one, and the ledger stays readable
        self.assertEqual(len(budget.read_ledger(self.root).reserves), 2)

    def test_a_run_given_a_taken_id_cannot_hide_spend_from_the_run_of_that_id(self):
        """G-0256 C0 (the guide's G-0261 point 1). A process that was given the id first reserves under it; the
        supervisor's real child then finds it taken. Both count for the supervisor of that id: nothing is left out."""
        self.given(MINE, "reviewer", READ)  # the copy, first
        self.given(MINE, "reviewer", READ)  # the real child
        led = budget.read_ledger(self.root)
        fresh = next(i for i in led.reserves if i != MINE)
        self.assertEqual(led.reserves[fresh].parent, MINE)
        everything = goalbudget.spent_micros(frozenset(), led, "reviewer")
        self.assertEqual(goalbudget.spent_micros(frozenset(), led, "reviewer", MINE), everything)
        counted = goalbudget.own_before(frozenset(), led, "reviewer", MINE)
        self.assertEqual(goalbudget.spent_micros(counted, led, "reviewer"), everything)  # as goalrun counts it

    def test_a_run_id_of_another_shape_starts_nothing(self):
        self.assertEqual(self.given("not-an-id").returncode, 64)
        self.assertEqual(self.log_text(), "")

    def test_a_hand_run_names_no_id(self):
        self.run_agent("reviewer", READ)
        self.assertNotIn("supervised run", self.log_text())


class SupervisorTests(cs.CmdCase):
    def test_every_child_gets_its_own_run_id(self):
        goal = self.g_approved()
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps(), "spend": 2},
                   {"steps": rs.check_steps(), "spend": 1}]
        seen, spawn = [], rs.ChildDouble.spawn

        def record(children, argv, cwd, environ):
            seen.append(argv[argv.index("--run-id") + 1] if "--run-id" in argv else None)
            return spawn(children, argv, cwd, environ)

        with mock.patch.object(rs.ChildDouble, "spawn", record):
            self.assertEqual(self.call("run", goal, scripts=scripts), 0, self.err)
        # 2026-12-13: one more run than before, the guide's final look at the tester's evidence (the owner's word).
        self.assertEqual((len(seen), len(set(seen)), None in seen), (4, 4, False))


if __name__ == "__main__":
    unittest.main()
