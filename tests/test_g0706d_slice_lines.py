"""G-0706d (lane L4): the slice end and judge lines. Fake clock, fake ledger, scratch folders: no network, no helper.
NEW-A-04, NEW-C-04  `Slice spent:` says `merged this slice N, total M`, not the running total alone;
Q-1460 caller       the slice end lines call `amend.applied_lines` through a plain import, and a real applied amendment shows;
the two formats     `Lane NAME busy` and `Loop: slice end held:` have one shape in the driver and in the loop;
E37-20              a task the panel said blocked is not said again in the loop's numbered list;
E37-24              the role is on the reserve entry, so the Budget line names it;
Q-1441, Q-1487      the container prints the seconds of the session store save, the sign in refresh and the snapshot;
E37-11, E36-34      the logbook busy refusal names the holder step and the judge line prints it;
NEW-C-08            the project scan makes no rows while the gap table is full."""
from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import container, driver, judgelog, rootstate, shadow
from tests import test_deploy_container as cbase
from tests import test_g0705d_never_shapes as shapes
from tests.test_g0702f_driver_budget import Case
from umwayi import amend, budget, gapfeed, goalloop, logbook, scan, units
from umwayi.errors import UmwayiError


class MergedThisSlice(Case):
    def ledger(self):
        led = budget.Ledger()
        led.reserves["r0"] = budget.Reserve("r0", "u-a", "opencode", 600 * units.MICROS_PER_UU, "2026-12-26")
        return led

    def line(self, before, tasks):
        d = self.make()
        d._ids_before, d._merged_before = frozenset(), frozenset(before)
        state = rootstate.RootState(False, 0, (), tasks, (), {})
        with mock.patch.object(budget, "read_ledger", lambda root: self.ledger()), mock.patch.object(rootstate, "read", lambda r, day: state):
            return d.spent_line(600)

    def test_a_slice_with_no_new_merge_says_zero_beside_the_running_total(self):  # e2e37 783: "merged 9" in a slice with 0 merges
        tasks = {("G", f"T-{n}"): "merged" for n in range(9)}
        line = self.line(set(tasks), tasks)
        self.assertIn("merged this slice 0, total 9, in review 0", line)

    def test_only_the_tasks_merged_since_the_slice_start_count(self):
        tasks = {("G", "T-1"): "merged", ("G", "T-2"): "merged", ("G", "T-3"): "in review"}
        line = self.line({("G", "T-1")}, tasks)
        self.assertIn("merged this slice 1, total 2, in review 1", line)

    def test_the_driver_reads_the_merged_tasks_at_the_slice_start(self):
        d = self.make()
        state = rootstate.RootState(False, 0, (), {("G", "T-1"): "merged", ("G", "T-2"): "failed"}, (), {})
        with mock.patch.object(rootstate, "read", lambda r, day: state):
            self.assertEqual(d.merged_keys(), frozenset({("G", "T-1")}))
        with mock.patch.object(rootstate, "read", side_effect=OSError):
            self.assertEqual(d.merged_keys(), frozenset())


class AppliedAmendmentOnTheSliceEnd(shapes.Planted, Case):
    def setUp(self):
        shapes.Planted.setUp(self)
        Case.setUp(self)

    def test_a_real_applied_amendment_is_on_the_slice_end_lines_through_a_plain_import(self):  # Q-1460: the caller of amend.applied_lines
        self.assertIs(driver.amend, amend)  # a module level import, not a getattr in the function
        self.repeat(shapes.action("shell", command="ls"))
        self.repeat(shapes.action("shell", command="ls"))
        self.lane()
        d = self.make()
        d.root = self.root
        lines = d.slice_end_lines()
        applied = [x for x in lines if x.startswith("Amendment A-0001 applied: rule auto-yes-opencode-ls")]
        self.assertEqual(len(applied), 1, lines)
        self.assertIn("Revert: python3 -m umwayi --root", applied[0])
        self.assertFalse(any(x.startswith(driver.LINE_APPLIED_NONE) for x in lines))

    def test_no_amendment_says_none(self):
        d = self.make()
        d.root = self.root
        self.assertTrue(any(x.startswith(driver.LINE_APPLIED_NONE + " (voted 0") for x in d.slice_end_lines()))  # G-0714e: the line says why


