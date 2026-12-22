"""G-0464 (owner 2026-12-22): the builder, tester and guide prompts carry one short diligence block, and a builder report
without a Read or a Research line is a gap line. Standard library only."""
import types
import unittest
from unittest import mock

from deploy import judgeprime, panelstep, shadow
from umwayi import diligence
from umwayi import goalrun



def packet():
    return types.SimpleNamespace(goal="Add the thing.", context=["umwayi/a.py"], checks=["A test passes."], files=["umwayi/a.py"],
                                 budget_uu=1)


class BlockTests(unittest.TestCase):
    def test_every_role_block_is_under_the_cap(self):
        for role in ("builder", "tester", "guide"):
            self.assertLess(len(diligence.block(role)), diligence.MAX_CHARS, role)

    def test_the_block_has_no_em_dash_and_no_forbidden_word(self):
        text = diligence.block("builder")
        self.assertNotIn("—", text)
        self.assertNotIn("empty.", text)

    def test_the_guide_block_asks_for_no_report_lines(self):
        self.assertNotIn("Research: SYSTEM", diligence.block("guide"))
        self.assertIn("Research: SYSTEM", diligence.block("builder"))

    def test_the_block_names_the_three_steps(self):
        text = diligence.block("tester")
        for word in ("code map", "proven system", "real output"):
            self.assertIn(word, text)


class PromptTests(unittest.TestCase):
    def test_the_builder_prompt_carries_the_block(self):
        text = goalrun.builder_prompt(packet(), "G-0001", "T-01", "br", "2026-12-22", "nonce1")
        self.assertIn(diligence.block("builder").rstrip("\n"), text)

    def test_the_tester_prompt_carries_the_block(self):
        text = goalrun.tester_prompt(packet(), "br", "a" * 40, "nonce1")
        self.assertIn(diligence.block("tester").rstrip("\n"), text)

    def test_the_planning_prompt_carries_the_block(self):
        text = goalrun.planning_prompt("Do the thing.", "nonce1")
        self.assertIn(diligence.block("guide").rstrip("\n"), text)


class JudgeTests(unittest.TestCase):
    def test_the_judge_block_is_under_its_cap_and_orders_a_reject(self):
        self.assertLess(len(diligence.JUDGE_BLOCK), diligence.JUDGE_MAX_CHARS)
        for word in ("Research:", "Read:", "Reject", "tests pass"):
            self.assertIn(word, diligence.JUDGE_BLOCK)
        self.assertNotIn("\u2014", diligence.JUDGE_BLOCK)
        self.assertEqual(diligence.block("judge"), diligence.JUDGE_BLOCK)

    def test_the_pull_request_judge_prompt_carries_it(self):
        text = shadow.judge_prompt(7, "n1", diff="diff text")
        self.assertIn(diligence.JUDGE_BLOCK.rstrip("\n"), text)

    def test_the_plan_and_answer_vote_prompt_carries_it_and_stays_short_for_copilot(self):
        seen = []
        roles = types.SimpleNamespace(judges=("a", "b"))

        def run(root, agent, prompt):
            seen.append(prompt)
            return ""
        big = "x" * 50000
        with mock.patch.object(panelstep, "_platform_of", return_value="copilot"), \
                mock.patch.object(panelstep.shadow, "context_facts", return_value=(big, "line")):
            panelstep._vote_text("/nonexistent", "a plan", "Is it good?", roles, run, nonce=lambda: "n1", out=lambda line: None)
        self.assertTrue(seen)
        for prompt in seen:
            self.assertIn(diligence.JUDGE_BLOCK.rstrip("\n"), prompt)
            self.assertLess(len(prompt.encode("utf-8")), judgeprime.ARGV_DATA_CAP + 3000)


if __name__ == "__main__":
    unittest.main()
