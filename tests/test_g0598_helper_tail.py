"""G-0598: a builder that ends with exit 0 and no commit leaves its last 40 output lines, redacted, in the why log."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from umwayi import goalrun, goalstate as gs, goalwhy


class Fake:
    """The parts of the run that note_fast_no_commit touches."""

    def __init__(self, root, code, reader):
        self.root, self.goal, self.task = root, "G-0001", "T-01"
        self._last_run = {"builder": (3, SimpleNamespace(code=code, reader=reader))}
        self.env = SimpleNamespace(when=lambda: "2026-12-24T00:00:00Z")
        self.said = []

    def builder_now(self):
        return "fakehelper"

    def say(self, text):
        self.said.append(text)

    def keep_why(self, lines):
        return goalrun._Run.keep_why(self, lines)


class Git:
    def status(self, root, path):
        return ["x"]


class HelperTailTests(unittest.TestCase):
    def run_note(self, code, lines):
        reader = SimpleNamespace(tail=lines[-8:], out=lines[-40:])
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gs.goal_dir(root, "G-0001", create=True)
            fake = Fake(root, code, reader)
            goalrun._Run.note_fast_no_commit(fake, Git(), root, root)
            p = goalwhy.path(root, fake.goal, fake.task)
            return p.read_text() if p.exists() else ""

    def test_exit_zero_writes_last_forty_lines_with_secrets_cut(self):
        lines = [f"line {i}" for i in range(60)]
        lines[59] = "mail me at someone@example.com key sk-abcdefghijklmnopqrstuvwxyz0123456789"
        text = self.run_note(0, lines)
        self.assertIn("ended after 3 s with exit code 0 and no commit", text)
        self.assertIn("helper output: line 20", text)
        self.assertNotIn("helper output: line 19\n", text)
        self.assertIn("helper output: line 58", text)
        self.assertNotIn("someone@example.com", text)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz0123456789", text)

    def test_other_exit_code_keeps_one_line(self):
        text = self.run_note(1, ["boom"])
        self.assertEqual(len(text.strip().splitlines()), 1)
        self.assertNotIn("helper output", text)

    def test_real_reader_keeps_forty_lines(self):
        class Pipe:
            def __iter__(self):
                return iter(())

        r = goalrun.OutputReader(Pipe())
        for i in range(60):
            r._line(f"out {i}", False)
        self.assertEqual(len(r.out), 40)
        self.assertEqual(r.out[0], "out 20")
        self.assertEqual(len(r.tail), 8)


if __name__ == "__main__":
    unittest.main()