class OneShapePerLine(Case):
    LANE = re.compile(r"Lane [a-z]+-[0-9] busy [0-9]+ s of [0-9]+ s \([0-9]+ percent\)\.")

    def test_the_loop_and_the_driver_say_the_lane_busy_line_in_one_shape(self):
        said = []
        ctx = SimpleNamespace(say=lambda *a: said.extend(a), root=Path("."), now=0)
        st = goalloop._State()
        with mock.patch.dict(os.environ, {goalloop.LOOP_ENV: "build-2"}), mock.patch.object(goalloop, "_BUSY", [40]), \
                mock.patch.object(goalloop, "_BEGUN", [None, goalloop._mono() - 100]), mock.patch.object(goalloop, "lane", return_value=goalloop.BUILD_LANE), \
                mock.patch.object(st, "note_once", lambda c, key, line: said.append(line)):
            goalloop._lane_busy_line(ctx, st)
        d = self.make()
        d.lane_busy["build-2"], d._loop_total = 40, 100
        with mock.patch.object(type(d), "lane_names", lambda self: ["build-2"]):
            ours = [x for x in d.slice_end_lines() if x.startswith("Lane ")]
        self.assertEqual(len(said), 1, said)
        self.assertRegex(said[0], self.LANE)
        self.assertEqual(ours, ["Lane build-2 busy 40 s of 100 s (40 percent)."])

    def test_the_two_slice_end_held_lines_share_their_first_words_and_their_shape(self):
        loop = goalloop.LINE_SLICE_END_HELD.format(n=2, left=300)
        drv = driver.Driver.LINE_DRAIN_HELD.format(n=2, left=300, when=420)
        for text in (loop, drv):
            self.assertTrue(text.startswith("Loop: slice end held: 2 fix try(s) ready, 300 s left; "), text)
        self.assertIn("(a build needs 420 s)", drv)


class BlockedSaidOnce(unittest.TestCase):
    def test_a_task_the_panel_said_blocked_is_not_listed_again(self):  # E37-20: 594 and 620 to 622
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertFalse(gapfeed.said_blocked(root, "G-M0101", "T-01"))
            gapfeed.said_change(root, "blocked G-M0101 T-01", "held by none")
            self.assertTrue(gapfeed.said_blocked(root, "G-M0101", "T-01"))
            self.assertFalse(gapfeed.said_blocked(root, "G-M0089", "T-01"))
            ctx = SimpleNamespace(root=root)
            task = {"dropped": False, "state": "needs owner", "reason": "fix_cap"}
            with mock.patch.object(goalloop.gs, "list_goals", lambda r: ["G-M0089", "G-M0101"]), \
                    mock.patch.object(goalloop.gs, "read_goal", lambda r, g: {"stopped": False, "approved": True}), \
                    mock.patch.object(goalloop.gs, "list_tasks", lambda r, g: ["T-01"]), \
                    mock.patch.object(goalloop.gs, "read_task", lambda r, g, t: task), \
                    mock.patch.object(goalloop.gl, "handled_gap", lambda *a: None), \
                    mock.patch.object(goalloop.gl, "gap_blocked", lambda *a: True), \
                    mock.patch.object(goalloop.gl, "waiting_gap", lambda *a: "waits for a free gap row"):
                lines = goalloop.blocked_lines(ctx)
            self.assertEqual(lines, ["goal G-M0089 task T-01 (fix_cap): waits for a free gap row"])

    def test_a_record_that_cannot_be_read_says_not_blocked(self):
        self.assertFalse(gapfeed.said_blocked("/nonexistent-root-for-test", "G", "T"))


