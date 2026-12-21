"""G-0426 (Q-1182, Q-1186): the spent figure is explained in parts, and orientation holds the main goal text before the grow pass."""
import datetime
import tempfile
import unittest
from pathlib import Path

from deploy import rootstate, seedgoal
from umwayi import orient


class SpentBreakdown(unittest.TestCase):
    def test_no_logbook_gives_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(rootstate.spent_breakdown(d, "2026-12-21"))

    def test_words_split_used_and_open(self):
        from umwayi import budget, units
        m = units.MICROS_PER_UU
        day = budget.Day()
        day.used, day.reserved = 2100 * m, 1200 * m
        day.by_tag["unknown"], day.by_tag["measured"] = 2100 * m, 0
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "LOGBOOK.md").write_text("", encoding="utf-8")
            real = (budget.read_ledger, budget.day_totals)
            budget.read_ledger, budget.day_totals = (lambda root: None), (lambda led, day_: day)
            try:
                words = rootstate.spent_breakdown(d, "2026-12-21")
            finally:
                budget.read_ledger, budget.day_totals = real
        self.assertEqual(words, "used 2100 UU (measured 0, declared 0, unknown 2100), open reservations 1200 UU")


class OrientOrder(unittest.TestCase):
    def test_line_names_the_grow_pass(self):
        self.assertIn("before the grow pass", seedgoal.LINE_WARMED)
        self.assertNotIn("was not pushed", seedgoal.LINE_WARMED)

    def test_context_holds_the_main_goal_text(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
            text = orient._personal(d)
        self.assertIn("## The main goal", text)
        self.assertIn("agentic engineer", text)

    def test_warm_runs_before_grow(self):
        order = []
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "main-goal.md").write_text("goal\n", encoding="utf-8")
            word = seedgoal.step(root, out=lambda line: None, warm=lambda r, out=None: order.append("warm") or ["ran"],
                                 grow=lambda *a, **k: order.append("grow") or {"stopped": ""}, environ={"UMWAYI_SEED_GOAL": "1"},
                                 resolve=lambda r: ("u-guide", ["u-a", "u-b"], "x"))
        self.assertIn(word, ("none", "pushed", "same", "no_panel", "failed"))
        if "grow" in order:
            self.assertEqual(order, ["warm", "grow"])


if __name__ == "__main__":
    unittest.main()
