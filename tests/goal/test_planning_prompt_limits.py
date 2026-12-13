"""G-0023-T-01: the planning prompt states the length limit and the full stop rule of a task goal and a check, and what it
states agrees with the parser (goalpacket._text_ok).

Standard library only. No AI helper, no file, no process.
"""

import inspect
import re
import unittest
from unittest import mock

from umwayi import goalpacket as gp
from umwayi import goalrun as gr

NONCE = "0123456789abcdef"


def prompt():
    return " ".join(gr.planning_prompt("Build the thing in small steps.", NONCE).split())


def sized(n, end="."):
    """A one-sentence text of exactly `n` characters that ends with `end`."""
    text = ("The check passes" + " ok" * n)[:n - len(end)] + end
    assert len(text) == n, (n, len(text))
    return text


class PromptStatesTheLimits(unittest.TestCase):
    def test_goal_and_check_are_one_sentence_of_the_limits(self):
        p = prompt()
        self.assertIn(f"each task goal and each acceptance check as one sentence of {gp.TEXT_MIN} to {gp.TEXT_MAX} characters",
                      p)

    def test_full_stop_followed_by_more_text_is_a_second_sentence(self):
        p = prompt()
        self.assertIn("full stop", p)
        self.assertIn("followed by more text counts as a second sentence", p)
        self.assertIn("never put a quoted sentence that ends in a full stop inside a goal or a check", p)

    def test_longer_goal_or_check_is_refused(self):
        self.assertIn(f"A plan with a goal or a check longer than {gp.TEXT_MAX} characters", prompt())
        self.assertRegex(prompt(), r"longer than \d+ characters.*is refused\.")

    def test_limits_follow_the_constants(self):
        with mock.patch.object(gp, "TEXT_MIN", 13), mock.patch.object(gp, "TEXT_MAX", 177):
            p = prompt()
        self.assertIn("one sentence of 13 to 177 characters", p)
        self.assertIn("longer than 177 characters", p)
        self.assertNotIn(f"{gp.TEXT_MIN} to {gp.TEXT_MAX}", p)

    def test_limits_are_not_typed_as_numbers_in_the_source(self):
        src = inspect.getsource(gr.planning_prompt) + inspect.getsource(gr._planning_text)  # the text is the second
        self.assertIn("gp.TEXT_MIN", src)
        self.assertIn("gp.TEXT_MAX", src)
        self.assertNotRegex(src, rf"\b({gp.TEXT_MIN}|{gp.TEXT_MAX})\b")


class PromptAgreesWithTheParser(unittest.TestCase):
    def stated(self):
        m = re.search(r"one sentence of (\d+) to (\d+) characters", prompt())
        self.assertIsNotNone(m)
        return int(m.group(1)), int(m.group(2))

    def test_texts_at_the_limits_pass(self):
        low, high = self.stated()
        self.assertTrue(gp._text_ok(sized(low)))
        self.assertTrue(gp._text_ok(sized(high)))

    def test_texts_just_past_the_limits_are_refused(self):
        low, high = self.stated()
        self.assertFalse(gp._text_ok(sized(low - 1)))
        self.assertFalse(gp._text_ok(sized(high + 1)))

    def test_full_stop_rule_agrees_with_the_parser(self):
        low, high = self.stated()
        self.assertTrue(gp._text_ok(sized(high, end=".")))  # a full stop at the end is one sentence
        two = "The tool runs. It then stops cleanly"
        self.assertTrue(low <= len(two) <= high)
        self.assertFalse(gp._text_ok(two))
        quoted = "The log says 'Saved. Bye' at the end"
        self.assertTrue(low <= len(quoted) <= high)
        self.assertFalse(gp._text_ok(quoted))
        # the prompt is stricter than the parser here: a closing mark right after the full stop is not refused today
        closed = 'The tool prints "Done." and then exits'
        self.assertTrue(gp._text_ok(closed))
        # at the upper limit and just past it, a second sentence is refused either way
        second = " More text"
        at = sized(high - len(second)) + second
        self.assertEqual(len(at), high)
        self.assertFalse(gp._text_ok(at))
        self.assertFalse(gp._text_ok(at + "x"))


if __name__ == "__main__":
    unittest.main()
