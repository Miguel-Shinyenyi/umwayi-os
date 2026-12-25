"""G-0635 (R3): status text that follows the state. Fakes only."""
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import boot, seed
from umwayi import gapfeed, goal as gl, goalloop, goalpr
from umwayi.errors import UmwayiError


class StatusTextTests(unittest.TestCase):
    def test_gap_blocked_follows_the_panel_pass_count(self):
        with mock.patch.object(gapfeed, "panel_wait", return_value=(gapfeed.FULL, gapfeed.MAX_FULL_PASSES)):
            self.assertTrue(gl.gap_blocked("/r", "G-1", "T-01", "fix_cap"))
        with mock.patch.object(gapfeed, "panel_wait", return_value=(gapfeed.FULL, gapfeed.MAX_FULL_PASSES - 1)):
            self.assertFalse(gl.gap_blocked("/r", "G-1", "T-01", "fix_cap"))
        with mock.patch.object(gapfeed, "panel_wait", return_value=None):
            self.assertFalse(gl.gap_blocked("/r", "G-1", "T-01", "fix_cap"))

    def test_an_unreadable_logbook_is_not_not_published(self):
        with mock.patch.object(goalpr.logbook, "read_checked", side_effect=UmwayiError("busy")):
            self.assertEqual(goalpr.own_number_read("/r", "G-1", "T-01"), (None, False))
            self.assertIsNone(goalpr.own_number("/r", "G-1", "T-01"))
        with mock.patch.object(goalpr.logbook, "read_checked", return_value=[]):
            self.assertEqual(goalpr.own_number_read("/r", "G-1", "T-01"), (None, True))

    def test_none_queued_names_plans_that_wait(self):
        ctx = SimpleNamespace(root=Path("/r"))
        with mock.patch.object(goalloop, "_split_waiting", return_value=(["G-1", "G-2"], ["G-3"])), \
                mock.patch.object(goalloop.gs, "list_goals", return_value=[]):
            line = goalloop.none_queued_line(ctx)
        self.assertIn("2 plans wait for the panel", line)
        self.assertIn("1 plan waits for you", line)
        self.assertNotIn("plan lane makes the next plan", line)

    def test_none_queued_keeps_the_old_line_when_nothing_holds(self):
        ctx = SimpleNamespace(root=Path("/r"))
        with mock.patch.object(goalloop, "_split_waiting", return_value=([], [])), \
                mock.patch.object(goalloop.gs, "list_goals", return_value=[]):
            self.assertEqual(goalloop.none_queued_line(ctx), goalloop.NONE_QUEUED)

    def test_boot_does_not_ask_for_an_answer_of_a_handled_task(self):
        from umwayi import goalstate as gs
        rec = {"state": "needs owner", "reason": "fix_cap"}
        with mock.patch.object(gs, "list_tasks", return_value=["T-01"]), mock.patch.object(gs, "read_task", return_value=rec), \
                mock.patch.object(gl, "handled_gap", return_value=("Q-1", 1, 6)):
            word, task = boot._play_state("/r", "G-1", {"approved": True})
        self.assertEqual((word, task), ("handled", "T-01"))
        self.assertNotIn("goal answer", boot.ADVICE["handled"])

    def test_seed_says_none_refused_and_no_repeated_exists_reason(self):
        self.assertEqual(seed.by_reason({"exists": 5}), "")
        self.assertEqual(seed.by_reason({"exists": 2, "symlink": 1}), " By reason: symlink 1, exists 2.")

    def _run_one(self, outcome, task):
        said = []
        env = SimpleNamespace(now=lambda: 5000)
        ctx = SimpleNamespace(root=Path("/r"), now=1000, say=lambda *lines: said.extend(lines), env=lambda: env)
        with mock.patch.object(gl.gr, "supervise", return_value=outcome), mock.patch.object(gl, "_waiting_task", return_value=task), \
                mock.patch.object(gl, "_print_report", side_effect=lambda *a, **k: said.append("REPORT")), mock.patch.object(gl, "auto_publish"):
            gl._run_one(ctx, "G-0001")
        return said

    def test_the_asked_age_is_read_with_a_fresh_clock(self):
        task = {"id": "T-01", "reason": "ask", "approval": {"asked": 3000, "deadline": 3000 + 86400}}
        said = self._run_one(SimpleNamespace(state="needs owner", word="needs_owner"), task)
        self.assertIn("Asked", said[0])
        self.assertNotIn("age unknown", said[0])

    def test_a_run_that_began_nothing_dumps_no_report(self):
        said = self._run_one(SimpleNamespace(state="queued", word="waiting"), None)
        self.assertNotIn("REPORT", said)
        self.assertIn("REPORT", self._run_one(SimpleNamespace(state="in review", word="done"), None))


if __name__ == "__main__":
    unittest.main()
