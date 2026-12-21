"""G-0389: `agent check` of a route platform agent ends in a run line, never a chat line, so the gate of a goal run passes.

Found by hand on 2026-12-21: `agent check u-copilot` raised "a route platform takes no chat" after every check passed, because the
check fell through to the chat branch. A gate that raises ends a goal run as agent_cannot_be_gated, with no reason line."""
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import agents


class RouteCheckTests(unittest.TestCase):
    def setUp(self):
        self.bin = Path(tempfile.mkdtemp())
        self.work = tempfile.mkdtemp()
        self.root = Path(tempfile.mkdtemp())
        for p in (self.bin, Path(self.work), self.root):
            self.addCleanup(lambda p=p: __import__("shutil").rmtree(p, ignore_errors=True))
        prog = self.bin / "copilot"
        prog.write_text(f"#!{sys.executable}\nprint('GitHub Copilot CLI 1.0.128.')\n", encoding="utf-8")
        prog.chmod(prog.stat().st_mode | stat.S_IXUSR)

    def check(self, platform, command):
        (self.root / "agents.yaml").write_text(
            "agents:\n  - name: u-x\n    platform: %s\n    command: %s\n    workdir: %s\n    timeout_minutes: 10\n"
            % (platform, command, self.work), encoding="utf-8")
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            return agents.check_agent(self.root, "u-x")

    def test_a_built_route_agent_ends_in_a_run_line_and_gated(self):
        result = self.check("copilot", "copilot")
        self.assertEqual(result.code, 0)
        text = "\n".join(result.lines)
        self.assertIn("run would start:", text)
        self.assertNotIn("chat would start", text)
        self.assertIn("Gated: the checks of copilot agent u-x passed.", text)

    def test_an_unbuilt_route_agent_is_not_gated_with_its_fixed_word(self):
        result = self.check("auggie", "auggie")  # G-0391: gemini is TRIAL now; auggie has no session shape
        self.assertEqual(result.code, 2)
        self.assertIn("not built yet", "\n".join(result.lines))


if __name__ == "__main__":
    unittest.main()
