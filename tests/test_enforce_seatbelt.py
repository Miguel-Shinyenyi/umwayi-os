"""G-0020-T-01: `enforce.probe` reports Seatbelt confinement as ready on darwin (umwayi/enforce.py, umwayi/seatbelt.py).

Every test passes the platform to `probe` and patches `seatbelt.start_allowed`, so the answer does not depend on the
machine the tests run on, and nothing is started. Standard library only.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import agents, enforce, seatbelt  # noqa: E402

# What probe gave before this change, for every platform family and agent kind, with confine on or off.
OLD_CLAUDE = {"environment": "unavailable", "confinement": "unavailable", "detect-after": "unavailable",
              "network": "network", "untrusted-read": "unavailable"}
OLD_OTHER = {**OLD_CLAUDE, "confinement": "broker"}
OLD_PLATFORM = {p: "platform" for p in enforce.PARTS}


def claude(confine=True):
    return agents.Agent("reviewer", "claude-code", "claude", "cli", "/tmp", confine=confine)


def kiro(confine=True):
    return agents.Agent("kirohelper", "kiro", "kiro-cli", "cli", "/tmp", confine=confine)


def allowed(answer):
    return mock.patch.object(seatbelt, "start_allowed", return_value=answer)


class DarwinReadyTests(unittest.TestCase):
    def test_confinement_is_ready_for_claude_code_with_confine_when_seatbelt_may_start(self):
        with allowed((True, "")) as m:
            got = enforce.probe(claude(True), "darwin")
        self.assertIsNone(got["confinement"])
        m.assert_called_once_with()
        for part in enforce.PARTS:
            if part != "confinement":
                self.assertEqual(got[part], OLD_CLAUDE[part], part)

    def test_the_check_shows_confinement_ready_and_the_other_parts_refused(self):
        with allowed((True, "")):
            got = enforce.probe(claude(True), "darwin")
        self.assertEqual([p for p in enforce.PARTS if got[p] is None], ["confinement"])
        self.assertTrue(all(got[p] in enforce.REASONS for p in enforce.PARTS if p != "confinement"), got)


class DarwinRefusedTests(unittest.TestCase):
    def test_start_allowed_false_keeps_a_reason(self):
        for answer in ((False, "platform"), (False, "unavailable"), (False, ""), (False, "something new")):
            with self.subTest(answer=answer), allowed(answer):
                got = enforce.probe(claude(True), "darwin")
                self.assertIsNotNone(got["confinement"])
                self.assertIn(got["confinement"], enforce.REASONS)
                self.assertTrue(got["confinement"])

    def test_start_allowed_with_a_reason_keeps_a_reason(self):
        for answer in ((True, "platform"), (True, "unavailable"), (True, "odd")):
            with self.subTest(answer=answer), allowed(answer):
                got = enforce.probe(claude(True), "darwin")
                self.assertIsNotNone(got["confinement"])
                self.assertIn(got["confinement"], enforce.REASONS)
                self.assertTrue(got["confinement"])

    def test_the_reason_of_start_allowed_is_kept_when_it_is_on_the_fixed_list(self):
        with allowed((False, "platform")):
            self.assertEqual(enforce.probe(claude(True), "darwin")["confinement"], "platform")

    def test_a_non_claude_code_agent_keeps_a_reason(self):
        for confine in (True, False):
            with self.subTest(confine=confine), allowed((True, "")):
                got = enforce.probe(kiro(confine), "darwin")
                self.assertEqual(got["confinement"], "broker")
                self.assertEqual(got, OLD_OTHER)

    def test_confine_false_keeps_a_reason(self):
        with allowed((True, "")):
            got = enforce.probe(claude(False), "darwin")
        self.assertEqual(got["confinement"], "unavailable")
        self.assertEqual(got, OLD_CLAUDE)


class OtherPlatformTests(unittest.TestCase):
    def test_linux_gives_the_same_answer_as_before(self):
        for answer in ((True, ""), (False, "platform")):
            for platform in ("linux", "linux2"):
                with self.subTest(answer=answer, platform=platform), allowed(answer) as m:
                    self.assertEqual(enforce.probe(claude(True), platform), OLD_CLAUDE)
                    self.assertEqual(enforce.probe(claude(False), platform), OLD_CLAUDE)
                    self.assertEqual(enforce.probe(kiro(True), platform), OLD_OTHER)
                    m.assert_not_called()

    def test_another_platform_gives_the_same_answer_as_before(self):
        for answer in ((True, ""), (False, "platform")):
            for platform in ("win32", "freebsd14", "cygwin"):
                with self.subTest(answer=answer, platform=platform), allowed(answer) as m:
                    for agent in (claude(True), claude(False), kiro(True)):
                        self.assertEqual(enforce.probe(agent, platform), OLD_PLATFORM)
                    m.assert_not_called()


class NothingStartedTests(unittest.TestCase):
    def test_probe_starts_no_process_and_opens_no_file(self):
        with allowed((True, "")), \
                mock.patch("subprocess.Popen", side_effect=AssertionError("a process was started")), \
                mock.patch("os.posix_spawn", side_effect=AssertionError("a process was started")), \
                mock.patch("builtins.open", side_effect=AssertionError("a file was opened")):
            for platform in ("darwin", "linux", "win32"):
                for agent in (claude(True), claude(False), kiro(True)):
                    enforce.probe(agent, platform)


if __name__ == "__main__":
    unittest.main()
