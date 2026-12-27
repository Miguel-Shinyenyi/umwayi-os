"""G-0713d (e2e39 readers A and C): wrong or missing words in the log, each proven by a fixture that fails on the old code.
E39-43  shadow mode says `The panel decides next.`, not `It waits for the owner.`
E39-40  `Top 3 cost` ranks settled UU, keeps reserve rows apart and counts one try once
E39-45  the Bedrock proxy summary line shows the 413 refusals with the largest body
E39-12  the hand over line names the real cause of the swap
E39-18  one consistent boot state for a helper that is off (muse by the owner, kimi by default)
E39-20  a goal whose fix try runs on another lane is `halted after the running fix try`
E39-21  the task budget line says the figure is not a limit in open mode
E39-34  the report header of a goal that waits for a task the panel answers says so
Slice end  `Proof lines not printed this slice: ...` lists the counters that were checked and are 0."""
from __future__ import annotations

import types
import unittest
from unittest import mock

from deploy import bedrockproxy as bp
from deploy import container, driver, panelstep
from tests import test_muse_try_06 as t06
from tests.goal import test_goal_loop_all as ta
from tests import test_g0705e_slice_end as se
from umwayi import budget, goal as gl, goalloop, handover, panelbackup, taskuu, units


class ShadowWait(t06.Q0590PlanOwnerReasonTests):
    def test_the_refused_approval_in_shadow_mode_says_the_panel_decides_next(self):  # E39-43
        goal = self.planned()
        answers = {"j1": [t06.accept], "j2": [t06.accept]}
        with mock.patch.object(panelbackup, "shadow_on", return_value=True), mock.patch.object(panelstep, "shadow_backup", return_value=True):
            self.assertEqual(self.vote(goal, answers, auto=True, needed=0, approve=lambda *a, **k: False), "approve")
        self.assertIn("(approve_refused)", self.said[-1])
        self.assertIn("The panel decides next.", self.said[-1])
        self.assertNotIn("waits for the owner", self.said[-1])

    def test_the_same_refusal_outside_shadow_mode_still_waits_for_the_owner(self):
        goal = self.planned()
        answers = {"j1": [t06.accept], "j2": [t06.accept]}
        with mock.patch.object(panelbackup, "shadow_on", return_value=False):
            self.assertEqual(self.vote(goal, answers, auto=True, needed=0, approve=lambda *a, **k: False), "approve")
        self.assertIn("It waits for the owner.", self.said[-1])


for _name in dir(t06.Q0590PlanOwnerReasonTests):  # the inherited tests are not run again here
    if _name.startswith("test_") and _name not in ShadowWait.__dict__:
        setattr(ShadowWait, _name, None)


def _led(settled, held):
    led = budget.Ledger()
    for run in (*settled, *held):
        led.reserves[run] = budget.Reserve(run, f"u-{run[:3]}", "opencode", 600 * units.MICROS_PER_UU, "2026-12-26")
    for run, uu in settled.items():
        led.settles[run] = budget.Settle(run, f"u-{run[:3]}", "opencode", "measured", uu * units.MICROS_PER_UU, (), (0, 0, 0, 0), 1, 0)
    return led


def _row(task, run, seconds, uu, cause="fix try 2", role="builder"):
    return {"task": task, "run": run, "role": role, "seconds": seconds, "uu": uu, "cause": cause}


class TopCost(unittest.TestCase):
    def test_reserve_rows_are_not_ranked_and_a_settled_run_is_ranked_by_its_settled_uu(self):  # E39-40
        rows = [_row("G-M0137 T-01", "a" * 16, 174, 600), _row("G-M0142 T-01", "b" * 16, 130, 600), _row("G-M0143 T-01", "c" * 16, 503, 600, "failed (builder)")]
        line = budget.top_line(rows, _led({"c" * 16: 11}, ["a" * 16, "b" * 16]))
        self.assertEqual(line, "Top 1 cost (settled, measured first, then declared): G-M0143 T-01 run cccccccccccccccc builder u-ccc 11 UU measured, settled in 503 s (failed (builder)). "
                               "Reserve rows apart (not settled, a held reserve and not a cost): 2 run(s), 1200 UU reserved.")

    def test_one_try_with_two_run_ids_is_one_row(self):  # E39-40
        rows = [_row("G-M0137 T-01", "f" * 16, 174, 600), _row("G-M0137 T-01", "a" * 16, 174, 600)]
        line = budget.top_line(rows, _led({}, ["a" * 16]))
        self.assertEqual(line, "Top cost: no run of this slice is settled yet. Reserve rows apart (not settled, a held reserve and not a cost): 1 run(s), 600 UU reserved.")

    def test_nothing_counted_says_nothing(self):
        self.assertEqual(budget.top_line([], _led({}, [])), "")


class ProxySummary(unittest.TestCase):
    def test_the_summary_line_counts_the_413_refusals_and_the_largest_body(self):  # E39-45
        logs, t = [], [1766620800.0]
        p = bp.Proxy("AKIAZZZZZZZZZZZZZZZZ", "Z" * 40, "Q9" * 10, models=("m",), clock=lambda: t[0], log=logs.append, fold_s=300)
        p.call_done("tag", "m", "converse", 200)
        for size in (1106495, 7469405, 1107720):
            p.refused_body(413, size, 512000, "m")
        p.flush_summary()
        self.assertEqual(len([x for x in logs if "answered 200" in x]), 1, logs)
        summary = [x for x in logs if "answered 200" in x][0]
        self.assertTrue(summary.endswith("; 3 answered 413 (body over cap, largest body 7469405 bytes)"), summary)
        logs.clear()
        p.call_done("tag", "m", "converse", 200)
        p.flush_summary()
        self.assertNotIn("413", logs[0])  # the count starts again after a flush


