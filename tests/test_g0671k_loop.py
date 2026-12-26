"""G-0671 (e2e31 rows B16 B18 B21 B26 B38 Q-1324 F12): one test for each fix. Fakes only: no network, no process."""
from __future__ import annotations

import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, planfiles, saidmemo


def ctx(root="/nowhere", now=0):
    said = []
    return types.SimpleNamespace(root=root, say=lambda *a: said.extend(a), said=said, now=now, when="t")


class OwnerList(unittest.TestCase):
    def setUp(self):
        goalloop._LAST_SAID.clear()
        self.addCleanup(goalloop._LAST_SAID.clear)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        (Path(self.tmp.name) / ".umwayi" / "goals").mkdir(parents=True)

    def test_exchange_reads_and_writes_under_one_lock(self):  # B21
        seen = []
        saidmemo.exchange(self.tmp.name, "k", lambda old: seen.append(old) or ["a", 1, False], 1, run="r")
        saidmemo.exchange(self.tmp.name, "k", lambda old: seen.append(old) or None, 2, run="r")
        self.assertEqual(seen, [None, ["a", 1, False]])

    def test_a_second_process_with_the_lines_in_another_order_says_unchanged(self):  # B21
        c = ctx(self.tmp.name)
        goalloop._say_block(c, None, "owner", "Owner list", ["b", "a"])
        goalloop._LAST_SAID.clear()  # another process has no memory of its own
        goalloop._say_block(c, None, "owner", "Owner list", ["a", "b"])
        self.assertEqual(c.said[0], "Owner list (2):")
        self.assertEqual(c.said[-1], "Owner list: unchanged (2 items)")
        self.assertEqual(sum(1 for s in c.said if s.startswith("Owner list (")), 1)


class Lists(unittest.TestCase):
    def test_a_task_in_the_panel_day_is_handled_not_waiting_for_you(self):  # B16
        task = {"state": "needs owner", "reason": "ask", "dropped": False}
        with mock.patch.object(gs, "list_goals", return_value=["G-1"]), \
                mock.patch.object(gs, "read_goal", return_value={"approved": True, "stopped": False}), \
                mock.patch.object(gs, "list_tasks", return_value=["T-01"]), \
                mock.patch.object(gs, "read_task", return_value=task), \
                mock.patch.object(gl, "handled_gap", return_value=None), \
                mock.patch.object(gl, "waiting_gap", return_value=None), \
                mock.patch.object(goalloop, "_panel_day", return_value={("G-1", "T-01")}):
            lines = goalloop._gate_all(ctx())[0]
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("Handled, no action for you: goal G-1 task T-01"), lines)
        self.assertNotIn("Waiting for you", lines[0])

    def test_panel_day_reads_nothing_it_cannot_read(self):  # B16
        with mock.patch.object(gs, "with_panel", side_effect=OSError("x")):
            self.assertEqual(goalloop._panel_day(ctx()), set())

    def test_the_slice_end_names_the_panel_in_shadow_mode(self):  # B18
        text = goalloop.slice_end_text(0, 747, 0, 0, 6, shadow=True)
        self.assertEqual(text, "Slice end: no PR because: 6 plan(s) wait for the panel (shadow mode, no owner)")
        self.assertIn("for the panel or you", goalloop.slice_end_text(0, 747, 0, 0, 6))


class Floor(unittest.TestCase):
    def test_a_docs_or_tests_task_fits_a_shorter_floor(self):  # Q-1324
        self.assertEqual(goalloop.build_floor({"docs/a.md", "tests/test_x.py"}), goalloop.SHORT_BUILD_START_S)
        self.assertEqual(goalloop.build_floor({"docs/a.md", "umwayi/x.py"}), goalloop.MIN_BUILD_START_S)
        self.assertEqual(goalloop.build_floor(None), goalloop.MIN_BUILD_START_S)

    def test_the_gate_uses_the_floor_it_is_given(self):  # Q-1324
        said = []
        with mock.patch.object(goalloop, "_build_left", return_value=300):  # G-0694a: 300 s fits the short floor (240 s) and not the flat 420 s
            self.assertTrue(goalloop.build_may_start(said.append, floor=goalloop.SHORT_BUILD_START_S))
            self.assertFalse(goalloop.build_may_start(said.append))
        self.assertEqual(said, ["Loop: no new build starts, 300 s left, a build needs at least 420 s"])


class Names(unittest.TestCase):
    def test_a_big_file_names_the_names_the_task_words_match(self):  # B38
        defined = [f"fn_{i}" for i in range(60)] + ["park_stale_rows"]
        line = planfiles._near_names(defined, "Fix `park_stale_rows` so old rows free")
        self.assertEqual(line, " The task's words match: park_stale_rows.")
        self.assertEqual(planfiles._near_names(defined, "Add."), "")


class RuleBlock(unittest.TestCase):
    def test_a_blocked_tool_is_one_queue_row_that_holds_no_slot(self):  # B26
        added = []

        def add_row(root, kind, text, why, when, flag):
            added.append(text)
            return types.SimpleNamespace(id="Q-9"), True
        with mock.patch.object(gapfeed.taskqueue, "add_row", add_row), mock.patch.object(gapfeed, "closed_gap", return_value=False), \
                mock.patch.object(gapfeed, "say", lambda line: None):
            self.assertEqual(gapfeed.feed_rule_block("/x", "G-M0071", "T-01", "d"), "Q-9")
            self.assertIsNone(gapfeed.feed_rule_block("/x", "bad", "T-01", "d"))
        self.assertEqual(len(added), 1)
        self.assertIn(gapfeed.RULE_BLOCK_WORD, added[0])
        self.assertNotIn(gapfeed.MARK, added[0])


if __name__ == "__main__":
    unittest.main()
