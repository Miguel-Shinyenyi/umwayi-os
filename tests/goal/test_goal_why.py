"""No failure without its why (owner, 2026-12-11): the helper's line is kept for the owner, a failed task gets a queue
row, and a fix try is told why when no check failed."""
import os
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs, runsupport as rs
from tests.goal import test_goalrun as tr  # as a module, so its test classes do not run again
from umwayi import goalfix, goalrun as gr, goalwhy


class WhyTests(tr.StartCase):
    def go(self, tester, check=None):
        goal = self.approved(1)
        scripts = [{"steps": rs.builder_steps(), "spend": 3}, tester] + ([check] if check else [])
        return goal, self.run_task(goal, "T-01", scripts)

    def why(self, goal):
        return goalwhy.path(self.root, goal, "T-01").read_text(encoding="utf-8")

    def test_a_guide_rejection_keeps_its_reason_for_the_owner_only(self):
        goal, out = self.go({"steps": rs.tester_steps()}, {"steps": rs.check_steps("reject")})
        self.assertEqual(out.reason, "rejected")
        self.assertIn("guide reject: Looks right to me.", self.why(goal))
        self.assertEqual(os.stat(goalwhy.path(self.root, goal, "T-01")).st_mode & 0o777, 0o600)
        self.assertNotIn("Looks right to me.", (self.root / "LOGBOOK.md").read_text())
        self.assertNotIn("Looks right to me.", (self.root / "queue.md").read_text())

    def test_a_failed_check_keeps_the_testers_evidence(self):
        goal, out = self.go({"steps": rs.tester_steps(("fail",))})
        self.assertIn("tester check 1 fail: Looked at check 1 closely.", self.why(goal))

    def test_an_accepted_task_has_no_why_file(self):
        goal, out = self.go({"steps": rs.tester_steps()}, {"steps": rs.check_steps()})
        self.assertEqual(out.state, "in review")
        self.assertFalse(goalwhy.there(self.root, goal, "T-01"))

    def test_a_failed_task_gets_one_row_with_its_cause(self):
        goal, out = self.go({"steps": rs.tester_steps()}, {"steps": rs.check_steps("reject")})
        rows = [r for r in self.rows() if "failed and waits" in r.title]
        self.assertEqual([r.title for r in rows], [f"Goal {goal} task T-01 failed and waits for another try"])
        self.assertIn("Cause: guide_rejected.", rows[0].recommendation)

    def test_a_secret_in_the_reason_is_not_kept(self):
        goal = self.approved(1)
        goalwhy.write(self.root, goal, "T-01", "2026-12-11", ["the key sk-ant-api03-" + "a" * 40 + "\x1b[31m"])
        text = self.why(goal)
        self.assertNotIn("a" * 40, text)
        self.assertNotIn("\x1b", text)

    def test_a_reason_that_cannot_be_written_is_said(self):
        with mock.patch.object(goalwhy, "write", lambda *a: False):
            goal, out = self.go({"steps": rs.tester_steps()}, {"steps": rs.check_steps("reject")})
        self.assertEqual(out.reason, "rejected")
        self.assertTrue(any("could not be written" in line for line in self.out))


class ShownTests(cs.CmdCase):
    def test_status_and_report_give_the_path_and_not_the_words(self):
        goal = self.g_approved()
        self.call("run", goal, scripts=[{"steps": rs.builder_steps(goal), "spend": 3}, {"steps": rs.tester_steps()},
                                        {"steps": rs.check_steps("reject")}])
        for command in (("status", goal), ("report", goal)):
            del self.out[:]
            self.assertEqual(self.call(*command), 0, self.err)
            text = "\n".join(self.out)
            if command[0] == "report":
                text += (self.root / ".umwayi" / "goals" / goal / "report.md").read_text()
            self.assertIn(f".umwayi/goals/{goal}/T-01.why.log", text)
            self.assertNotIn("Looks right to me", text)


class WhySentenceTests(unittest.TestCase):
    def test_a_rejection_names_the_word_and_the_checks(self):
        events = [{"kind": "guide_check", "data": {"verdict": "reject", "why": "tests", "checks": [5, 2]}}]
        line = goalfix.why_sentence("rejected", events)
        self.assertIn("rejected the work about check 2, 5 (why word: tests)", line)

    def test_another_failure_names_the_reason_word(self):
        self.assertIn("reason word scope", goalfix.why_sentence("scope", []))

    def test_nothing_known_is_none(self):
        self.assertIsNone(goalfix.why_sentence("tests", []))

    def test_the_prompt_of_the_fix_try_says_it(self):
        packet = tr.PromptTests.PACKET
        fix = {"try_n": 1, "checks": [], "finish": goalfix.FINISH_TEXT, "why": goalfix.why_sentence("scope", [])}
        prompt = gr.fix_builder_prompt(packet, fix, "G-0001", "T-01", "umwayi/g-0001-t-01", "2026-12-11", "n" * 16)
        self.assertIn("reason word scope", prompt)


if __name__ == "__main__":
    unittest.main()
