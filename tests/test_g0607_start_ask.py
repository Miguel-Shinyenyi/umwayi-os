"""G-0607 (Modal run e2e28, G-M0107 and G-M0108): a task that "needs you (ask)" right after the open mode line.

Finding: the builder did start. The ask is the rules gate: a builder call (tool_edit, tool_other) matched no rule, so the answer
was Ask me first, the builder gave up, and the task ended with `tool_blocked_by_rule` (needs owner, ask). No stale denial is
read. "Asked age unknown" is the approval sentence of a record with no asked time. The wrong word was the open mode line,
which said "spent" for a budget with UU left. Fake goal files only."""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import budget, goalpacket, goalrun as gr, goalstate as gs, goalwatch as gw  # noqa: E402
from tests.goal import goalsupport  # noqa: E402

UNITS = "version: 1\nlimits:\n  per_run: 100\n  per_day: 500\n  mode: open\n"


class OpenPassWordTests(unittest.TestCase):
    def test_left_above_zero_says_left_not_spent(self):
        line = budget.open_pass_text("task", 120, 120, 600)
        self.assertNotIn("is spent", line)
        self.assertIn("task budget is 120 UU and none of it has been used, less than the per-run cap of 600 UU", line)  # G-0655: the line says 'less than the per-run cap', it never said 'under' it and then started with the cap
        self.assertIn("per-run cap of 600 UU", line)
        self.assertIn("budget mode is open", line)

    def test_nothing_left_still_says_spent(self):
        line = budget.open_pass_text("task", 0, 120, 600)
        self.assertIn("task budget is spent (0 UU left of 120 UU)", line)

    def test_day_figure_without_a_budget(self):
        line = budget.open_pass_text("day", 40, None, 100)
        self.assertIn("day budget has 40 UU left, less than the per-run cap of", line)


class StepBudgetLineTests(goalsupport.GoalCase):
    def test_real_step_budget_says_left_when_some_is_left(self):
        goal = self.approved(n=1)
        (self.root / "units.yaml").write_text(UNITS, encoding="utf-8")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=10)
        lines = []
        env = gr.Env(self.root, clock=self.clock, out=lines.append)
        run = gr._Run(env, goal, "T-01")
        cap, _before = run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)
        self.assertEqual(len(lines), 1)
        self.assertIn("has 20 UU left of 30 UU, less than the per-run cap of", lines[0])
        self.assertNotIn("is spent", lines[0])


class BlockedAskTests(unittest.TestCase):
    def test_rules_gate_block_ends_as_ask_with_the_rule_words(self):
        # The cause the run ended with, and the state and reason it maps to (goalpacket.CAUSES).
        self.assertEqual(goalpacket.CAUSES["tool_blocked_by_rule"], ("needs owner", "ask"))
        b = gs.block_words(None, "Ask me first", "tool_edit", set())
        self.assertEqual(gs.block_sentence(b), "no rule gave Ask me first for action type tool_edit")
        other = gs.block_words(None, "Ask me first", "tool_foo", set())
        self.assertEqual(other["type"], "tool_other")

    def test_unknown_time_reads_age_unknown(self):
        self.assertEqual(gw.ago(float("nan")), "age unknown")
        self.assertEqual(gw.ago(-5), "age unknown")


if __name__ == "__main__":
    unittest.main()
