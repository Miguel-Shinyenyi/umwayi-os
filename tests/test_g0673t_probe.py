"""G-0673t: the Copilot check line of a slice start: facts only (exit code, line count, a yes or no, a file count). Fakes only, no network."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from types import SimpleNamespace

from deploy import container


def fake_run(code, text, seen):
    def run(argv, **kw):
        seen.append((argv, kw))
        return subprocess.CompletedProcess(argv, code, stdout=text.encode(), stderr=b"")
    return run


class CopilotCheckTests(unittest.TestCase):
    def check(self, code=3, text="", environ=None, marked=(), which=lambda c: "/usr/bin/copilot", files=2):
        seen = []
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(home, ".copilot"))
            for n in range(files):
                open(os.path.join(home, ".copilot", f"f{n}"), "w").close()
            project = SimpleNamespace(id="toy", user="u", home=home)
            line = container.copilot_check(project, {"UMWAYI_PROBE": "1", **(environ or {})}, which, marked, runner=fake_run(code, text, seen))
        return line, seen

    def test_the_line_has_only_facts(self):
        line, seen = self.check(3, "Error: not authenticated\nsecretvalue\n")
        self.assertEqual(line, "Copilot check in this slice: exit 3, 2 output lines, says not authenticated yes, login files copied 2, first line: Error: not authenticated")  # G-0677r: on purpose, the scrubbed first line ends the line
        self.assertNotIn("secretvalue", line)
        argv, kw = seen[0]
        self.assertEqual(argv[-4:], ["/usr/bin/copilot", "-p", "hi", "--no-auto-update"])
        self.assertEqual(kw["timeout"], 60)

    def test_zero_output_and_no_phrase(self):
        line, _ = self.check(3, "", files=0)
        self.assertEqual(line, "Copilot check in this slice: exit 3, 0 output lines, says not authenticated no, login files copied 0")

    def test_a_probe_marked_not_signed_in_is_still_checked(self):
        line, seen = self.check(marked=("copilot",))
        self.assertTrue(line.startswith("Copilot check in this slice: exit 3"))
        self.assertEqual(len(seen), 1)

    def test_skipped_when_absent_probing_off_or_refused(self):
        self.assertEqual(self.check(which=lambda c: None)[0], "")
        self.assertEqual(self.check(environ={"UMWAYI_PROBE": "0"})[0], "")
        line, seen = self.check(environ={container.REFUSED_ENV: "copilot=symlink"})
        self.assertEqual((line, seen), ("", []))

    def test_a_failing_run_says_nothing(self):
        def boom(argv, **kw):
            raise ValueError("x")
        project = SimpleNamespace(id="toy", user="u", home="/nonexistent")
        self.assertEqual(container.copilot_check(project, {"UMWAYI_PROBE": "1"}, lambda c: "/c", (), runner=boom), "")

    def test_the_slice_start_prints_the_line_once(self):
        src = __import__("pathlib").Path(container.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count("cop = copilot_check("), 1)


if __name__ == "__main__":
    unittest.main()
