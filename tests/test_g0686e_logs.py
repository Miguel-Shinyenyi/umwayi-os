"""G-0686e: the log lines of e2e34 that were repeated, untimed, untagged, contradicting, cut off or told a person to act in shadow mode."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import boot, driver, sessionstore
from umwayi import goal as gl, goalcost, goalloop, goalrun, goalstate, logline, saidmemo


class LineForm(unittest.TestCase):
    def test_one_tag_form_and_a_time(self):  # R1-07, R3-15, R2-30
        at = "2026-12-25T23:00:00Z"
        self.assertEqual(logline.tagged("project self: helper x: ok", "self", 0), "1970-01-01T00:00:00Z [self] helper x: ok")
        self.assertEqual(logline.tagged("Project self: the panel has something to do", "self", 0), "1970-01-01T00:00:00Z [self] the panel has something to do")
        self.assertEqual(logline.tagged(f"{at} [self] Loop: x", "self"), f"{at} [self] Loop: x")
        self.assertEqual(logline.tagged(f"{at} Session: u-codex resumed", "self"), f"{at} [self] Session: u-codex resumed")
        self.assertEqual(logline.tagged("Gap not queued for goal G", "self", 0), "1970-01-01T00:00:00Z [self] Gap not queued for goal G")

    def test_proxy_line_gets_the_time_first(self):  # R3-15
        got = logline.tagged("Bedrock proxy: 2026-12-25 23:43:33 49 call(s) answered 200", "self")
        self.assertEqual(got, "2026-12-25T23:43:33Z [self] Bedrock proxy: 49 call(s) answered 200")

    def test_cut_at_a_word(self):  # R1-28
        text = "Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 135h42m22s."
        got = logline.cut_words(text, 60)
        self.assertLessEqual(len(got), 60)
        self.assertTrue(got.endswith("..."))
        self.assertNotIn("Reset", got[-8:])
        self.assertEqual(logline.cut_words("short", 60), "short")

    def test_a_slash_stays_in_the_last_line(self):  # R1-28
        got = goalstate.last_line_words(["I read umwayi/codemap.py and tests/test_q0627_overwrite.py"], 200, slash=True)
        self.assertIn("umwayi/codemap.py", got)
        self.assertNotIn("/", goalstate.last_line_words(["I read umwayi/codemap.py"]))  # the stored refusal word stays slash free

    def test_driver_default_printer_tags_every_line(self):  # R1-07
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            driver._tagged_print("self")("project self: hello")
        self.assertRegex(buf.getvalue(), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ \[self\] hello\n$")

    def test_old_backup_is_counted_not_named(self):  # R1-10
        d = driver.Driver.__new__(driver.Driver)
        d._slice_from = 2000000000
        self.assertTrue(d._backup_is_old("20261225-194836-d56548c8"))
        d._slice_from = 1
        self.assertFalse(d._backup_is_old("20261225-194836-d56548c8"))


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".umwayi" / "goals").mkdir(parents=True)
        self.addCleanup(self.tmp.cleanup)

    def test_same_line_is_left_out_then_counted(self):  # R2-22, R3-14
        self.assertEqual(saidmemo.gate(self.root, "k", "Order: a", 100, run="r"), "Order: a")
        for i in range(3):
            self.assertIsNone(saidmemo.gate(self.root, "k", "Order: a", 101 + i, run="r"))
        again = saidmemo.gate(self.root, "k", "Order: a", 100 + saidmemo.REPEAT_AFTER_S + 5, run="r")
        self.assertIn("left out 3 times", again)
        self.assertEqual(saidmemo.gate(self.root, "k", "Order: b", 110, run="r"), "Order: b")

    def test_a_plain_run_keeps_every_line(self):
        env = {}
        self.assertEqual(saidmemo.once(self.root, "k", "x", 1, environ=env), "x")
        self.assertEqual(saidmemo.once(self.root, "k", "x", 2, environ=env), "x")
        env = {"UMWAYI_SLICE_ID": "s1"}
        self.assertEqual(saidmemo.once(self.root, "k", "x", 3, environ=env), "x")
        self.assertIsNone(saidmemo.once(self.root, "k", "x", 4, environ=env))

    def test_goal_budget_line_is_said_once(self):  # R2-12, R3-08, R1-14
        said = []
        run = SimpleNamespace(root=self.root, goal="G-1", task="T-01", say=said.append, locked=contextlib.nullcontext,
                              env=SimpleNamespace(now=lambda: 50, environ={"UMWAYI_SLICE_ID": "s2"}, when=lambda: "d"))
        with mock.patch.object(goalrun.logbook, "append"):
            for _ in range(4):
                goalrun._say_open_pass(run, "Goal G-1 task T-01", "goal", 0, 140, 600)
        self.assertEqual(len(said), 1)
        self.assertIn("goal budget is spent", said[0])

    def test_settle_note_of_a_run_is_said_once(self):  # R2-13
        note = "Budget: run abc reserved 600 UU, declared 10 UU (100000 micros), released 590 UU (5900000 micros)."
        env = {"UMWAYI_SLICE_ID": "s3"}
        with mock.patch.object(goalloop.budget, "read_ledger", lambda r: None), mock.patch.object(goalloop.budget, "new_settle_notes", lambda led, b: [note]):
            self.assertEqual(goalloop.settle_notes(self.root, set(), env), [note])
            self.assertEqual(goalloop.settle_notes(self.root, set(), env), [])

    def test_order_line_once_for_a_pair(self):  # R2-22
        ctx = SimpleNamespace(root=self.root, now=10)
        with mock.patch.dict(os.environ, {"UMWAYI_SLICE_ID": "s4"}):
            self.assertIsNotNone(gl._said_once(ctx, "order:G-1", "Order: goal G-1 waits"))
            self.assertIsNone(gl._said_once(ctx, "order:G-1", "Order: goal G-1 waits"))

    def test_report_block_once_in_shadow(self):  # R2-32
        said = []
        ctx = SimpleNamespace(root=self.root, now=10, say=said.append)
        lines = ["# Report of goal G-1", "State: waiting.", "more"]
        with mock.patch.dict(os.environ, {"UMWAYI_SLICE_ID": "s5"}), mock.patch.object(gl, "report_lines", lambda c, g: lines):
            gl._print_report(ctx, "G-1", write=False, short=True)
            gl._print_report(ctx, "G-1", write=False, short=True)
        self.assertEqual(len(said), 3)


class Words(unittest.TestCase):
    def test_over_flag_only_over_the_cap_in_open_mode(self):  # R3-08
        rows = [("G-1", "T-01", 440, 120), ("G-2", "T-01", 900, 420)]
        with mock.patch.object(goalcost, "entries", lambda r, d: rows), mock.patch.object(goalcost, "_open_mode", lambda r, d: True), \
                mock.patch.object(goalcost, "_per_run", lambda r, d: 600):
            line = goalcost.cost_line("r", "d")
        self.assertIn("G-1 T-01 440 of 120 UU,", line)
        self.assertIn("G-2 T-01 900 of 420 UU (over)", line)

    def test_pending_allowance_says_nothing_of_an_earlier_one(self):  # R2-10, R2-11
        t = {"packet": {"budget_uu": 420}, "spent_uu": 420, gl.gs.ALLOWANCE_UU_KEY: 120}
        old = "\n".join(gl.rerun_lines(t))
        new = "\n".join(gl.rerun_lines(t, True))
        self.assertIn("added once", old)
        self.assertIn("stops at once", old)
        self.assertNotIn("added once", new)
        self.assertNotIn("stops at once", new)

    def test_boot_advice_names_no_command_in_shadow(self):  # R1-11, R1-12
        seen = ("goal G-M0065 (approved)", "G-M0065", ("ask", "T-01"))
        self.assertIn("goal stop", boot.skip_play_line(seen))
        text = boot.skip_play_line(seen, shadow=True)
        for word in ("goal stop", "goal answer", "from you", "owner"):
            self.assertNotIn(word, text)

    def test_summary_words_in_shadow(self):  # R1-11
        rows = [("G-1", {"needs owner": 1}, None)]
        self.assertIn("1 need the owner", goalloop.summary_line("m", rows, {}))
        self.assertIn("1 wait for the panel", goalloop.summary_line("m", rows, {}, shadow=True))

    def test_slice_end_names_the_gap_holders(self):  # R3-19
        text = goalloop.slice_end_text(0, 100, 0, 3, holders="Q-1, Q-2")
        self.assertIn("3 wait for gap rows (held by Q-1, Q-2)", text)


class SessionNoise(unittest.TestCase):
    def test_names_once_one_line_and_big_unit(self):  # R3-16
        with tempfile.TemporaryDirectory() as t:
            home, store = Path(t) / "home", Path(t) / "store"
            old = sessionstore.PASS_CAP
            sessionstore.PASS_CAP = 1000
            try:
                lines, seen = [], {}
                for p in sessionstore.snapshot.SESSION_PATHS[:3]:
                    f = home / p
                    f.mkdir(parents=True, exist_ok=True)
                    (f / "data").write_bytes(b"z" * 2048)
                sessionstore.save_changed(store, home, seen, out=lines.append)
                self.assertTrue(any("more than the" in x for x in lines), lines)
                caps = [x for x in lines if "wait for the next pass" in x]
                self.assertEqual(len(caps), 1)
                names = caps[0].split(": ", 2)[-1].rstrip(".").split(", ")
                self.assertEqual(len(names), len(set(names)))
                lines.clear()
                sessionstore.save_changed(store, home, seen, out=lines.append)
                sessionstore.save_changed(store, home, seen, out=lines.append)
                self.assertTrue(any("are saved" in x for x in lines), lines)
            finally:
                sessionstore.PASS_CAP = old


if __name__ == "__main__":
    unittest.main()
