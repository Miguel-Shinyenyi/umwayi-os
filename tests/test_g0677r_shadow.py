"""G-0677r (e2e32): shadow mode waits are gap rows and no owner notice, the gap row cap holds, old rows park at once, the session store is
fair and says an oversized file once, the Copilot check line shows its first line, the cost line names the open mode. Fakes only."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import container, notify, rootstate, sessionstore, snapshot
from tests.test_g0673t_probe import fake_run
from umwayi import gapfeed, goal as gl, goalcost, needsyou, roundloop, shadowresolve


def row(i):
    return SimpleNamespace(id=f"Q-{i:04d}", title=f"G-M0001 T-01{gapfeed.MARK}fix_cap: x")


class NoticeTests(unittest.TestCase):
    def texts(self, shadow_on):
        tasks = {("G-M0120", "T-01"): "needs owner", ("G-M0126", "T-01"): "needs owner", ("G-M0119", "T-01"): "failed",
                 ("G-M0130", "T-01"): "needs owner"}
        reasons = {("G-M0120", "T-01"): "config", ("G-M0126", "T-01"): "unclear", ("G-M0130", "T-01"): "ask"}
        new = rootstate.RootState(False, 0, (), tasks, (), {}, task_reasons=reasons, shadow=shadow_on)
        return " ".join(m.text for m in notify.events("self", "2026-12-25", None, new, 300))

    def test_shadow_mode_sends_no_notice_for_routed_waits_or_failed_tasks(self):
        got = self.texts(True)
        for word in ("G-M0120", "G-M0126", "G-M0119", "G-M0130"):
            self.assertNotIn(word, got)  # G-0679a: an ask is routed to the panel in shadow mode too

    def test_other_modes_keep_the_notices(self):
        got = self.texts(False)
        for word in ("G-M0120", "G-M0126", "G-M0119"):
            self.assertIn(word, got)


class GapTests(unittest.TestCase):
    def test_a_config_cause_is_fed_under_its_reason_in_shadow_mode(self):
        added = []
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: True), mock.patch.object(gapfeed, "closed_gap", lambda r, t: False), \
                mock.patch.object(gapfeed, "is_full", lambda r: False), mock.patch.object(gapfeed.taskqueue, "find_open", lambda *a: None), \
                mock.patch.object(gapfeed, "say_row", lambda *a: None), mock.patch.object(gapfeed, "settle_gap_of_gap", lambda *a: False), \
                mock.patch.object(gapfeed.taskqueue, "add_row", lambda root, kind, text, *a: (added.append(text), (SimpleNamespace(id="Q-1"), True))[1]):
            got = gapfeed.feed("r", "G-M0120", "T-01", "config", [("cause", {"word": "helper_denied"})], "d")
            got2 = gapfeed.feed("r", "G-M0126", "T-01", "unclear", [], "d")
        self.assertEqual((got, got2), ("Q-1", "Q-1"))
        self.assertIn("G-M0120 T-01 parked as config:", added[0])
        self.assertIn("G-M0126 T-01 parked as unclear:", added[1])

    def test_outside_shadow_mode_a_config_cause_is_not_fed(self):
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: False):
            self.assertIsNone(gapfeed.feed("r", "G-M0120", "T-01", "config", [("cause", {"word": "helper_denied"})], "d"))

    def test_an_unclear_wait_with_no_cause_is_a_gap_row_only_in_shadow_mode(self):  # RC15
        added = []
        patches = (mock.patch.object(gapfeed, "closed_gap", lambda r, t: False), mock.patch.object(gapfeed, "is_full", lambda r: False),
                   mock.patch.object(gapfeed.taskqueue, "find_open", lambda *a: None), mock.patch.object(gapfeed, "say_row", lambda *a: None),
                   mock.patch.object(gapfeed, "settle_gap_of_gap", lambda *a: False), mock.patch.object(gapfeed, "cause_word", lambda r, f: None),
                   mock.patch.object(gapfeed.taskqueue, "add_row", lambda root, kind, text, *a: (added.append(text), (SimpleNamespace(id="Q-2"), True))[1]))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: False):
            self.assertIsNone(gapfeed.feed("r", "G-M0130", "T-01", "unclear", [], "d"))
        self.assertEqual(added, [])
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: True):
            self.assertEqual(gapfeed.feed("r", "G-M0130", "T-01", "unclear", [], "d"), "Q-2")
        self.assertEqual(len(added), 1)

    def test_the_cap_counts_waiting_rows_too(self):
        rows = [row(i) for i in range(10)]
        with mock.patch.object(gapfeed.taskqueue, "open_tasks", lambda r: rows), mock.patch.object(gapfeed, "plan_waiting_rows", lambda r: {x.id for x in rows[:5]}):
            self.assertEqual(len(gapfeed.held_rows("r")), 5)
            self.assertTrue(gapfeed.is_full("r"))
        rows6 = rows[:6]
        with mock.patch.object(gapfeed.taskqueue, "open_tasks", lambda r: rows6), mock.patch.object(gapfeed, "plan_waiting_rows", lambda r: {x.id for x in rows6[:5]}):
            self.assertFalse(gapfeed.is_full("r"))  # five waiting rows hold no slot, a sixth row still fits

    def test_an_old_row_is_parked_at_once(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(gapfeed.stale_rounds(root, "Q-1", "s", 1000), 0)
            self.assertEqual(gapfeed.stale_rounds(root, "Q-1", "s", 1000 + 100), 0)
            self.assertEqual(gapfeed.stale_rounds(root, "Q-1", "s2", 1000 + 200), 0)  # a changed state restarts the rounds, not the age
            self.assertEqual(gapfeed.stale_rounds(root, "Q-1", "s2", 1000 + gapfeed.OLD_ROW_S), gapfeed.ROUNDS_BEFORE_PARK)


class StoreTests(unittest.TestCase):
    def test_a_unit_that_waited_goes_first_and_an_oversized_file_is_named_once(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            home, store = base / "home", base / "store"
            trees = [home / p for p in snapshot.SESSION_PATHS[:2]]
            for n, t in enumerate(trees):
                t.mkdir(parents=True)
                (t / "s.json").write_text("x" * 100)
            (trees[0] / "big.bin").write_bytes(b"x" * 1024)
            lines, seen = [], {}
            with mock.patch.object(sessionstore, "PASS_CAP", 1), mock.patch.object(sessionstore, "FILE_CAP", 512):
                sessionstore.save_changed(store, home, seen, lines.append, force=False)
                self.assertEqual(len(seen["q:waiting"]), 1)
                waited = next(iter(seen["q:waiting"]))
                sessionstore.save_changed(store, home, seen, lines.append, force=False)
                self.assertTrue((store / sessionstore.STORE / waited).exists())
            self.assertEqual(sum("over the" in x for x in lines), 1)


class CheckLineTests(unittest.TestCase):
    def run_check(self, text):
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(home, ".copilot"))
            project = SimpleNamespace(id="toy", user="u", home=home)
            return container.copilot_check(project, {"UMWAYI_PROBE": "1"}, lambda c: "/usr/bin/copilot", (), runner=fake_run(1, text, []))

    def test_the_first_line_is_added_scrubbed(self):
        line = self.run_check("Error: me@example.com quota reached " + "word " * 60 + "\nmore\n")
        self.assertIn(", first line: ", line)
        self.assertNotIn("example.com", line)
        self.assertLessEqual(len(line.split(", first line: ")[1]), 120)

    def test_no_output_adds_nothing(self):
        self.assertNotIn("first line", self.run_check(""))


class CostTests(unittest.TestCase):
    def test_an_over_line_names_the_open_mode(self):
        with mock.patch.object(goalcost, "entries", lambda r, d: [("G-M0110", "T-01", 440, 120)]):
            with mock.patch.object(goalcost, "_open_mode", lambda r, d: True):
                self.assertIn("the budget mode is open", goalcost.cost_line("r", "d"))
            with mock.patch.object(goalcost, "_open_mode", lambda r, d: False):
                self.assertTrue(goalcost.cost_line("r", "d").endswith("total of these tasks 440 UU"))


class RoundTwoTests(unittest.TestCase):
    def test_handled_gap_reads_a_shadow_cause_as_handled(self):  # item 6
        row = SimpleNamespace(id="Q-0001")
        with mock.patch.object(gapfeed, "shadow_cause", lambda *a: True), mock.patch.object(needsyou, "owner_cause", lambda *a, **k: "helper_denied"), \
                mock.patch.object(gl.taskqueue, "find_open", lambda *a: row), mock.patch.object(gl, "_row_goals", lambda ctx: {}), \
                mock.patch.object(gl, "_counted_goals", lambda ctx, goals: []):
            self.assertEqual(gl.handled_gap("r", "G-M0120", "T-01", "config"), ("Q-0001", 1, roundloop.ROUNDS))
        with mock.patch.object(gapfeed, "shadow_cause", lambda *a: False), mock.patch.object(needsyou, "owner_cause", lambda *a, **k: "helper_denied"):
            self.assertIsNone(gl.handled_gap("r", "G-M0120", "T-01", "config"))  # outside shadow mode an owner cause is never hidden

    def test_a_failed_task_is_on_no_owner_list_in_shadow_mode(self):  # RC9
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: True), mock.patch.object(gl.taskqueue, "find_open", lambda *a: SimpleNamespace(id="Q-7")):
            self.assertIn("Q-7", gl.shadow_failed("r", "G-M0011", "T-02", "failed", "scope"))
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: True), mock.patch.object(gl.taskqueue, "find_open", lambda *a: None):
            self.assertIn("next slice", gl.shadow_failed("r", "G-M0011", "T-02", "failed", "budget"))
            # G-0705g (E37-04) changed this pin on purpose: a stopped task is the panel's in shadow mode too (leaf or replan row); only `kill` is the owner's
            self.assertIn("replan row", gl.shadow_failed("r", "G-M0011", "T-02", "stopped", "x"))
            self.assertIsNone(gl.shadow_failed("r", "G-M0011", "T-02", "stopped", "kill"))
        with mock.patch.object(gapfeed, "shadow_on_root", lambda r: False):
            self.assertIsNone(gl.shadow_failed("r", "G-M0011", "T-02", "failed", "scope"))

    def test_an_over_cap_task_gets_a_cost_row_in_shadow_mode_only(self):  # RC19
        added = []
        add = lambda root, kind, text, *a: (added.append(text), (SimpleNamespace(id="Q-9"), True))[1]  # noqa: E731
        with mock.patch.object(goalcost, "entries", lambda r, d: [("G-M0110", "T-01", 440, 120), ("G-M0111", "T-01", 5, 120)]), \
                mock.patch.object(gapfeed, "closed_gap", lambda r, t: False), mock.patch.object(gapfeed.taskqueue, "add_row", add):
            with mock.patch.object(gapfeed, "shadow_on_root", lambda r: True):
                self.assertEqual(goalcost.feed_over("r", "d", "d"), ["Q-9"])
            self.assertEqual(len(added), 1)
            self.assertIn("G-M0110 T-01 cost:", added[0])
            self.assertNotIn(gapfeed.MARK, added[0])  # holds no gap slot
            with mock.patch.object(gapfeed, "shadow_on_root", lambda r: False):
                self.assertEqual(goalcost.feed_over("r", "d", "d"), [])

    def test_a_halted_goal_closes_after_one_day(self):  # item 3
        self.assertEqual(shadowresolve.STALE_HOURS * 3600, gapfeed.OLD_ROW_S)

    def test_the_stale_record_survives_a_snapshot(self):  # item 4
        with tempfile.TemporaryDirectory() as d:
            home, store, fresh = Path(d, "home"), Path(d, "store"), Path(d, "fresh")
            rec = home / "root" / ".umwayi" / "gap-stale.json"
            rec.parent.mkdir(parents=True)
            rec.write_text('{"Q-1": {"sig": "s", "rounds": 1, "last": 1, "born": 1}}')
            fresh.mkdir()
            n = snapshot.save(home, store)
            self.assertIsNotNone(n)
            self.assertEqual(snapshot.restore(store, fresh), n)
            self.assertEqual((fresh / "root" / ".umwayi" / "gap-stale.json").read_text(), rec.read_text())

    def test_held_rows_are_bounded_by_max_open_and_waiting_rows_by_their_own_bound(self):  # item 5
        self.assertEqual(gapfeed.MAX_OPEN, 5)
        rows = [row(i) for i in range(9)]
        for held_n, full in ((4, False), (5, True)):
            waiting = {x.id for x in rows[held_n:]}
            with mock.patch.object(gapfeed.taskqueue, "open_tasks", lambda r: rows), mock.patch.object(gapfeed, "plan_waiting_rows", lambda r: waiting):
                self.assertEqual(len(gapfeed.held_rows("r")), held_n)
                self.assertEqual(gapfeed.is_full("r"), full)


if __name__ == "__main__":
    unittest.main()
