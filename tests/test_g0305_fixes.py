"""The guide's G-0305 points on pull request 484, each with a test that can fail."""
from __future__ import annotations

import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import maingoal  # noqa: E402
from umwayi import agentflags, growtools  # noqa: E402


class BehindUnknownTests(unittest.TestCase):
    def test_a_root_that_cannot_say_prints_the_unknown_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            lines = []
            behind = maingoal._print_behind(Path(tmp), lines.append)
            self.assertFalse(behind)
            self.assertEqual(lines, [growtools.BEHIND_UNKNOWN_LINE])
            self.assertFalse(growtools.behind_known(tmp))

    def test_a_root_with_an_origin_main_ref_prints_nothing_when_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for cmd in (["git", "init", "-q", "-b", "main"], ["git", "-c", "user.name=t", "-c", "user.email=t@example.test",
                        "commit", "-q", "--allow-empty", "-m", "x"], ["git", "update-ref", "refs/remotes/origin/main", "HEAD"]):
                subprocess.run(cmd, cwd=root, check=True, capture_output=True)
            lines = []
            self.assertFalse(maingoal._print_behind(root, lines.append))
            self.assertEqual(lines, [])
            self.assertTrue(growtools.behind_known(root))


class FinalizeTests(unittest.TestCase):
    def test_a_failing_finalize_says_so(self):
        class Bad:
            def finalize(self):
                raise OSError("disk full")
        lines = []
        growtools.finalize_report(Bad(), lines.append)
        self.assertEqual(lines, [growtools.FINALIZE_LINE])

    def test_a_sink_that_failed_to_write_says_so(self):
        class Failed:
            failed = True

            def finalize(self):
                return None
        lines = []
        growtools.finalize_report(Failed(), lines.append)
        self.assertEqual(lines, [growtools.FINALIZE_LINE])

    def test_a_good_sink_says_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            sink = growtools.SaveAsks(Path(tmp) / "asks", "2026-12-17")
            lines = []
            growtools.finalize_report(sink, lines.append)
            self.assertEqual(lines, [])


class PrivateAsksTests(unittest.TestCase):
    def test_the_folder_is_700_and_the_files_are_600(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "asks"
            sink = growtools.SaveAsks(folder, "2026-12-17")
            sink.record("guide", "g", "a prompt", "a reply")
            sink.finalize()
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
            for f in folder.iterdir():
                self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600, f.name)

    def test_a_planted_key_in_an_ask_is_saved_only_under_the_folder(self):
        key = "sk-" + "planted" + "-" + "x" * 20
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "asks"
            sink = growtools.SaveAsks(folder, "2026-12-17")
            sink.record("guide", "g", "prompt with " + key, "reply")
            sink.finalize()
            found = [p for p in Path(tmp).rglob("*") if p.is_file() and key in p.read_text(encoding="utf-8")]
            self.assertTrue(found)
            for p in found:
                self.assertEqual(folder, p.parent)


class SchemaFileTests(unittest.TestCase):
    def test_the_schema_file_sits_in_the_roots_private_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(agentflags.write_schema_temp({"a": 1}, tmp))
            try:
                self.assertEqual(path.parent, Path(tmp) / ".umwayi" / "tmp")
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            finally:
                os.unlink(path)

    def test_without_a_root_it_is_an_os_temp_file(self):
        path = Path(agentflags.write_schema_temp({"a": 1}))
        try:
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        finally:
            os.unlink(path)


class ProfileLineTests(unittest.TestCase):
    def test_the_unchecked_profile_is_said_once(self):
        agentflags._PROFILE_SAID.clear()
        buf = io.StringIO()
        with redirect_stderr(buf):
            self.assertEqual(agentflags.muse_profile_argv("review-only"), ["--permission-profile", "review-only"])
            agentflags.muse_profile_argv("review-only")
        self.assertEqual(buf.getvalue().count("is not checked against Muse's own list"), 1)


class AuditWordingTests(unittest.TestCase):
    def test_the_audit_says_not_found_in_code_and_not_unread(self):
        text = (REPO / "tools" / "config_audit.py").read_text(encoding="utf-8")
        self.assertIn("keys not found in code", text)
        self.assertNotIn('"unread: %d"', text)


if __name__ == "__main__":
    unittest.main()
