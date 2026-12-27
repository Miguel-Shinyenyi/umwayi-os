"""G-0705e: the slice end lines of the driver. Fake clock, fake ledger, a real logbook in a scratch folder: no network, no helper.
Q-1450  `Top 3 cost:` names the three largest runs of the slice with task, run, role, helper, UU, seconds and cause (guide G-0400 ask 1);
Q-1459  `Votes: N judge runs for M asks in V votes.` (guide G-0401 ask 8);
Q-1452  a fast failure keeps its tag and its raw reading beside the cut figure in one settle entry (guide G-0400 ask 3);
Q-1410  the open worst case line no longer says that a panel yes gives the counted fix tries again;
Q-1442  one `Lane NAME busy S s of T s` line per loop (E36-20);
Q-1460  the applied amendments are printed through `amend.applied_lines` when it exists."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import driver, judgelog, rootstate
from tests import test_deploy_driver as base
from tests.goal import fakeroot
from tests.test_g0702f_driver_budget import Case
from umwayi import amend, budget, goalstate as gs, logbook, units

END_A = ("2026-12-26T07:46:44Z [self] Loop: goal G-M0118 task T-01 run ended after 486 s: failed (builder). "
         "Spent 700 UU: builder aaaaaaaaaaaaaaaa 600 UU, tester bbbbbbbbbbbbbbbb 100 UU. (loop build-3) [UU slice 700, day 9000]")
END_B = ("2026-12-26T07:51:02Z [self] Loop: goal G-M0116 task T-01 run ended after 223 s: waits for the panel (unclear). "
         "Spent 12 UU: builder cccccccccccccccc 12 UU. (loop build-2)")
END_C = ("2026-12-26T07:52:02Z [self] Loop: fix try 2 of goal G-M0083 task T-01 ended after 168 s. "
         "Spent 110 UU: builder dddddddddddddddd 10 UU, builder eeeeeeeeeeeeeeee 100 UU. (loop build-2) [UU slice 1210, day 16965]")
END_D = "2026-12-26T07:53:02Z [self] Loop: goal G-M0090 task T-01 run ended after 40 s: failed (outcome). (loop build-1)"


def ledger():
    led = budget.Ledger()
    for run, agent in (("a" * 16, "u-opencode-build"), ("b" * 16, "u-codex"), ("c" * 16, "u-vibe-build"), ("e" * 16, "u-codex-build")):
        led.reserves[run] = budget.Reserve(run, agent, "opencode", 600 * units.MICROS_PER_UU, "2026-12-26")
    return led


class RunRowsTests(unittest.TestCase):
    def test_a_run_end_line_gives_one_row_for_each_run_with_the_task_and_the_cause(self):
        rows = budget.run_rows(END_A)
        self.assertEqual([(r["task"], r["run"], r["role"], r["seconds"], r["uu"], r["cause"]) for r in rows],
                         [("G-M0118 T-01", "a" * 16, "builder", 486, 600, "failed (builder)"),
                          ("G-M0118 T-01", "b" * 16, "tester", 486, 100, "failed (builder)")])

    def test_a_fix_try_line_gives_its_rows_and_a_line_with_no_spend_gives_none(self):
        self.assertEqual([(r["run"], r["cause"], r["uu"]) for r in budget.run_rows(END_C)], [("d" * 16, "fix try 2", 10), ("e" * 16, "fix try 2", 100)])
        self.assertEqual(budget.run_rows(END_D), [])
        self.assertEqual(budget.run_rows("Loop: goal started"), [])

    def test_the_top_three_are_sorted_by_uu_and_name_the_helper_from_the_ledger(self):
        rows = [r for line in (END_A, END_B, END_C) for r in budget.run_rows(line)]
        top = budget.top_costs(rows, 3)
        self.assertEqual([r["uu"] for r in top], [600, 100, 100])
        led = ledger()  # G-0713d (E39-40): only a settled run is ranked, by its settled UU; the rest is a reserve row apart
        for run, agent, uu in (("a" * 16, "u-opencode-build", 580), ("e" * 16, "u-codex-build", 90)):
            led.settles[run] = budget.Settle(run, agent, "opencode", "measured", uu * units.MICROS_PER_UU, (), (0, 0, 0, 0), 1, 0)
        line = budget.top_line(rows, led)
        self.assertEqual(line, "Top 2 cost (settled, measured first, then declared): G-M0118 T-01 run aaaaaaaaaaaaaaaa builder u-opencode-build 580 UU measured, settled in 486 s (failed (builder)); "
                               "G-M0083 T-01 run eeeeeeeeeeeeeeee builder u-codex-build 90 UU measured, settled in 168 s (fix try 2). "
                               "Reserve rows apart (not settled, a held reserve and not a cost): 3 run(s), 122 UU reserved.")
        self.assertEqual(budget.top_line([], ledger()), "")


class SliceEndTests(Case):
    def feed(self, d, *lines):
        for line in lines:
            d.note_line(line)

    def test_the_top_three_cost_is_a_line_of_its_own_after_the_spend_line(self):  # Q-1450; G-0715k (E41-48): no longer the tail of `Slice spent`
        d = self.make()
        d._ids_before = frozenset()
        self.feed(d, END_A, END_B, END_C, END_D)
        state = rootstate.RootState(False, 0, (), {}, (), {})
        with mock.patch.object(budget, "read_ledger", lambda root: ledger()), mock.patch.object(rootstate, "read", lambda r, day: state):
            line = d.spent_line(600)
            top = d.top_cost_line()
        self.assertIn("Slice spent: 4 runs", line)
        self.assertNotIn("Top cost", line)
        self.assertEqual(top, "Top cost: no run of this slice is settled yet. Reserve rows apart (not settled, a held reserve and not a cost): 4 run(s), 2400 UU reserved.")

    def test_votes_are_counted_from_the_lines_the_driver_prints_and_the_judge_runs_from_the_slice(self):  # Q-1459
        d = self.make()
        with mock.patch.object(judgelog, "COUNTS", {"runs": 5, "slow_start": 0, "timeout": 0}):
            d.note_vote("Panel vote of goal G-M0001: u-codex accept (ok), u-vibe accept (ok); 2 asks.")
            d.note_vote("Panel vote of queue decision Q-1: u-codex accept (ok), u-vibe silent; 3 asks (one judge asked again).")
            d.note_vote("Panel judge u-codex: answered with a verdict (accept, ok).")
            lines = d.slice_end_lines()
        self.assertEqual(lines[0], "Votes: 5 judge runs for 5 asks in 2 votes.")

    def test_the_vote_lines_of_the_run_are_counted_once_through_the_printer(self):  # Q-1459: the review lane's lines come through `_read`, the panel's through `out`
        d = self.make()
        d._out_noted = False
        d.p = base.dataclasses.replace(d.p, enabled=False)
        d.run()  # not enabled: it prints one line and ends, after it set up the counting printer
        d.out("Panel vote of goal G-M0002: u-codex accept (ok), u-vibe accept (ok); 2 asks.")
        self.assertEqual((d.vote_asks, d.vote_count), (2, 1))

    def test_the_repairs_of_the_slice_are_counted_from_the_logbook_lines(self):  # G-0711e (guide G-0403 ask 1)
        d = self.make()
        d._repairs_before = d._repairs_now()
        self.assertFalse(any(x.startswith("Repairs:") for x in d.slice_end_lines()))
        for pos in (2, 5):
            logbook.append(d.root, gs.repair_entry(fakeroot.today(), "G-M0001", "T-01", pos, 1))
        self.assertIn("Repairs: 2 (a task file ahead of the logbook; the logbook won).", d.slice_end_lines())
        d._repairs_before = d._repairs_now()  # the next slice counts from here
        self.assertFalse(any(x.startswith("Repairs:") for x in d.slice_end_lines()))

    def test_each_lane_says_its_busy_seconds_of_the_loop_time(self):  # Q-1442 item 3, E36-20
        d = self.make()
        self.feed(d, END_A, END_B, END_C, END_D)
        d._loop_total = 1000
        with mock.patch.object(type(d), "lane_names", lambda self: ["build-1", "build-2", "build-3", "plan-1"]):
            lines = d.slice_end_lines()
        self.assertIn("Lane build-1 busy 40 s of 1000 s (4 percent).", lines)
        self.assertIn("Lane build-2 busy 391 s of 1000 s (39 percent).", lines)  # 223 + 168
        self.assertIn("Lane build-3 busy 486 s of 1000 s (48 percent).", lines)
        self.assertIn("Lane plan-1 busy 0 s of 1000 s (0 percent).", lines)

    def test_the_lane_names_follow_the_projects_loops(self):
        d = self.make()
        d.p = base.dataclasses.replace(d.p, loops=2, lanes=True)
        self.assertEqual(d.lane_names(), ["build-1", "build-2", "plan-1"])
        d.p = base.dataclasses.replace(d.p, loops=2, lanes=False)
        self.assertEqual(d.lane_names(), ["loop-1", "loop-2"])

    def test_the_applied_amendments_are_printed_when_the_function_exists_and_nothing_when_it_does_not(self):  # Q-1460
        d = self.make()
        real = "Amendment A-0001 applied: rule X: some text Backup: .umwayi/amend/b. Revert: python3 -m umwayi --root ROOT amend repeal A-0001"  # the shape of hub/g0705d umwayi/amend.py:1364
        with mock.patch.object(amend, "applied_lines", lambda root: [real], create=True):
            lines = d.slice_end_lines()
        self.assertIn(real, lines)
        with mock.patch.object(amend, "applied_lines", lambda root: [], create=True):
            self.assertTrue(any(x.startswith(driver.LINE_APPLIED_NONE + " (voted 0") for x in d.slice_end_lines()))  # G-0714e: the line says why
        self.assertTrue(any(x.startswith(driver.LINE_APPLIED_NONE + " (voted 0") for x in d.slice_end_lines()))  # G-0714e: the line says why  # the real function on a root with no amendments
        with mock.patch.object(amend, "applied_lines", side_effect=RuntimeError("boom")):  # a failing function prints nothing and never raises
            lines = d.slice_end_lines()
        self.assertFalse(any(x.startswith(driver.LINE_APPLIED_NONE) for x in lines))
        self.assertTrue(all(not line.startswith("Amendment ") for line in lines))


class FastFailureKeepsTheRawReadingTests(unittest.TestCase):
    """Q-1452: one settle entry holds the tag and the cut figure (Added) and the raw reading (Checked)."""
    FILE = ("version: 1\nplatforms:\n  codex:\n    reading: runs\n    run_micros:\n      value: 1000000\n      date: 2026-12-01\n      source: owner\n"
            "limits:\n  per_run: 100\n  failed_fast_share: 0.1\n")

    def units(self):
        u, problems = units.check_text(self.FILE, "2026-12-24")
        self.assertFalse(problems)
        return u

    def test_an_unknown_reading_cut_for_a_fast_failure_keeps_its_tag_and_the_raw_figure(self):
        u = self.units()
        raw = units.Reading(units.UNKNOWN, 1000000, "no report arrived")
        cut = units.fast_failure(u, raw, None, 1, 3)
        self.assertEqual((cut.tag, cut.micros), (units.UNKNOWN, 100000))
        self.assertEqual(budget.raw_reading(cut.why), 1000000)
        note = budget.settle_note("r" * 16, 6000000, cut)
        self.assertIn("unknown 10 UU (100000 micros)", note)
        self.assertIn("Fast failure cut: raw 100 UU (1000000 micros) to 10 UU, tagged unknown.", note)

    def test_a_reading_that_was_not_cut_has_no_raw_text(self):
        plain = units.Reading(units.DECLARED, 1000000, "declared")
        self.assertIsNone(budget.raw_reading(plain.why))
        self.assertNotIn("Fast failure cut", budget.settle_note("r" * 16, 6000000, plain))

    def test_the_real_logbook_entry_of_the_settle_holds_tag_cut_and_raw_and_the_slice_line_shows_them(self):
        u = self.units()
        cut = units.fast_failure(u, units.Reading(units.UNKNOWN, 1000000, "no report arrived"), None, 1, 3)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = "f" * 16
            logbook.append(root, budget.entry("2026-12-26", budget.reserve_text(run, "u-codex", "codex", 6000000), "limits fit", budget.SETTLE_NOT_DONE))
            logbook.append(root, budget.entry("2026-12-26", budget.settle_text(run, "u-codex", "codex", 6000000, cut, None),
                                              budget.settle_checked(u, cut, None), budget.SETTLE_NOT_DONE))
            led = budget.read_ledger(root)
            self.assertEqual((led.settles[run].tag, led.settles[run].micros, led.settles[run].released), ("unknown", 100000, 5900000))
            cuts = budget.fast_failure_cuts(logbook.read_checked(root))
            self.assertEqual(cuts, [(run, "unknown", 1000000, 100000)])
            self.assertEqual(budget.fast_failure_cuts(logbook.read_checked(root), frozenset({run})), [])


class WorstCaseWordingTests(Case):
    def test_the_open_line_does_not_say_that_a_yes_starts_the_fix_tries_again(self):  # Q-1410
        text = base.GateTests.budget_line(self, "open")[0]
        self.assertNotIn("starts them again", text)
        self.assertNotIn("free fix tries", text)
        self.assertIn("does not give counted fix tries again", text)
        self.assertIn("fix_cap", text)


if __name__ == "__main__":
    unittest.main()