class RoleAtReserveTime(unittest.TestCase):
    def entry(self, checked):
        return logbook.Entry("2026-12-26", budget.SOURCE, "Reserved run " + "a" * 16 + " for agent u-guide (opencode): 6000000 micros (600 UU)", checked, "n")

    def test_the_role_word_is_written_and_read_back(self):
        self.assertEqual(budget.role_mark("panel"), "; role panel")
        self.assertEqual(budget.role_mark("Panel; x"), "")
        self.assertEqual(budget.role_mark(None), "")
        self.assertEqual(budget.role_of("rule r gave Yes; role panel; supervised run: " + "b" * 16), "panel")
        self.assertEqual(budget.role_of("rule r gave Yes"), "")

    def test_the_ledger_keeps_the_role_and_the_budget_line_names_it(self):  # e2e37 303 to 317: "Role not recorded, agent u-guide"
        settle = logbook.Entry("2026-12-26", budget.SOURCE, budget.settle_text("a" * 16, "u-guide", "opencode", 6000000, units.Reading(units.DECLARED, 1000000, ""), None), "c", "n")
        led = budget.parse_ledger([self.entry("limits fit; rule x gave Yes for budget_check; role panel"), settle])
        self.assertEqual(led.reserves["a" * 16].role, "panel")
        with mock.patch.object(budget, "_roles_of_runs", lambda: {}):  # the driver process knows no loop roles
            notes = budget.new_settle_notes(led, frozenset())
        self.assertEqual(len(notes), 1)
        self.assertIn("Role panel, agent u-guide.", notes[0])
        self.assertNotIn("not recorded", notes[0])

    def test_an_older_entry_without_a_role_still_reads_not_recorded(self):
        settle = logbook.Entry("2026-12-26", budget.SOURCE, budget.settle_text("a" * 16, "u-guide", "opencode", 6000000, units.Reading(units.DECLARED, 1000000, ""), None), "c", "n")
        led = budget.parse_ledger([self.entry("limits fit"), settle])
        with mock.patch.object(budget, "_roles_of_runs", lambda: {}):
            self.assertIn("Role not recorded, agent u-guide.", budget.new_settle_notes(led, frozenset())[0])

    def test_the_judge_and_seat_runs_carry_the_role_word_in_their_environment(self):
        seen = []

        def fake_run(argv, **kw):
            seen.append(kw["env"])
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(shadow.subprocess, "run", fake_run):
            shadow._proc("/r", "u-guide", "text")
            shadow.agent_run_code("/r", "u-guide", "text")
        self.assertEqual([e.get(budget.ROLE_ENV) for e in seen], ["panel", "seat"])


