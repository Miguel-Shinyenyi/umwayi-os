"""G-0429 (e2e three): `Orientation: warm up failed for u-hermes` gave no reason. The cause: u-hermes is a reader and hermes has no
read only words, so its start raises ValueError, which the catch all printed without a word. Now a reader of such a CLI is skipped
with a fixed line, and any other fault names its exception class."""
import unittest

from umwayi import orient, routeplatform
from tests.test_g0338_orient import agent


class OrientReasonTests(unittest.TestCase):
    def test_fault_word_is_a_class_name_or_other(self):
        self.assertEqual(orient.fault_word(ValueError("secret text")), "ValueError")

        class Odd(Exception):
            pass
        Odd.__name__ = "not a name!"
        self.assertEqual(orient.fault_word(Odd("x")), "other")

    def test_the_fault_line_has_no_exception_text(self):
        line = orient.LINE_WARM_FAULT % ("u-x", orient.fault_word(RuntimeError("sk-abc123 token")))
        self.assertNotIn("sk-", line)
        self.assertIn("(fault RuntimeError)", line)

    def test_a_reader_of_hermes_is_skipped_with_a_fixed_line(self):
        self.assertIsNotNone(routeplatform.reader_refusal("hermes"))
        lines = []

        def run(name, text):
            raise AssertionError("a reader of hermes must never start")
        reader = agent(name="u-hermes", platform="hermes")
        words = orient.warm("/nonexistent", [reader], run, go=True, out=lines.append, now=1)
        self.assertEqual(words, ["skipped"])
        self.assertEqual(lines, [orient.LINE_WARM_READER % "u-hermes"])

    def test_the_helper_check(self):
        self.assertTrue(orient.reader_without_words(agent(name="a", platform="hermes")))
        self.assertTrue(orient.reader_without_words(agent(name="a", platform="amp")))
        self.assertFalse(orient.reader_without_words(agent(name="a", platform="hermes", writes=True)))
        self.assertFalse(orient.reader_without_words(agent(name="a", platform="copilot")))
        self.assertFalse(orient.reader_without_words(agent(name="a", platform="claude-code")))


if __name__ == "__main__":
    unittest.main()
