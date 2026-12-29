"""Q-1879 (e2e51 lines 391 to 393, 402, 415: exit 2 after 695 s of vibe-build printed three guessed causes and umwayi's own `Session:` line as the helper's
last line). Fixed words only; real `exit_cause_lines` with a planted root."""
import tempfile
import unittest

from umwayi import goalfix as gf, refusalnote


class Words(unittest.TestCase):
    def test_a_known_exit_cause_names_that_cause_not_the_list_of_guesses(self):
        line = refusalnote.describe("u-vibe-build", "vibe", "agent_exit_2", 2, "x", why="usage_limit")
        self.assertIn("exit code 2 (a usage limit of the helper), exit cause: usage_limit", line)
        self.assertNotIn("lost broker", line)
        self.assertNotIn("guard stop", line)

    def test_the_helpers_own_code_is_named(self):
        line = refusalnote.describe("u-vibe-build", "vibe", "agent_exit_2", 2, None, why="helper_exit_127")
        self.assertIn("exit code 2 (the helper itself ended with exit code 127), exit cause: helper_exit_127", line)
        self.assertIn("signal 9", refusalnote.why_words("helper_signal_9"))

    def test_no_known_cause_says_so_in_place_of_a_list(self):
        line = refusalnote.describe("u-vibe-build", "vibe", "agent_exit_2", 2, None, why="unknown_exit_2")
        self.assertIn("no line of umwayi or of the helper names the cause", line)
        self.assertNotIn("lost broker", line)

    def test_a_plan_refusal_with_no_why_keeps_its_words(self):
        line = refusalnote.describe("u-guide", "claude-code", "builder", 2)
        self.assertIn(refusalnote.EXIT_WORDS[("", 2)], line)

    def test_own_lines_are_umwayis(self):
        self.assertTrue(refusalnote.own_line("Session: u-vibe-build new, orientation full (3.1 KB)"))
        self.assertTrue(refusalnote.own_line("Budget: run a settled"))
        self.assertFalse(refusalnote.own_line("Error: model not found"))


class Lines(unittest.TestCase):
    def test_the_session_line_is_never_the_last_line(self):
        tail = ["Error: tool call failed: no such file", "Session: u-vibe-build resumed, no orientation needed", "Budget: run r1 settled, 3 UU"]
        root = tempfile.mkdtemp()
        got = gf.exit_cause_lines(root, "G-0001", "T-01", "builder", "u-vibe-build", "agent_exit_2", 2, tail)
        self.assertEqual(len(got), 1, got)
        self.assertIn("last line: Error: tool call failed", got[0])
        self.assertNotIn("Session:", got[0])


if __name__ == "__main__":
    unittest.main()
