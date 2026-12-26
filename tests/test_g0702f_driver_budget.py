"""G-0702f: slice end accounting and the drain hold of the driver. Fake clock, fake loop process, fake ledger: no network, no helper.
E36-51 the panel phases add up to the panel's seconds (`other N s`);
E36-52 one `Slice spent:` line with measured, declared, reserved and released UU;
E36-07 the settle notes of a slice name the role and the agent of each run;
E36-53 the loop is not told to end at the drain time while a fix try is ready and a build still fits before the deadline;
E36-19 the owner list line names each `needs owner` cause with the word and who answers."""
from __future__ import annotations

import io
import signal
import unittest
from unittest import mock

from deploy import driver, rootstate
from tests import test_deploy_driver as base
from umwayi import budget, gapfeed, goalfix, loopspend, units


class Fake:
    """A loop process that runs until `end`, on the driver's fake clock, and keeps the signals it got."""
    def __init__(self, case, end):
        self.case, self.end, self.signals, self.returncode = case, end, [], None
        self.stdout = io.StringIO("")

    def poll(self):
        if self.returncode is None and self.case.clock >= self.end:
            self.returncode = 0
        return self.returncode

    def send_signal(self, sig):
        self.signals.append((sig, self.case.clock))

    def kill(self):
        self.returncode = 0

    def terminate(self):
        self.returncode = 0

    def wait(self, timeout=None):
        return self.returncode


class Case(base.Case):
    def make(self):
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        return d


class PanelPhasesTests(Case):
    def test_the_phases_line_ends_with_the_remainder_so_the_parts_add_up(self):  # E36-51: 378 s panel, 115 s named
        d = self.make()
        d._phase_s = {"answers": 10, "pull requests": 19, "plans": 0, "queue": 77, "late": 9}
        line = d.phases_line(378)
        self.assertIn("late 9 s, other 263 s (of 378 s)", line)
        self.assertEqual(d.phases_line(), "Panel phases: answers 10 s, pull requests 19 s, plans 0 s, queue 77 s, late 9 s")  # no wall time: as before


class SliceSpentTests(Case):
    def ledger(self):
        led = budget.Ledger()
        for n in range(3):
            led.reserves[f"r{n}"] = budget.Reserve(f"r{n}", "u-a", "opencode", 600 * units.MICROS_PER_UU, "2026-12-11")
            led.settles[f"r{n}"] = budget.Settle(f"r{n}", "u-a", "opencode", units.DECLARED, 100 * units.MICROS_PER_UU, (), (0, 0, 0, 0), 0, 0)
        led.reserves["old"] = budget.Reserve("old", "u-a", "opencode", 600 * units.MICROS_PER_UU, "2026-12-11")
        return led

    def test_the_end_of_slice_line_has_declared_reserved_and_released(self):  # E36-52
        d = self.make()
        d._ids_before = frozenset({"old"})
        state = rootstate.RootState(False, 0, (), {("G", "T-1"): "merged", ("G", "T-2"): "in review"}, (), {})
        with mock.patch.object(budget, "read_ledger", lambda root: self.ledger()), mock.patch.object(rootstate, "read", lambda r, day: state):
            line = d.spent_line(1800)
        self.assertIn("Slice spent: 3 runs, measured 0 UU, declared 300 UU, unknown 0 UU, reserved 1800 UU (released 1500 UU, 0 not settled)", line)
        self.assertIn("merged this slice 1, total 1, in review 1, minutes 30", line)  # G-0706d (NEW-A-04): the slice count beside the total
        self.assertIn("per run cap of units.yaml", line)

    def test_an_unreadable_ledger_gives_no_line(self):
        d = self.make()
        with mock.patch.object(budget, "read_ledger", side_effect=OSError):
            self.assertEqual(d.spent_line(60), "")


class SettleNoteRoleTests(unittest.TestCase):
    def test_each_note_names_the_role_and_the_agent(self):  # E36-07: four equal notes did not say what ran
        led = SliceSpentTests.ledger(None)
        loopspend._RUNS.clear()
        self.addCleanup(loopspend._RUNS.clear)
        loopspend.note_run("tester", "r0", 1)
        loopspend.note_run("judge", "r1", 1)
        notes = budget.new_settle_notes(led, frozenset({"old"}))
        self.assertEqual(len(notes), 3)
        self.assertIn("Budget: run r0 reserved 600 UU", notes[0])
        self.assertIn("Role tester, agent u-a.", notes[0])
        self.assertIn("Role judge, agent u-a.", notes[1])
        self.assertIn("Role not recorded, agent u-a.", notes[2])
        self.assertIn("The reserve is the per run cap; the unused part is released.", notes[0])


