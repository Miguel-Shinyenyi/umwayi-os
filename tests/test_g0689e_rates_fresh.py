"""G-0689e: Q-1341 the Bedrock rates of units.yaml are checked against the AWS list price (no rate is edited); Q-1382 `grow --fresh`
refuses while a task worktree holds unsaved changes, as `advance_module` does. Real git and real worktrees for Q-1382."""
from __future__ import annotations

import unittest

from deploy import maingoal
from tests.goal.test_worktree_cleanup import CleanupCase
from tests.test_g0682a_module import GOAL, _tree
from umwayi import bedrockgate, bedrockrates, goaltree
from umwayi.units import Rate


def _rates(**kw):
    return {m: {t: Rate(v, "2026-12-23", "https://aws.amazon.com/bedrock/pricing/") for t, v in r.items()} for m, r in kw.items()}


QWEN = "qwen.qwen3-32b-v1:0"
OSS = "openai.gpt-oss-20b-1:0"


class RatesTests(unittest.TestCase):
    def test_a_rate_at_list_price_says_nothing(self):
        models = {m: {"input": p[0], "output": p[1]} for m, p in bedrockgate.LIST_MICROS_PER_MTOK.items()}
        self.assertEqual(bedrockrates.lines(_rates(**models)), [])

    def test_ten_percent_is_the_edge(self):
        self.assertEqual(bedrockrates.drift(_rates(**{QWEN: {"input": 165_000, "output": 540_000}})), [])
        self.assertEqual(len(bedrockrates.drift(_rates(**{QWEN: {"input": 165_001}}))), 1)
        self.assertEqual(len(bedrockrates.drift(_rates(**{QWEN: {"output": 539_999}}))), 1)

    def test_eight_times_list_gets_one_fixed_line_with_the_corrected_value(self):
        found = bedrockrates.lines(_rates(**{QWEN: {"input": 1_200_000, "output": 600_000}, OSS: {"input": 70_000, "output": 2_400_000}}))
        self.assertEqual(found, [
            f"Bedrock rate: {OSS} output is 2400000 micros per 1M tokens, list price is 300000, set value: 300000",
            f"Bedrock rate: {QWEN} input is 1200000 micros per 1M tokens, list price is 150000, set value: 150000",
        ])

    def test_a_model_with_no_list_price_is_skipped_and_the_text_is_pasteable(self):
        models = _rates(**{"other.model": {"input": 1}, QWEN: {"input": 1_200_000}})
        self.assertEqual(bedrockrates.drift(models), [(QWEN, "input", 1_200_000, 150_000)])
        self.assertEqual(bedrockrates.corrected_yaml(models), f"  {QWEN}:\n    input:\n      value: 150000\n")

    def test_the_status_of_budget_carries_the_line(self):
        from umwayi import budget
        self.assertIs(budget.bedrockrates, bedrockrates)


class FreshTests(CleanupCase):
    def setUp(self):
        super().setUp()
        (self.root / "main-goal.md").write_text(GOAL, encoding="utf-8")
        _tree(self.root, "Store base")
        self.lines = []

    def fresh(self):
        return maingoal._do_fresh(self.root, "2026-12-26", self.lines.append)

    def test_fresh_refuses_with_unsaved_work_in_a_task_worktree_and_goes_on_when_it_is_clean(self):
        goal = self.reviewed()
        self.bring_back(goal)
        (self.wt(goal) / "unsaved.txt").write_text("work\n", encoding="utf-8")
        self.assertEqual(self.fresh(), 2)
        self.assertEqual(self.lines, [maingoal.FRESH_UNSAVED_LINE])
        self.assertIsNotNone(goaltree.read(self.root), "the tree is not reset")
        self.assertFalse((self.root / ".umwayi" / "backup").exists(), "no backup was made either")
        self.assertTrue((self.wt(goal) / "unsaved.txt").exists())
        (self.wt(goal) / "unsaved.txt").unlink()
        self.lines.clear()
        self.assertEqual(self.fresh(), 0)
        self.assertIn("backed up", self.lines[0])


if __name__ == "__main__":
    unittest.main()
