"""G-0256 (queue row Q-0104): a plan that was refused on an Ask me first is planned once more by the goal loop after a
rule answers Yes to what was asked. The set up is the one of tests/goal/test_plan_refused_ask.py."""
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import test_plan_refused_ask as refused
from tests.goal.test_blocked import UNMATCHED
from umwayi import goal as gl
from umwayi import goalloop
from umwayi import goalstate as gs

YES_RULE = ("  - id: other-yes\n    title: that tool is allowed\n    text: Allowed.\n    verdict: yes\n"
            "    matchers:\n      type: tool_other\n")


class RetryRefusedPlanTests(refused.PlanRefusedAskTests):
    def allow(self):
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(YES_RULE)

    def test_nothing_is_planned_again_while_the_rules_still_ask(self):
        self.refused_start({"hook": UNMATCHED})
        entries = len((self.root / "LOGBOOK.md").read_text())
        self.assertIsNone(goalloop._refused_to_retry(self.ctx()))
        self.assertEqual(len((self.root / "LOGBOOK.md").read_text()), entries)  # the look wrote no entry

    def test_after_a_yes_rule_the_refused_goal_is_found_once_and_not_after_it_was_planned_again(self):
        goal = self.refused_start({"hook": UNMATCHED})
        self.allow()
        found = goalloop._refused_to_retry(self.ctx())
        self.assertEqual((found["text"], found["guide"], found["plan_budget_uu"]), (cs.GOAL_TEXT, "claude-guide", 20))
        self.assertEqual(self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [cs.plan_line(1, 40)], "spend": 5}]), 0)
        self.assertNotEqual(gs.list_goals(self.root)[-1], goal)
        self.assertIsNone(goalloop._refused_to_retry(self.ctx()))  # the same text has a later goal

    def test_a_plan_refused_for_another_reason_is_not_planned_again(self):
        self.refused_start()  # no ask in the run
        self.allow()
        self.assertIsNone(goalloop._refused_to_retry(self.ctx()))

    def test_the_loop_plans_the_same_text_in_place_of_the_next_queue_row_and_only_once_in_a_run(self):
        self.refused_start({"hook": UNMATCHED})
        self.allow()
        planner = {"guide": "claude-guide", "plan_budget_uu": 20, "guide_model": "", "guide_effort": ""}
        calls = []
        st = goalloop._State()
        with mock.patch.object(goalloop, "_wants_plan", return_value=planner), \
                mock.patch.object(gl, "start", lambda ctx, text, *a: calls.append((text, a)) or 0), \
                mock.patch.object(gl, "next_goal", lambda *a: calls.append("next") or 0):
            goalloop._keep_ready(self.ctx(), "all", st)
            goalloop._keep_ready(self.ctx(), "all", st)
        self.assertEqual(calls, [(cs.GOAL_TEXT, ("claude-guide", 20, "", ""))])
        self.assertTrue(any("planned once more" in line for line in self.out))


if __name__ == "__main__":
    unittest.main()