class ContainerTimings(cbase.Case):
    def test_a_slice_prints_the_seconds_of_its_three_steps_after_the_driver_ended(self):  # Q-1441 / Q-1487: 263 s of `other`
        r = self.slice()
        self.assertEqual(r["exit"], 0, self.out)
        found = [x for x in self.out if "container steps:" in x]
        self.assertEqual(len(found), 1, self.out)
        self.assertRegex(found[0], r"project toy: container steps: .*snapshot [0-9]+ s \([0-9]+ times?\)")
        self.assertLess(self.out.index(found[0]), len(self.out) - 1)  # before the closing `project toy (...): exit` line

    def test_timed_adds_the_seconds_and_the_count_even_when_the_step_fails(self):
        container.SLICE_TIMES.clear()
        ticks = iter([0.0, 2.4, 10.0, 13.0])
        with mock.patch.object(container.time, "monotonic", lambda: next(ticks)):
            self.assertEqual(container.timed("snapshot", lambda: "ok"), "ok")
            with self.assertRaises(ZeroDivisionError):
                container.timed("snapshot", lambda: 1 // 0)
        self.assertEqual(container.SLICE_TIMES["snapshot"], [5.4, 2])
        self.assertEqual(container.times_line("toy", container.SLICE_TIMES), "project toy: container steps: snapshot 5 s (2 times).")
        self.assertEqual(container.times_line("toy", {}), "project toy: container steps: none ran.")


class LogbookHolderStep(unittest.TestCase):
    def test_a_busy_refusal_names_the_step_of_the_holder(self):  # E37-11, E36-34
        with tempfile.TemporaryDirectory() as d, mock.patch.object(logbook, "LOCK_WAIT_SECONDS", 0):
            root = Path(d)
            with logbook._lock(root, "append_with"):
                with self.assertRaises(UmwayiError) as cm:
                    logbook.check_writable(root, "2026-12-26")
            self.assertRegex(str(cm.exception), r"another umwayi command \(PID [0-9]+, step append_with(?:, command [A-Za-z0-9_. -]{1,23})?\) holds the logbook lock")  # E38-36: the command word is optional (it is the process's own name)

    def test_a_lock_file_without_a_step_keeps_the_old_words(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".umwayi").mkdir()
            fd = os.open(Path(d) / ".umwayi" / "x.lock", os.O_RDWR | os.O_CREAT, 0o644)
            try:
                os.pwrite(fd, f"{4242:>10} {'unknown':>20}\n".encode("ascii"), 0)
                self.assertEqual(logbook._holder(fd), "PID 4242")
            finally:
                os.close(fd)

    def test_the_judge_line_prints_the_holder(self):
        said = []
        outcome = {"why": "ran", "exit": 2, "klass": "refused", "limit": False, "words": "logbook_busy", "holder": "PID 1329, step append_with"}
        jl = judgelog.JudgeLog(said.append, inner=lambda r, a, p, *x, **k: "")
        nonce = "0123456789abcdef"
        prompt = f"You are a judge. Subject: the plan of goal G-M0001.\nEnd with: UMWAYI-VERDICT {nonce} {{...}}\nNonce: {nonce}"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(shadow, "last_outcome", lambda: outcome):
            jl.run(d, "u-opencode", prompt)
        # G-0716s (E42-61): a busy end record is asked once more, so the fixed outcome meets the lock twice: ONE retry line (`asked once more`, no holder) and
        # ONE holder line (the second end). The old assertion counted every `logbook_busy` line (it was 1 before the retry existed).
        self.assertEqual(len([x for x in said if "logbook_busy" in x and "asked once more" in x]), 1, said)
        line = [x for x in said if "logbook_busy" in x and "asked once more" not in x]
        self.assertEqual(len(line), 1, said)
        self.assertIn("held by PID 1329, step append_with (no fault of the judge", line[0])

    def test_the_holder_is_read_from_the_refusal_text(self):
        text = ("Agent u-opencode exited with code 0, but the end could not be logged (exit 2).\nThe logbook could not be written (logbook: another "
                "umwayi command (PID 1329, step append_with) holds the logbook lock (.umwayi/logbook.lock) and is writing the logbook.\n")
        self.assertEqual(shadow.LOGBOOK_HOLDER.search(text).group(1), "PID 1329, step append_with")
        self.assertEqual(shadow.LOGBOOK_HOLDER.search("another umwayi command (PID 7) holds the logbook lock").group(1), "PID 7")


class ScanHeldWhileTheGapTableIsFull(unittest.TestCase):
    def test_a_full_table_holds_the_scan_and_says_so_once(self):  # NEW-C-08: 15 failed goals had no row while 5 scan rows were made
        said = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gapfeed, "is_full", lambda root: True), \
                mock.patch.object(scan, "run", side_effect=AssertionError("the scan must not run")):
            root, home = Path(d) / "root", Path(d) / "home"
            root.mkdir()
            self.assertFalse(scan.maybe_scan(root, home, "2026-12-26", out=said.append, is_idle=lambda r: True))
            self.assertFalse(scan.maybe_scan(root, home, "2026-12-26", out=said.append, is_idle=lambda r: True))
        self.assertEqual(len([x for x in said if x.startswith("Project scan held:")]), 1, said)

    def test_a_free_table_runs_the_scan(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(gapfeed, "is_full", lambda root: False), \
                mock.patch.object(scan, "run", return_value={"id": "S-1", "findings": [], "rows_added": []}) as run:
            root, home = Path(d) / "root", Path(d) / "home"
            root.mkdir()
            self.assertTrue(scan.maybe_scan(root, home, "2026-12-26", out=lambda x: None, is_idle=lambda r: True))
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
