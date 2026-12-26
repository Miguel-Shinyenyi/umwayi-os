"""G-0542: a fix try that fails with the cause `tool_blocked_by_rule` prints one fixed line after the failure line: the action type
(for a shell call the command word) and the rule id, from the block record only. Real fix tries through `goal fix --run`."""
import unittest

from tests.goal.test_blocked import DELETE, RULES, SECRET, SHELL
from tests.goal.test_goal_fix_run_cmd import RunCmdCase

T1 = "T-01"


class BlockedLine(RunCmdCase):
    def blocked_try(self, goal, hook):
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")
        return self.cmd(goal, [{"steps": [hook, {"exit_if_blocked": 2}], "spend": 1}])

    def test_a_blocked_write_names_the_type_and_the_rule(self):
        goal = self.failed_task()
        self.assertEqual(self.blocked_try(goal, {"hook": DELETE}), 0, self.warned)
        # G-0696a (S2-04): the named rule form names the builder and its platform, as the unmatched form does
        want = (f"Fix try 1 of task {T1} of goal {goal}: a tool was blocked: tool_delete_file by rule kiro-no-delete for builder claude-build "
                "(platform claude-code): the builder was told.")
        self.assertIn(want, self.said)
        first = [i for i, x in enumerate(self.said) if x.startswith(f"Fix try 1 of task {T1} of goal {goal} failed (tool_blocked_by_rule)")]
        self.assertTrue(first and first[0] < self.said.index(want), self.said)
        self.assertNotIn(SECRET, "\n".join(self.said))

    def test_a_blocked_shell_call_names_the_command_word_only(self):
        goal = self.failed_task()
        self.assertEqual(self.blocked_try(goal, {"hook": SHELL}), 0, self.warned)
        want = (f"Fix try 1 of task {T1} of goal {goal}: a tool was blocked: tool_execute_bash (curl) by rule kiro-ask-shell for builder claude-build "
                "(platform claude-code): the builder was told.")  # G-0696a (S2-04)
        self.assertIn(want, self.said)
        self.assertNotIn("example.invalid", "\n".join(self.said))
        self.assertNotIn(SECRET, "\n".join(self.said))

    def test_another_cause_prints_no_blocked_line(self):
        goal = self.failed_task()
        self.assertEqual(self.cmd(goal, self.failing(1)), 0, self.warned)
        self.assertFalse([x for x in self.said if "a tool was blocked" in x], self.said)


if __name__ == "__main__":
    unittest.main()
