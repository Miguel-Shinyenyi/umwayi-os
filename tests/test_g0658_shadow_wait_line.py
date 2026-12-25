"""G-0658 (e2e30 read2 N15): in shadow mode a task that needs an answer is not "asked 1 s ago, denied in 23 h" with a command for a user
who is not there. The line says the panel answers it. Outside shadow mode the line is as before. Fakes only."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from umwayi import goal as gl

TASK = {"id": "T-01", "reason": "unclear", "approval": {"asked": 100}}
OLD = ("Goal G-0001 task T-01 needs you (unclear). Asked 1 s ago, denied in 23 h.", "Answer with: umwayi goal answer G-0001 T-01 yes   (or no)")


class WaitLine(unittest.TestCase):
    def ctx(self, shadow):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        if shadow:
            (Path(tmp.name) / "main-goal.md").write_text("# Goal\n\n## Current module\n`Shadow mode`\n", encoding="utf-8")
        return SimpleNamespace(root=Path(tmp.name))

    def test_outside_shadow_mode_the_line_is_the_old_one(self):
        got = gl._needs_you_lines(self.ctx(False), "G-0001", TASK, "Asked 1 s ago, denied in 23 h.")
        self.assertEqual(got, OLD)

    def test_in_shadow_mode_it_names_the_panel_and_gives_no_user_command(self):
        got = gl._needs_you_lines(self.ctx(True), "G-0001", TASK, "Asked 1 s ago, denied in 23 h.")
        self.assertEqual(len(got), 1, got)
        self.assertIn("answered by the panel", got[0])
        self.assertNotIn("umwayi goal answer", got[0])
        self.assertNotIn("23 h", got[0])
        self.assertFalse(got[0].startswith("Needs you"))


if __name__ == "__main__":
    unittest.main()
