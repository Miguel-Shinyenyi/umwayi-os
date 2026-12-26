"""G-0705k (E37-16, e2e37 10:53 to 10:54): u-codex rejected three queue votes with no reason, each counted as unclear (G-0702d, kept), and the
silent streak then put it out for one hour although it had answered. A reject without a reason stays unclear, but it is not a silent run:
no streak, no limit mark. Fakes only."""
import tempfile
import time
import unittest

from deploy import judgelimit, judgelog, judgeslice
from tests.test_g0415_judge_why import Fake, line, prompt
from tests.test_g0702d_judge_reason_clock import UNSAFE

N_SILENT = ""


class ReasonlessBenchTests(unittest.TestCase):
    def log(self, fake):
        self.lines = []
        return judgelog.JudgeLog(self.lines.append, inner=fake, clock=time.monotonic)

    def test_the_reasonless_reject_is_still_unclear_and_the_judge_is_not_benched(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        log = self.log(Fake([line(UNSAFE), line(UNSAFE)]))
        out = log.run(root, "u-codex", prompt())
        self.assertEqual(out, "", "no reject reaches the vote")
        self.assertTrue(any("reject without a reason, counted as unclear" in x for x in self.lines), self.lines)
        self.assertEqual(judgeslice._silent_read(root).get("u-codex", 0), 0)

    def test_three_in_a_row_give_no_out_for_one_hour_line_and_no_limit_mark(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        self.lines = []
        for _ in range(3):
            log = judgelog.JudgeLog(self.lines.append, inner=Fake([line(UNSAFE), line(UNSAFE)]), clock=time.monotonic)
            log.run(root, "u-codex", prompt())
        self.assertEqual(sum("counted as unclear" in x for x in self.lines), 3, self.lines)
        self.assertFalse(any("out for one hour" in x for x in self.lines), self.lines)
        self.assertNotIn("u-codex", judgelimit.out_today(root))
        self.assertEqual(judgeslice._silent_read(root).get("u-codex", 0), 0)

    def test_a_judge_that_really_answers_nothing_is_still_benched_after_three(self):
        root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        self.lines = []
        for _ in range(3):
            log = judgelog.JudgeLog(self.lines.append, inner=Fake(["", "", ""]), clock=time.monotonic)
            log.run(root, "u-codex", prompt())
        self.assertTrue(any("out for one hour" in x for x in self.lines), self.lines)


if __name__ == "__main__":
    unittest.main()
