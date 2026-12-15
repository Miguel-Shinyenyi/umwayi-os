"""G-0194 T-02: a plan whose task context is over the size limit goes back to the guide once in the same run, with the
task number, the total, the limit and the size of each context file. The goal is refused only when the second plan
fails too. Any other refusal starts the guide one time. Standard library only.
"""

import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goalrun as gr
from umwayi import goalstate as gs

BIG = "umwayi/big-context-file.md"
BIG_BYTES = 250 * 1024 + 1  # shown rounded up, as 251 KB
NOTES = "umwayi/notes.md"


def two_tasks(second_context):
    line = cs.plan_line(tasks=2)
    line["body"]["tasks"][1]["context"] = second_context
    return line


class CorrectCase(cs.CmdCase):
    def setUp(self):
        super().setUp()
        (self.root / BIG).write_bytes(b"x" * BIG_BYTES)
        rs.git(self.root, "add", BIG)
        rs.git(self.root, "commit", "-q", "-m", "a big context file")
        self.prompts = []

    def start(self, scripts, budget=20):
        real = gr.planning_prompt

        def spy(*a, **k):
            self.prompts.append(real(*a, **k))
            return self.prompts[-1]

        with mock.patch.object(gr, "planning_prompt", spy):
            code = self.call("start", cs.GOAL_TEXT, "claude-guide", budget, scripts=scripts)
        return code, gs.list_goals(self.root)[-1]

    def caps(self):
        return [int(argv[argv.index("--cap-uu") + 1]) for argv, _cwd in self.children.calls]


class CorrectedTests(CorrectCase):
    def test_a_second_plan_that_is_valid_is_recorded_with_no_refusal(self):
        code, goal = self.start([{"steps": [two_tasks([NOTES, BIG])], "spend": 4},
                                 {"steps": [cs.plan_line(tasks=2)], "spend": 3}])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(self.children.started(), 2)
        g = gs.read_goal(self.root, goal)
        self.assertFalse(g["refused"])
        self.assertNotIn(gs.REFUSED_SIZE_KEY, g)
        self.assertIsNotNone(g["plan"])
        self.assertTrue((gs.goal_dir(self.root, goal) / "plan.json").exists())

    def test_the_second_prompt_names_the_task_the_total_the_limit_and_each_file_size(self):
        code, _goal = self.start([{"steps": [two_tasks([NOTES, BIG])], "spend": 4},
                                  {"steps": [cs.plan_line(tasks=2)], "spend": 3}])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(len(self.prompts), 2)
        first, second = self.prompts
        self.assertNotIn("is too large", first)
        self.assertIn("The context of task 2 is too large: 251 KB of context, limit 200 KB.", second)
        self.assertIn(f"- {NOTES}: 1 KB\n", second)
        self.assertIn(f"- {BIG}: 251 KB\n", second)

    def test_the_spend_of_a_corrected_plan_is_the_sum_and_the_second_run_is_capped_by_what_is_left(self):
        code, goal = self.start([{"steps": [two_tasks([BIG])], "spend": 4},
                                 {"steps": [cs.plan_line(tasks=2)], "spend": 3}], budget=10)
        self.assertEqual(code, 0, self.err)
        self.assertEqual(gs.read_goal(self.root, goal)[gs.PLAN_SPENT_KEY], 7)
        first, second = self.caps()
        self.assertLessEqual(first, 10)
        self.assertLessEqual(second, 10 - 4)


class StillTooLargeTests(CorrectCase):
    def test_a_second_plan_over_the_limit_refuses_the_goal_after_two_starts(self):
        code, goal = self.start([{"steps": [two_tasks([BIG])], "spend": 4},
                                 {"steps": [two_tasks([NOTES, BIG])], "spend": 3}])
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.children.started(), 2)
        g = gs.read_goal(self.root, goal)
        self.assertEqual(g["refused"], "context")
        self.assertEqual(g[gs.REFUSED_SIZE_KEY], {"task": 2, "total_kb": 251, "limit_kb": 200})
        self.assertEqual(g[gs.PLAN_SPENT_KEY], 7)


class OtherRefusalTests(CorrectCase):
    def test_a_missing_context_file_starts_the_guide_one_time(self):
        code, goal = self.start([{"steps": [two_tasks(["umwayi/missing.md"])], "spend": 4},
                                 {"steps": [cs.plan_line(tasks=2)], "spend": 3}])
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.children.started(), 1)
        self.assertEqual(gs.read_goal(self.root, goal)["refused"], "context")

    def test_an_unclear_answer_starts_the_guide_one_time(self):
        code, goal = self.start([{"steps": [], "spend": 4}, {"steps": [cs.plan_line(tasks=2)], "spend": 3}])
        self.assertEqual(code, 2, self.err)
        self.assertEqual(self.children.started(), 1)
        self.assertEqual(gs.read_goal(self.root, goal)["refused"], "unclear")


if __name__ == "__main__":
    unittest.main()
