"""G-0186: a planning run that prints a valid plan but spends more than its plan
budget keeps the plan in the goal folder, and the refusal line and the goal
record say the cost and the budget in UU."""

import json
import unittest

from tests.goal import cmdsupport as cs
from umwayi import goalstate as gs
from umwayi import logbook, refusalnote
from umwayi import taskqueue

PLAN_BUDGET = 20
OVER_SPEND = 23


def second_line(goal, word, exit_code=None):
    """The second stderr line of a refused plan (G-0558, Q-1256): `Refused plan of goal G: agent X, platform P, cause: ...`, composed here from the
    agent and platform of the test with `refusalnote.describe`, so the tests compare the WHOLE list again (G-0567, Q-1264: a slice of the first
    line only hid a changed or a missing second line)."""
    return f"Refused plan of goal {goal}: " + refusalnote.describe("claude-guide", "claude-code", word, exit_code)


def refused_line(goal, cost=OVER_SPEND, budget=PLAN_BUDGET):
    return (f"No: the plan of goal {goal} was refused "
            f"(budget: spent {cost} UU of {budget} UU plan budget). "
            f"The kept plan waits; run umwayi goal accept-plan {goal} to put it up for approval at its cost.")


def no_kept_line(goal, cost=OVER_SPEND, budget=PLAN_BUDGET):
    return (f"No: the plan of goal {goal} was refused "
            f"(budget: spent {cost} UU of {budget} UU plan budget). "
            f"The goal stays without packets; start a new goal.")


class PlanOverBudgetTests(cs.CmdCase):
    def over_start(self, steps, spend=OVER_SPEND, budget=PLAN_BUDGET):
        del self.err[:]
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", budget,
                         scripts=[{"steps": steps, "spend": spend}])
        self.assertEqual(code, 2, self.err)
        return gs.list_goals(self.root)[-1]

    def entry(self, goal):
        return [e for e in logbook.read_checked(self.root)
                if e.source == gs.SOURCE and e.added.startswith(f"Goal {goal} plan refused")][-1]

    def test_over_budget_valid_plan_is_refused_as_budget_with_cost(self):
        goal = self.over_start([cs.plan_line(tasks=2)])
        g = gs.read_goal(self.root, goal)
        self.assertEqual(g["refused"], "budget")
        self.assertEqual(self.err, [refused_line(goal), second_line(goal, "budget")])
        self.assertIn(str(OVER_SPEND), self.err[0])
        self.assertIn(str(PLAN_BUDGET), self.err[0])
        self.assertIn("UU", self.err[0])

    def test_over_budget_valid_plan_keeps_tasks_without_plan_json_or_row(self):
        goal = self.over_start([cs.plan_line(tasks=2)])
        goal_dir = gs.goal_dir(self.root, goal)
        self.assertFalse((goal_dir / "plan.json").exists())
        kept = goal_dir / gs.KEPT_PLAN_REL
        self.assertTrue(kept.exists())
        raw = json.loads(kept.read_text(encoding="utf-8"))
        self.assertEqual(len(raw["tasks"]), 2)
        self.assertTrue(all("goal" in t and "checks" in t for t in raw["tasks"]))
        if (self.root / "queue.md").exists():
            rows = [r for r in taskqueue.list_rows(self.root) if r.status == "open"]
            self.assertEqual(rows, [])

    def test_over_budget_logbook_entry_names_cost_and_budget(self):
        goal = self.over_start([cs.plan_line(tasks=1)])
        e = self.entry(goal)
        self.assertIn("budget", e.added)
        self.assertIn(str(OVER_SPEND), e.checked)
        self.assertIn(str(PLAN_BUDGET), e.checked)
        self.assertEqual(gs.view(self.root)[goal].refused, "budget")

    def test_over_budget_status_line_names_cost_and_budget(self):
        goal = self.over_start([cs.plan_line(tasks=1)])
        del self.out[:]
        self.assertEqual(self.call("status", goal), 0)
        line = next(l for l in self.out if "plan was refused" in l)
        self.assertIn("budget", line)
        self.assertIn(str(OVER_SPEND), line)
        self.assertIn(str(PLAN_BUDGET), line)
        self.assertIn("UU", line)

    def test_over_budget_without_valid_plan_keeps_no_file(self):
        goal = self.over_start([{"print": "hello"}])
        g = gs.read_goal(self.root, goal)
        self.assertEqual(g["refused"], "budget")
        self.assertEqual(self.err, [no_kept_line(goal), second_line(goal, "budget")])
        goal_dir = gs.goal_dir(self.root, goal)
        self.assertFalse((goal_dir / "plan.json").exists())
        self.assertFalse((goal_dir / gs.KEPT_PLAN_REL).exists())

    def test_unclear_refusal_is_unchanged_and_keeps_no_file(self):
        del self.err[:]
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", PLAN_BUDGET,
                         scripts=[{"steps": [{"print": "hello"}], "spend": 5}])
        self.assertEqual(code, 2, self.err)
        goal = gs.list_goals(self.root)[-1]
        # G-0717y (E44-10): the second line still starts with the old text, and now says what the unclear answer looked like
        self.assertEqual(len(self.err), 2, self.err)
        self.assertEqual(self.err[0], f"No: the plan of goal {goal} was refused (unclear). The goal stays without packets; start a new goal.")
        self.assertTrue(self.err[1].startswith(second_line(goal, "unclear") + ": the plan answer did not parse"), self.err[1])
        goal_dir = gs.goal_dir(self.root, goal)
        self.assertFalse((goal_dir / "plan.json").exists())
        self.assertFalse((goal_dir / gs.KEPT_PLAN_REL).exists())


if __name__ == "__main__":
    unittest.main()
