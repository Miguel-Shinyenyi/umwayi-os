"""G-0681f: the money line, the store churn and the proxy noise of e2e33. Fakes only, no network."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import bedrockproxy as bp, sessionstore, snapshot
import dataclasses
import types

from umwayi import agentresults, budget, goalcost, goalloop, goalrun, units
from umwayi import goal as gl, goalstate as gs
from tests.goal import cmdsupport as cs


class ProxyFoldTests(unittest.TestCase):
    def make(self, fold_s=300):
        self.logs, self.t = [], [1766620800.0]
        return bp.Proxy("AKIAZZZZZZZZZZZZZZZZ", "Z" * 40, "Q9" * 10, models=("m",), clock=lambda: self.t[0], log=self.logs.append, fold_s=fold_s)

    def test_calls_answered_200_become_one_line_with_a_count(self):
        p = self.make()
        for i in range(35):
            self.t[0] += 8
            p.call_done(p.call_label(i + 1), "openai.gpt-oss-120b-1:0", "converse-stream", 200)
        self.assertLess(len(self.logs), 5, self.logs)  # 35 calls in 280 s, none printed yet
        self.t[0] += 30
        p.call_done("x", "openai.gpt-oss-120b-1:0", "converse-stream", 200)
        self.assertEqual(len(self.logs), 1)
        self.assertRegex(self.logs[0], r"^Bedrock proxy: \d{4}-\d\d-\d\d \d\d:\d\d:\d\d 36 call\(s\) answered 200 in the last \d+ s: openai.gpt-oss-120b-1:0 36$")

    def test_a_call_that_is_not_200_is_printed_at_once(self):
        p = self.make()
        p.call_done("Bedrock proxy: tag", "m", "converse", 429)
        self.assertEqual(self.logs, ["Bedrock proxy: tag m converse 429"])

    def test_a_flush_at_the_end_prints_the_rest_once(self):
        p = self.make()
        p.call_done("a", "m", "converse", 200)
        p.flush_summary()
        p.flush_summary()
        self.assertEqual(len(self.logs), 1)
        self.assertIn("1 call(s) answered 200", self.logs[0])

    def test_fold_zero_keeps_one_line_for_each_call(self):
        p = self.make(0)
        p.call_done("tag", "m", "converse", 200)
        self.assertEqual(self.logs, ["tag m converse 200"])


class StoreQuietTests(unittest.TestCase):
    def test_a_big_unit_that_grew_by_a_few_kb_waits_but_the_slice_end_saves_it(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        home, store = base / "home", base / "store"
        big = home / snapshot.SESSION_PATHS[0]
        big.mkdir(parents=True)
        f = big / "one.bin"
        f.write_bytes(b"x" * (sessionstore.BIG_UNIT + 10))
        seen, lines, t = {}, [], [0.0]
        run = lambda force=False: sessionstore.save_changed(store, home, seen, lines.append, force=force, now=lambda: t[0])  # noqa: E731
        self.assertEqual(run(), 1)
        f.write_bytes(b"y" * (sessionstore.BIG_UNIT + 5000))
        t[0] = sessionstore.BIG_EVERY_S + 60  # past the old wait, inside the quiet wait
        self.assertEqual(run(), 0, "a change of 5 KB on a 1 MB unit is not copied every five minutes")
        self.assertEqual(run(force=True), 1)
        f.write_bytes(b"z" * (sessionstore.BIG_UNIT + 5000 + sessionstore.QUIET_GROWTH + 1))
        t[0] += sessionstore.BIG_EVERY_S + 60
        self.assertEqual(run(), 1, "a big change is copied after the old wait")
        f.write_bytes(b"w" * (sessionstore.BIG_UNIT + 5000 + sessionstore.QUIET_GROWTH + 9))
        t[0] += sessionstore.QUIET_EVERY_S + 1
        self.assertEqual(run(), 1, "a small change is copied after the quiet wait")


class StoreLogTailTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.base, ignore_errors=True))
        self.home, self.store = self.base / "home", self.base / "store"
        self.tree = self.home / snapshot.SESSION_PATHS[0]
        self.tree.mkdir(parents=True)
        self.lines, self.seen = [], {}

    def save(self, force=False):
        return sessionstore.save_changed(self.store, self.home, self.seen, self.lines.append, force=force, now=lambda: 0.0)

    def test_a_jsonl_log_over_the_file_cap_is_kept_as_its_last_lines_and_said_once(self):
        rows = b"".join(b'{"n": %05d}\n' % i for i in range(200))  # 13 bytes a line, 2600 bytes
        (self.tree / "events.jsonl").write_bytes(rows)
        (self.tree / "big.bin").write_bytes(b"x" * 2600)
        with mock.patch.object(sessionstore, "FILE_CAP", 1000), mock.patch.object(sessionstore, "TAIL_BYTES", 500):
            self.assertEqual(self.save(), 1)
            kept = (self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0] / "events.jsonl").read_bytes()
            self.save(force=True)
        self.assertLessEqual(len(kept), 500)
        self.assertTrue(kept.startswith(b"{") and kept.endswith(b"}\n"), "cut at a line start")
        self.assertTrue(rows.endswith(kept))
        said = "\n".join(self.lines)
        self.assertEqual(said.count("saved as their last"), 1, said)
        self.assertIn("events.jsonl 2 KB", said)
        self.assertIn("big.bin", said)  # a file that is not a log is still left out, as before
        self.assertFalse((self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0] / "big.bin").exists())

    def test_a_cut_log_that_did_not_change_is_not_copied_again(self):
        (self.tree / "events.jsonl").write_bytes(b"x\n" * 1000)
        with mock.patch.object(sessionstore, "FILE_CAP", 1000), mock.patch.object(sessionstore, "TAIL_BYTES", 500):
            self.save()
            dest = self.store / sessionstore.STORE / "home" / snapshot.SESSION_PATHS[0] / "events.jsonl"
            first = dest.stat().st_mtime_ns
            written = sessionstore._copy_tree(self.tree, dest.parent, sessionstore.UNIT_CAP)
        self.assertEqual(written, 0)
        self.assertEqual(dest.stat().st_mtime_ns, first)

    def test_the_guide_unit_goes_first_in_every_pass(self):
        order = []
        other = self.home / "root" / ".umwayi" / "sessions"
        other.mkdir(parents=True)
        (other / "a.json").write_text("{}")
        (self.tree / "x.bin").write_bytes(b"y")
        real = sessionstore._save_unit
        with mock.patch.object(sessionstore, "_save_unit", lambda store, unit, *a, **k: (order.append(unit[0]), real(store, unit, *a, **k))[1]):
            self.seen["q:waiting"] = {"root/.umwayi/sessions/a.json"}  # another unit waited last pass, and still goes after the guide
            self.save()
        self.assertEqual(order, [snapshot.SESSION_PATHS[0], "a"])


class ProxyOrderTests(unittest.TestCase):
    def test_a_late_non_200_line_has_its_own_time_the_tag_and_comes_after_the_summary(self):
        logs, t = [], [1766620800.0]
        p = bp.Proxy("AKIAZZZZZZZZZZZZZZZZ", "Z" * 40, "Q9" * 10, models=("m",), clock=lambda: t[0], log=logs.append, fold_s=300)
        label_a = p.call_label(1)  # call 1 started at 00:00:00
        t[0] += 100
        p.call_done(label_a, "m", "converse", 200)
        t[0] += 50
        label_b = p.call_label(2)
        t[0] += 400  # call 2 ends late, as call 27 did in e2e33
        p.call_done(label_b, "m", "converse", 429)
        p.flush_summary()
        self.assertEqual(len(logs), 2)
        self.assertTrue(all(x.startswith(bp.LOG_TAG) for x in logs), logs)
        self.assertIn("call 2", logs[0])  # the failure is printed when it ends
        self.assertIn("answered 200", logs[1])  # the folded line follows at the flush; each carries its own clock
        self.assertRegex(logs[1], r"^Bedrock proxy: \d{4}-\d\d-\d\d \d\d:\d\d:\d\d 1 call")

    def test_the_label_takes_its_time_when_the_line_is_written(self):
        logs, t = [], [1766620800.0]
        p = bp.Proxy("AKIAZZZZZZZZZZZZZZZZ", "Z" * 40, "Q9" * 10, models=("m",), clock=lambda: t[0], log=logs.append, fold_s=300)
        late = p.late_label(3, "runA", "u-nova")
        t[0] += 3600  # the call took an hour
        p.call_done(late, "m", "converse", 500)
        self.assertEqual(logs, ["Bedrock proxy: 2025-12-25 01:00:00 call 3 run runA agent u-nova m converse 500"])


class SizeTableTests(unittest.TestCase):
    def test_no_history_gives_the_size_class_table_between_floor_and_ceiling(self):
        from umwayi import taskuu
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        self.assertEqual(taskuu.SIZE_FALLBACK_UU, {"1-3": 150, "4-8": 300, "9+": 500})
        for files, want in ((2, 150), (6, 300), (12, 500)):
            self.assertEqual(taskuu.suggest(Path(root), files, "task", 30)[:3], (want, 0, taskuu.size_class(files)))
        self.assertEqual(taskuu.suggest(Path(root), 12, "task", 700)[0], 700, "the floor wins")
        self.assertEqual(taskuu.suggest(Path(root), 12, "task", 30, ceiling=200)[0], 200, "the ceiling holds")
        self.assertIn("size class table", taskuu.log_line("G", "T-01", 150, 0, "1-3", 30, []))
        self.assertIn("approval template's value", taskuu.log_line("G", "T-01", 120, 0, "1-3", 120, []))


class MoneyLineTests(unittest.TestCase):
    METER = {"spent": 15993, "measured": 23, "declared": 14370, "unknown": 1000, "in_flight": 600, "metered": 1623}

    def test_the_open_mode_line_holds_spent_cap_mode_and_unknown(self):
        words = budget.cap_split_words(self.METER, 300, "open")
        for part in ("spent 15993 UU", "unknown 1000", "mode open", "the cap of 300 UU does not hold a run", "metered 1623 UU", "until the day ends"):
            self.assertIn(part, words)

    def test_the_old_line_is_unchanged_without_a_mode(self):
        self.assertIn("the cap of 300 UU counts measured, unknown and in flight work, 1623 UU", budget.cap_split_words(self.METER, 300))

    def test_an_unknown_settle_ends_with_its_day(self):
        led = budget.Ledger()
        led.reserves["r1"] = budget.Reserve("r1", "u-aider", "bedrock-aider", 5_000_000, "2026-12-24")
        led.settles["r1"] = budget.Settle("r1", "u-aider", "bedrock-aider", units.UNKNOWN, 5_000_000, (), (0, 0, 0, 0), 0, 0)
        led.reserves["r2"] = budget.Reserve("r2", "u-aider", "bedrock-aider", 3_000_000, "2026-12-24")  # open: in flight, yesterday
        self.assertEqual(budget.metered(led, "2026-12-24")["unknown"], 500)  # the non empty earlier day holds the charge
        today = budget.metered(led, "2026-12-25")
        self.assertEqual((today["unknown"], today["in_flight"], today["metered"], today["spent"]), (0, 0, 0, 0))

    def test_no_cost_gap_row_in_open_mode(self):
        rows = [("G-M0110", "T-01", 440, 120)]
        with mock.patch.object(goalcost, "entries", lambda root, day: rows), mock.patch.object(goalcost, "_open_mode", lambda r, d: True):
            with mock.patch("umwayi.gapfeed.feed_cost", side_effect=AssertionError("queued")):
                self.assertEqual(goalcost.feed_over("root", "2026-12-25", "2026-12-25"), [])
        with mock.patch.object(goalcost, "entries", lambda root, day: rows), mock.patch.object(goalcost, "_open_mode", lambda r, d: False):
            with mock.patch("umwayi.gapfeed.feed_cost", return_value="Q-1"):
                self.assertEqual(goalcost.feed_over("root", "2026-12-25", "2026-12-25"), ["Q-1"])


class AgentResultsTests(unittest.TestCase):
    def test_a_builder_run_of_the_slice_is_a_row_not_idle(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        (Path(root) / ".umwayi").mkdir()
        (Path(root) / agentresults.SLICE_FILE).write_text('{"slice": "S1"}')
        agentresults.record(root, "u-bedrock-opencode-gptoss120b", "builder", agentresults.OK, 305)
        agentresults.record(root, "u-bedrock-read-gptoss120b", "tester", agentresults.OK, 40)
        lines = agentresults.slice_lines(root, [("u-bedrock-opencode-gptoss120b", "opencode"), ("u-bedrock-read-gptoss120b", "opencode"), ("u-x", "codex")])
        text = "\n".join(lines)
        self.assertIn("| u-bedrock-opencode-gptoss120b | opencode | builder | 1 | 1 |", text)
        self.assertIn("Did not run: u-x.", text)


class SettleNoteInLoopTests(unittest.TestCase):
    def ledger(self):
        led = budget.Ledger()
        led.reserves["old"] = budget.Reserve("old", "u-a", "bedrock", 1_000_000, "2026-12-25")
        led.reserves["new"] = budget.Reserve("new", "u-b", "bedrock", 6_000_000, "2026-12-25")
        led.settles["new"] = budget.Settle("new", "u-b", "bedrock", units.MEASURED, 100_000, (), (0, 0, 0, 0), 0, 0)
        return led

    def test_notes_are_for_runs_settled_since_the_window_opened(self):
        notes = budget.new_settle_notes(self.ledger(), frozenset({"old"}))
        self.assertEqual(len(notes), 1)
        self.assertIn("Budget: run new reserved 600 UU, measured 10 UU", notes[0])
        self.assertIn("released 590 UU", notes[0])

    def test_the_loop_prints_them_only_inside_a_driver_slice(self):
        with mock.patch.object(budget, "read_ledger", lambda root: self.ledger()):
            self.assertEqual(goalloop.settle_notes("r", frozenset({"old"}), environ={}), [])
            got = goalloop.settle_notes("r", frozenset({"old"}), environ={"UMWAYI_SLICE_ID": "1"})
        self.assertEqual(len(got), 1)

    def test_a_ledger_that_cannot_be_read_gives_no_note(self):
        with mock.patch.object(budget, "read_ledger", side_effect=OSError):
            self.assertEqual(goalloop.settle_notes("r", frozenset(), environ={"UMWAYI_SLICE_ID": "1"}), [])


class AllowanceWaitsForAStartTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.goal = self.g_approved()
        t = gs.read_task(self.root, self.goal, "T-01")
        gs.write_task(self.root, self.goal, "T-01", dict(t, spent_uu=500))
        gs.change_state(self.root, self.goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())

    def grant(self):
        from tests.test_muse_try_06 import _open_units
        (self.root / "units.yaml").write_text(_open_units("open"), encoding="utf-8")  # open mode: the goal budget does not refuse a panel yes
        return gl._grant_allowance(dataclasses.replace(self.ctx(), panel="panel_answer"), self.goal, "T-01", "fix_cap")

    def test_no_allowance_while_the_worktree_cap_is_met(self):
        with mock.patch.object(gl.gg, "leftover", lambda root, goal, task=None: [("cap", "8")]):
            lines = self.grant()
        self.assertIn("not added yet", lines[0])
        self.assertIn("worktree_cap", lines[0])
        self.assertNotIn("allowance_uu", gs.read_task(self.root, self.goal, "T-01"))

    def test_no_allowance_for_a_leftover_without_a_resume_point(self):
        with mock.patch.object(gl.gg, "leftover", lambda root, goal, task=None: [("folder", "/x")]), mock.patch.object(gl.gr, "resume_point", lambda *a: None):
            self.assertIn("leftover", self.grant()[0])

    def test_the_allowance_is_added_when_the_task_can_start(self):
        with mock.patch.object(gl.gg, "leftover", lambda root, goal, task=None: []):
            lines = self.grant()
        self.assertTrue(lines[0].startswith("Allowance: goal"), lines)
        self.assertGreaterEqual(gs.read_task(self.root, self.goal, "T-01")["allowance_uu"], 1)


class AgentResultsEndTests(unittest.TestCase):
    def test_a_builder_that_ends_blocked_by_a_rule_is_still_a_run(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        (Path(root) / ".umwayi").mkdir()
        (Path(root) / agentresults.SLICE_FILE).write_text('{"slice": "S1"}')
        run = types.SimpleNamespace(root=root, agent_of=lambda role: "u-bedrock-opencode-gptoss120b")
        run._last_run = {"builder": (305.0, None)}  # the run ended; `finish` is called before `after_exit` wrote a line
        goalrun._note_unrecorded(run, "tool_blocked_by_rule")
        goalrun._note_unrecorded(run, "tool_blocked_by_rule")  # a second finish adds nothing
        runs = agentresults.read(root)
        self.assertEqual([(r["a"], r["r"], r["o"]) for r in runs], [("u-bedrock-opencode-gptoss120b", "builder", "refused")])
        text = "\n".join(agentresults.slice_lines(root, [("u-bedrock-opencode-gptoss120b", "opencode")]))
        self.assertNotIn("Did not run", text)

    def test_a_role_that_already_has_its_line_gets_no_second_one(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        (Path(root) / ".umwayi").mkdir()
        run = types.SimpleNamespace(root=root, agent_of=lambda role: "u-x")
        run._last_run = {"builder": (1.0, None)}
        goalrun._note_result(run, "builder", agentresults.OK)
        goalrun._note_unrecorded(run, "check_failed")
        self.assertEqual(len(agentresults.read(root, agentresults.slice_id(root))), 1)

    def test_a_guide_run_is_recorded_with_the_role_guide(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        agentresults.record(root, "u-guide", "guide", agentresults.OK, 30)
        self.assertEqual(agentresults.read(root)[0]["r"], "guide")


if __name__ == "__main__":
    unittest.main()
