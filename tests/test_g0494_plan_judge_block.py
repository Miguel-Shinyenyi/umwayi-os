"""G-0494 (Modal run e2e twelve): judges refused plans for "no Research line", but a plan has no report. The vote on a plan
carries its own diligence block that asks for no `Read:` or `Research:` line. Standard library only."""
import types
import unittest
from unittest import mock

from deploy import panelstep
from umwayi import diligence


def prompts_for(subject):
    seen = []
    roles = types.SimpleNamespace(judges=("a", "b"))

    def run(root, agent, prompt):
        seen.append(prompt)
        return ""
    with mock.patch.object(panelstep, "_platform_of", return_value="claude"), \
            mock.patch.object(panelstep.shadow, "context_facts", return_value=("ctx", "line")):
        panelstep._vote_text("/nonexistent", subject, "Is it good?", roles, run, nonce=lambda: "n1", out=lambda line: None)
    return seen


class PlanBlockTests(unittest.TestCase):
    def test_a_plan_vote_asks_for_no_research_line(self):
        seen = prompts_for("the plan of goal G-0001")
        self.assertTrue(seen)
        for prompt in seen:
            self.assertIn(diligence.JUDGE_BLOCK_PLAN.rstrip("\n"), prompt)
            self.assertNotIn(diligence.JUDGE_BLOCK.rstrip("\n"), prompt)

    def test_an_answer_vote_keeps_the_report_block(self):
        seen = prompts_for("goal G-0001 task T-01, which waits for an answer")
        for prompt in seen:
            self.assertIn(diligence.JUDGE_BLOCK.rstrip("\n"), prompt)

    def test_the_plan_block_has_no_em_dash_and_no_forbidden_word(self):
        self.assertNotIn("—", diligence.JUDGE_BLOCK_PLAN)
        self.assertNotIn("empty.", diligence.JUDGE_BLOCK_PLAN)
        self.assertNotIn("Research line", diligence.JUDGE_BLOCK_PLAN)


if __name__ == "__main__":
    unittest.main()
