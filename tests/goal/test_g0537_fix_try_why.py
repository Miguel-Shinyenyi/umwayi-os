"""G-0537: the line after `Fix try N of task T of goal G failed (WORD)` says WHICH check failed (number, the plan's check text and the last
line of the tester's evidence, both scrubbed and cut to 120 characters). Real fix tries through `goal fix --run` with fake agents."""
import unittest

from tests.goal import runsupport as rs
from tests.goal import test_goal_fix_run_cmd as base
from tests.goal.test_fix_try_runner import fix_builder
from umwayi import goalrun as gr

T1 = "T-01"
SECRET = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"


def failing_with(n, evidence):
    checks = [{"n": 1, "verdict": "fail", "evidence": evidence}]
    return [{"steps": fix_builder(n), "spend": 1}, {"steps": [{"result": "UMWAYI-RESULT", "body": {"checks": checks}}], "spend": 1}]


class FixTryWhy(base.RunCmdCase):
    def lines(self):
        return [x for x in self.said if x.startswith("Fix try ")]

    def test_the_line_names_the_check_its_text_and_the_last_output_line(self):
        goal = self.failed_task()
        evidence = "first part of the output " + "ab " * 60 + " " + SECRET + " AssertionError: 3 != 4 in test_it"
        self.assertEqual(self.cmd(goal, failing_with(1, evidence)), 0, self.warned)
        got = self.lines()
        self.assertEqual(len(got), 2, got)
        self.assertTrue(got[0].startswith(f"Fix try 1 of task {T1} of goal {goal} failed (check_failed)."), got)
        why = got[1]
        self.assertTrue(why.startswith(f"Fix try 1 of task {T1} of goal {goal}: check 1 failed: Check number 1"), why)
        self.assertTrue(why.endswith("AssertionError: 3 != 4 in test_it"), why)
        self.assertIn("; its output ended: ...", why)
        self.assertNotIn("first part", why)
        self.assertNotIn(SECRET, why)
        self.assertLessEqual(len(why), len(f"Fix try 1 of task {T1} of goal {goal}: check 1 failed: ") + 120 + len("; its output ended: ") + 120)
        # the old first line and the Read line are kept, in this order
        self.assertLess(self.said.index(got[0]), self.said.index(got[1]))
        self.assertTrue(self.said[self.said.index(got[1]) + 1].startswith("Read it with: umwayi goal fix"), self.said)

    def test_the_third_try_prints_the_line_after_the_cap_warning(self):
        goal = self.failed_task()
        for n in (1, 2):
            self.cmd(goal, failing_with(n, "boom one"))
        self.assertEqual(self.cmd(goal, failing_with(3, "boom three")), 3)
        why = [x for x in self.warned if "check 1 failed:" in x]
        self.assertEqual(len(why), 1, self.warned)
        self.assertIn("its output ended: boom three", why[0])
        self.assertLess(self.warned.index(why[0]), len(self.warned))
        self.assertTrue(self.warned[0].startswith("Fix try 3 of task"), self.warned)


class NoteUnits(unittest.TestCase):
    def test_fail_note_scrubs_cuts_and_skips_unknown_numbers(self):
        checks = ["Run python3 -m unittest tests.test_x and it passes. " + "y" * 200, "second"]
        note = gr.fail_note(checks, [(9, "ignored"), (1, "a\n\nlast line with /Users/someone/secret/file\n")])
        self.assertTrue(note.startswith("check 1 failed: Run python3 -m unittest"), note)
        self.assertIn("its output ended: last line with <path>", note)
        self.assertLessEqual(len(note.split("; its output ended: ")[0]), len("check 1 failed: ") + gr.NOTE_MAX)
        self.assertEqual(gr.fail_note(checks, []), "")
        self.assertEqual(gr.fail_note(checks, [(0, "x"), (3, "x")]), "")
        self.assertEqual(gr.fail_note(checks, [(2, "")]), "check 2 failed: second")


if __name__ == "__main__":
    unittest.main()
