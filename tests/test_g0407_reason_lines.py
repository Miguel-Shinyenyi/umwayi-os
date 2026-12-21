"""G-0407 (owner's Modal run 9, 2026-12-21): a failed probe turn must show a reason the owner can use. Hermes printed its query
back and nothing else that looked like an error, and the old picker showed the FIRST line. Vibe showed a bare `exit 1`.
The picker now prefers the last error line, else the LAST line, and a failed exit is never bare. The scrub is unchanged."""
import unittest

from deploy import container


class ReasonLineTests(unittest.TestCase):
    def test_an_error_line_after_the_echoed_query_wins(self):
        text = "Query: Reply with the single word: ready\nError: provider not configured\n"
        self.assertEqual(container.turn_reason(1, False, text), "exit 1: Error: provider not configured")

    def test_with_no_error_word_the_last_line_shows_not_the_first(self):
        text = "Query: Reply with the single word: ready\nSession started\nbye\n"
        self.assertEqual(container.turn_reason(1, False, text), "exit 1: bye")

    def test_a_failed_exit_with_no_text_says_no_output(self):
        self.assertEqual(container.turn_reason(1, False, ""), "exit 1: no output")
        self.assertEqual(container.turn_reason(2, False, "  \n"), "exit 2: no output")
        self.assertEqual(container.turn_reason(0, False, ""), "exit 0: empty output")

    def test_text_that_the_scrub_removes_entirely_is_still_said(self):
        self.assertEqual(container.turn_reason(1, False, "{}[]{}[]<>~~~~~~"), "exit 1: no line left after the scrub")

    def test_a_timeout_and_a_fault_are_unchanged(self):
        self.assertEqual(container.turn_reason(None, True, ""), "timed out")
        self.assertEqual(container.turn_reason(None, False, "", "OSError"), "fault OSError")

    def test_an_email_a_long_token_and_a_url_query_are_scrubbed_in_the_line(self):
        token = "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"
        text = f"Error: the provider denied the request, sign in again, {token} someone@example.test https://x.example.test/cb?code={token}\n"
        line = container.turn_reason(1, False, text)
        self.assertNotIn("someone@example.test", line)
        self.assertNotIn(token, line)
        self.assertNotIn("?code", line)
        self.assertIn("Error", line)


if __name__ == "__main__":
    unittest.main()