class HandoverCause(unittest.TestCase):
    def test_each_cause_has_its_own_words(self):  # E39-12
        self.assertEqual(handover.cause_words(None), "reached its usage limit")
        self.assertEqual(handover.cause_words("not_started"), "did not start")
        self.assertEqual(handover.cause_words("sign_in"), "was refused (sign in)")
        self.assertEqual(handover.cause_words("log_fault"), "stopped on a log fault")
        self.assertEqual(handover.cause_words("odd"), "was swapped out (odd)")
        self.assertEqual(handover.LINE_SENT % ("a", handover.cause_words("not_started"), "b", 7),
                         "Hand over: a did not start; b gets the notes, the code map slice and the diff (7 bytes in all).")


class BootLines(unittest.TestCase):
    project = types.SimpleNamespace(id="self", home="/nonexistent")

    def test_a_helper_off_by_default_does_not_promise_a_probe(self):  # E39-18
        def run(*a, **k):
            raise AssertionError("a helper with no status command is not run")
        report = container.signin_report(self.project, {}, which=lambda n: "/bin/x" if n == "kimi" else None, run=run)
        text = " ".join(report["lines"])
        self.assertIn("helper kimi: installed, off by default (sign_in_unchecked: no status command, and it is not probed), so it sits out.", text)
        self.assertNotIn("probe below", text)

    def test_the_sign_in_check_of_a_switched_off_helper_is_one_line(self):  # E39-18
        out = []
        container.signin_lines(self.project, {}, {"muse": ["u-muse"]}, out.append)
        with mock.patch.dict("os.environ", {"UMWAYI_CLI_MUSE": "0"}):
            container.signin_lines(self.project, {}, {"muse": ["u-muse"]}, out.append)
        self.assertIn("project self: Sign-in check: muse switched off (not probed, not counted, no sign in is asked)", out)
        self.assertEqual(len([x for x in out if "muse" in x and "not known" in x]), 1, out)  # only the run with the switch on says not known

    def test_the_panel_sentence_does_not_name_a_platform_that_is_switched_off(self):  # E39-18
        line = container.panel_short_line("self", 2, 0, ("claude", "muse", "opencode"), {"muse": "off"})
        self.assertEqual(line, "project self: 2 of 2 panel platforms signed in: the panel needs one helper each of claude and opencode. "
                               "It goes on with the platforms that are signed in; a platform that is not signed in sits out its seats.")
        self.assertIn("sitting out: muse (not_known)", container.panel_short_line("self", 1, 0, ("claude", "muse"), {"muse": "not_known"}))


class HaltedAfterFixTry(ta.AllCase):
    def test_a_goal_whose_fix_try_runs_on_another_lane_is_halted_after_that_try(self):  # E39-20
        goal = self.g_ready(2)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "failed", "outcome")
        with goalloop._fix_claim(self.root, goal, "T-01") as free:  # another lane holds the claim of the fix try
            self.assertTrue(free)
            self.loop_all()
        lines = [x for x in self.out if "is halted" in x]
        self.assertEqual(len(lines), 1, self.out)
        self.assertIn(f"Goal {goal} is halted after the running fix try; no later task of it starts before that try ends", lines[0])
        self.assertNotIn("Nothing more of goal", lines[0])


class OpenBudget(unittest.TestCase):
    def test_open_mode_says_the_figure_is_not_a_limit_in_the_same_line(self):  # E39-21
        shut = taskuu.log_line("G-M0143", "T-01", 149, 0, "1-3", 120, [149])
        line = taskuu.log_line("G-M0143", "T-01", 149, 0, "1-3", 120, [149], True)
        self.assertEqual(line, shut + " In open mode this budget is not a limit: a run is capped by the per run cap only.")
        self.assertNotIn("open mode", shut)


class ReportState(ta.AllCase):
    def test_a_goal_that_waits_for_a_task_the_panel_answers_says_answered(self):  # E39-34
        goal = self.g_ready(1)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "needs owner", "ask")
        ctx = gl.make_ctx(self.root, out=lambda s: None)
        with mock.patch.object(gl, "_shadow_run", return_value=True):
            self.assertEqual(gl._state_word(ctx, goal), "waiting (answered by the panel, nothing is asked of you)")
        with mock.patch.object(gl, "_shadow_run", return_value=False):
            self.assertEqual(gl._state_word(ctx, goal), "waiting")


class SliceEndZero(se.SliceEndTests):
    def test_the_counters_that_are_zero_are_named_in_one_line(self):  # slice end
        d = self.make()
        d._repairs_before = d._repairs_now()
        lines = d.slice_end_lines()
        self.assertIn("Proof lines not printed this slice: Same platform votes, Repairs, Open questions. Checked and zero.", lines)

    def test_a_counter_above_zero_is_printed_and_left_out_of_the_zero_line(self):
        d = self.make()
        d._repairs_before = d._repairs_now()
        d.same_platform_votes = 2
        lines = d.slice_end_lines()
        self.assertIn("Same platform votes: 2 (both judges had to say yes).", lines)
        self.assertIn("Proof lines not printed this slice: Repairs, Open questions. Checked and zero.", lines)


for _name in dir(se.SliceEndTests):
    if _name.startswith("test_") and _name not in SliceEndZero.__dict__:
        setattr(SliceEndZero, _name, None)


if __name__ == "__main__":
    unittest.main()
