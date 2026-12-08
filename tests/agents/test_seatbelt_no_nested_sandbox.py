"""On a Seatbelt start umwayi does not also turn on Claude Code's own sandbox (enforced run 4b, 2026-12-08): macOS refuses a sandbox
inside a sandbox, and Claude Code's sandbox wraps each shell command in one with no unsandboxed fallback, so every shell command of a
confined helper failed. Elsewhere the B1 sandbox settings are passed as before."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from umwayi import agents, seatbelt as sb


class NoNestedSandboxTests(unittest.TestCase):
    def setUp(self):
        self.cls = next(c for c in vars(agents).values() if isinstance(c, type) and hasattr(c, "_sandbox"))

    def decide(self, confine, seat, scrub=True, platform="claude-code"):
        obj = SimpleNamespace(agent=SimpleNamespace(platform=platform, confine=confine, name="a"), mode=agents.RUN, root="/r",
                              clock=lambda: "2026-12-08")
        with mock.patch.object(agents, "seatbelt_start_here", lambda: seat), \
                mock.patch.object(agents, "scrub_applies", lambda root, name, today: scrub):
            return self.cls._sandbox(obj)

    def test_a_seatbelt_start_passes_no_inner_sandbox(self):
        self.assertFalse(self.decide(confine=True, seat=True))

    def test_every_other_enforced_claude_code_start_keeps_it(self):
        self.assertTrue(self.decide(confine=False, seat=True))
        self.assertTrue(self.decide(confine=True, seat=False))  # Linux with Landlock, or a Mac before the check
        self.assertFalse(self.decide(confine=False, seat=False, scrub=False))  # cooperative: as before
        self.assertFalse(self.decide(confine=False, seat=False, platform="kiro"))


@unittest.skipUnless(sys.platform == "darwin" and sb.available(), "a Mac with sandbox-exec")
class NestedSandboxIsRefusedTests(unittest.TestCase):
    def test_macos_refuses_a_sandbox_inside_the_profile(self):
        top = tempfile.mkdtemp(prefix="umwayi-nest-")
        self.addCleanup(shutil.rmtree, top, True)
        argv = sb.argv(sb.SYSTEM_READ, (os.path.realpath(top),),
                       [sb.SANDBOX_EXEC, "-p", "(version 1)(allow default)", "/bin/echo", "inner"])
        p = subprocess.run(argv, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("sandbox_apply", p.stderr)


if __name__ == "__main__":
    unittest.main()
