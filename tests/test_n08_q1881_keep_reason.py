"""Q-1881 (e2e51 lines 264, 266: a judge reply that already named a reason word was asked again for a reason, and the second reply had none).
Fakes only, as in tests/test_g0702d_judge_reason_clock.py."""
import time
import unittest

from deploy import judgelog
from tests.test_g0415_judge_why import Fake, N, line, prompt
from umwayi import panel

NAMED = {"verdict": "reject", "codes": ["unsafe"], "line": "it would push to main"}
BARE = {"verdict": "reject", "codes": ["unsafe"], "line": "not safe"}


class KeepReason(unittest.TestCase):
    def log(self, fake):
        self.lines = []
        return judgelog.JudgeLog(self.lines.append, inner=fake, clock=time.monotonic)

    def test_a_reply_whose_verdict_line_names_a_reason_word_is_asked_once_and_counts(self):
        fake = Fake([line(NAMED), line(BARE)])
        out = self.log(fake).run("/nowhere", "u-codex", prompt())
        self.assertEqual(len(fake.prompts), 1, "no second ask for a reason")
        self.assertEqual(panel.parse_verdict(out, N).verdict, "reject")
        self.assertFalse(any("without a reason" in x for x in self.lines), self.lines)

    def test_the_first_reason_word_is_the_one_in_the_log(self):
        v = panel.parse_verdict(line(NAMED), N)
        self.assertEqual(judgelog.carried_reason(v), "it would push to main")
        self.assertEqual(judgelog.carried_reason(panel.parse_verdict(line(BARE), N)), "")
        self.assertEqual(judgelog.carried_reason(None), "")

    def test_a_reply_with_no_reason_is_still_asked_once(self):
        fake = Fake([line(BARE), line(BARE)])
        out = self.log(fake).run("/nowhere", "u-codex", prompt())
        self.assertEqual(len(fake.prompts), 2)
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