class DrainHoldTests(Case):
    def run_once(self, ready):
        d = self.make()
        proc = Fake(self, end=2460)
        sent = []
        d.spawn = lambda argv, env: proc
        with mock.patch.object(d, "fix_ready_count", lambda: ready), mock.patch.object(d, "over_cap", lambda: False), \
                mock.patch.object(d, "stuck", lambda watch: False), mock.patch.object(d, "_collect_research", lambda: None):
            d.once(2460, 1845)
        sent = [t for sig, t in proc.signals if sig == signal.SIGUSR1]
        return d, sent

    def test_a_ready_fix_try_keeps_the_lane_up_until_no_build_fits(self):  # E36-53
        d, sent = self.run_once(6)
        self.assertTrue(sent)
        self.assertGreaterEqual(sent[0], 2460 - driver.BUILD_MIN_S - 1)  # old code: 1845
        self.assertEqual(len([line for line in self.out if line.startswith("Loop: slice end held: 6 fix try(s) ready")]), 1, self.out)

    def test_no_fix_try_ready_ends_at_the_drain_time_as_before(self):
        d, sent = self.run_once(0)
        self.assertTrue(sent)
        self.assertLessEqual(sent[0], 1846)
        self.assertEqual([line for line in self.out if "slice end held" in line], [])

    def test_fix_ready_count_counts_failed_tasks_with_a_try_left(self):
        d = self.make()
        tasks = {("G-1", "T"): "failed", ("G-2", "T"): "stopped", ("G-3", "T"): "failed", ("G-4", "T"): "merged"}
        tries = {"G-1": 0, "G-2": goalfix.MAX_TRIES, "G-3": None}
        state = rootstate.RootState(False, 0, (), tasks, (), {})
        with mock.patch.object(rootstate, "read", lambda r, day: state), mock.patch.object(gapfeed, "failed_tries", lambda r, g, t: tries[g]):
            self.assertEqual(d.fix_ready_count(), 2)


class OwnerCauseTests(Case):
    def test_the_flow_steps_are_followed_by_each_cause_with_who_answers(self):  # E36-19
        d = self.make()
        tasks = {("G", f"T-{n}"): "needs owner" for n in range(4)}
        tasks[("G", "T-9")] = "merged"
        reasons = {("G", "T-0"): "fix_cap", ("G", "T-1"): "fix_cap", ("G", "T-2"): "config", ("G", "T-3"): "stale"}
        state = rootstate.RootState(False, 0, (), tasks, (), task_reasons=reasons)
        with mock.patch.object(rootstate, "read", lambda r, day: state), mock.patch.object(gapfeed, "failed_tries", lambda r, g, t: 0):
            d.flow_counts()
        got = [line for line in self.out if "Needs owner by cause, 4 task(s)" in line]
        self.assertEqual(len(got), 1, self.out)
        self.assertIn("fix_cap 2 (the panel takes it as a gap row for a fresh builder)", got[0])
        self.assertIn("config 1 (", got[0])
        self.assertIn("stale 1 (the loop queues the task again when the root is current)", got[0])

    def test_every_reason_word_has_a_reader(self):
        """Q-1457: drive each `needs owner` reason word through the flow count and read the line the owner would see (not a mapping check)."""
        from umwayi import goalpacket
        kept = {"ask", "config"}  # a named action (money, keys, publish, push to main) or a sign in stays with the user: the line says so
        for word in goalpacket.REASONS["needs owner"]:
            with self.subTest(word=word):
                self.out.clear()
                d = self.make()
                state = rootstate.RootState(False, 0, (), {("G", "T-0"): "needs owner"}, (), task_reasons={("G", "T-0"): word})
                with mock.patch.object(rootstate, "read", lambda r, day: state), mock.patch.object(gapfeed, "failed_tries", lambda r, g, t: 0):
                    d.flow_counts()
                got = [line for line in self.out if "Needs owner by cause, 1 task(s)" in line]
                self.assertEqual(len(got), 1, self.out)
                self.assertNotIn("no reader names this cause", got[0])
                self.assertIn(f"{word} 1 ({driver.Driver.OWNER_WHO[word]})", got[0])
                self.assertEqual("stays with the user" in driver.Driver.OWNER_WHO[word] or "a named action" in driver.Driver.OWNER_WHO[word],
                                 word in kept, driver.Driver.OWNER_WHO[word])
        self.out.clear()
        d = self.make()
        state = rootstate.RootState(False, 0, (), {("G", "T-0"): "needs owner"}, (), task_reasons={("G", "T-0"): "made_up_word"})
        with mock.patch.object(rootstate, "read", lambda r, day: state), mock.patch.object(gapfeed, "failed_tries", lambda r, g, t: 0):
            d.flow_counts()
        self.assertTrue([line for line in self.out if "made_up_word 1 (no reader names this cause; it is a gap)" in line], self.out)


if __name__ == "__main__":
    unittest.main()
