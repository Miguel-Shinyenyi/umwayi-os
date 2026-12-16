"""G-0283-T-01: a plan with a check that only the task's own live run could answer is refused (word `unrunnable`), and
the guide is told so in its prompt and in the hint about a refused plan.

Standard library only. No AI helper, no file, no process.
"""

import json
import unittest

from umwayi import goalpacket as gp
from umwayi import goalrun as gr

LIVE = "The task reaches review without spending another planning run"
PLAIN = "Check number 1 of the piece can be answered pass or fail."


def task(check):
    return {"goal": "Do the numbered piece of work number 1 now.", "context": [], "checks": [PLAIN, check], "size": 40,
            "files": ["docs/goals.md"]}


def plan(*checks):
    return json.dumps({"tasks": [task(c) for c in checks]}).encode()


class Refused(unittest.TestCase):
    def test_the_check_about_reaching_review_is_refused(self):
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(plan(LIVE))
        self.assertEqual((cm.exception.word, cm.exception.index), ("unrunnable", 1))

    def test_only_the_second_task_has_it(self):
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(plan(PLAIN, LIVE))
        self.assertEqual((cm.exception.word, cm.exception.index), ("unrunnable", 2))
        self.assertNotIn(LIVE, str(cm.exception))
        self.assertNotIn("another planning run", str(cm.exception))

    def test_other_wordings_about_the_own_run(self):
        for check in ("This task is merged without a fix try", "The goal gets to review on its first build.",
                      "The task's own run finishes without asking the owner.", "This run ends in review.",
                      "the task needs no fix try"):
            self.assertTrue(gp.unrunnable_check(check), check)


class Accepted(unittest.TestCase):
    def test_a_test_can_answer_it(self):
        check = "A test shows that a task reaches review"
        self.assertEqual(len(gp.parse_plan(plan(check))), 1)

    def test_ordinary_checks(self):
        for check in ("python3 -m unittest tests.goal.test_plan_unrunnable_check passes",
                      "The file docs/goals.md says that a task reaches review after its checks pass.",
                      "The page lists the tasks in review with their pull request numbers.",
                      "The task list on the page shows each task that is in review.",
                      "The task card names the files the builder may change.",
                      "The run command prints the number of tasks in review."):
            self.assertFalse(gp.unrunnable_check(check), check)
            self.assertEqual(len(gp.parse_plan(plan(check))), 1, check)


class GuideIsTold(unittest.TestCase):
    def test_refusal_lines(self):
        self.assertEqual(gr.refusal_lines("unrunnable"), [
            "The last plan made for this text was refused before any judge read it (reason word unrunnable): a check "
            "could only be answered by the task's own live run, such as the task reaching review: write a check that a "
            "test can answer."])

    def test_planning_prompt(self):
        text = " ".join(gr.planning_prompt("Make the thing.", "N").split())
        self.assertIn("A check that only the task's own live run could answer", text)
        self.assertIn("is refused: write a check that a test can answer", text)


if __name__ == "__main__":
    unittest.main()
