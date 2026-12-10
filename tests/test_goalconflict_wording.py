"""G-0094-T-01: the conflict step reads both wordings of a unittest check, and the planning prompt states check 1.

Standard library only. No AI helper, no file, no process.
"""

import sys
import unittest

from umwayi import goalconflict as gc
from umwayi import goalrun as gr

ARGV = [sys.executable, "-B", "-m", "unittest", "tests.a"]


class CheckWordings(unittest.TestCase):
    def test_exits_0_is_read_with_and_without_a_full_stop(self):
        for end in ("", "."):
            with self.subTest(end=end):
                self.assertEqual(gc.check_argvs(["The command python3 -m unittest tests.a exits 0" + end]), [ARGV])

    def test_passes_is_still_read_with_and_without_a_full_stop(self):
        for end in ("", "."):
            with self.subTest(end=end):
                self.assertEqual(gc.check_argvs(["python3 -m unittest tests.a passes" + end]), [ARGV])

    def test_other_wordings_give_no_test(self):
        for text in ("The command python3 -m unittest tests.a exits 1",
                     "The command python3 -m unittest tests.a passes",
                     "The command python3 -m unittest tests.a exits 0 on the branch",
                     "The command python3 -m unittest tests.a exits 0 and prints OK.",
                     "python3 -m unittest tests.a exits 0",
                     "The command python3 -m unittest exits 0",
                     "Run The command python3 -m unittest tests.a exits 0"):
            with self.subTest(text=text):
                self.assertEqual(gc.check_argvs([text]), [])


class PlanningPrompt(unittest.TestCase):
    def test_prompt_states_the_wording_of_check_1(self):
        prompt = " ".join(gr.planning_prompt("Build the thing in small steps.", "0123456789abcdef").split())
        self.assertIn("check 1 is worded exactly python3 -m unittest tests.MODULE passes", prompt)

    def test_the_stated_wording_is_one_the_conflict_step_reads(self):
        self.assertEqual(gc.check_argvs(["python3 -m unittest tests.MODULE passes"]), [ARGV[:-1] + ["tests.MODULE"]])


if __name__ == "__main__":
    unittest.main()
