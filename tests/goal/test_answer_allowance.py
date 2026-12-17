"""Muse try 7, budget: `goal answer G T yes` grants one allowance when the task budget is spent.

A valid goal reruns after spending its budget: when spent is at or over the task budget, yes raises the task
budget to spent plus the original budget once per task, capped by what the goal budget has left. The grant lives
in the task file (`allowance_uu`, `allowance_at`) and the printed lines; a second yes grants nothing.
"""
import unittest

from tests.goal import cmdsupport as cs
from umwayi import goal as gl
from umwayi import goalpacket as gp
from umwayi import goalstate as gs


class AllowanceLinesTests(unittest.TestCase):
    def test_the_rerun_lines_name_the_allowance(self):
        t = {"packet": {"budget_uu": 75}, "spent_uu": 45, "allowance_uu": 30, "allowance_at": "2026-12-17"}
        lines = gl.rerun_lines(t)
        self.assertEqual(lines[1], "Allowance: 30 UU added once, so the rerun has 75 UU. "
                                   "(the budget is raised once per task)")
        self.assertIn("30 of 75 UU left", lines[2])

    def test_no_allowance_says_no_allowance_line(self):
        t = {"packet": {"budget_uu": 30}, "spent_uu": 45}
        self.assertFalse(any("Allowance:" in line for line in gl.rerun_lines(t)))
        self.assertFalse(any("Allowance:" in line for line in gl.resume_lines(t)))


class AnswerAllowanceTests(cs.CmdCase):
    def set_spent(self, goal, task, spent):
        t = gs.read_task(self.root, goal, task)
        gs.write_task(self.root, goal, task, dict(t, spent_uu=spent))

    def set_task_budget(self, goal, task, budget):
        t = gs.read_task(self.root, goal, task)
        packet = dict(t["packet"], budget_uu=budget)
        gs.write_task(self.root, goal, task, dict(t, packet=packet, sha256=gp.packet_from_dict(packet).sha256()))

    def set_plan_spent(self, goal, plan_spent):
        g = gs.read_goal(self.root, goal)
        gs.write_goal(self.root, goal, dict(g, **{gs.PLAN_SPENT_KEY: plan_spent}))

    def g_approved_with(self, goal_budget):
        goal = self.g_start()
        self.assertEqual(self.g_approve(goal, goal_budget_uu=goal_budget), 0, self.err)
        return goal

    def ask_owner(self, goal, task="T-01"):
        gs.change_state(self.root, goal, task, "needs owner", "unclear", when=self.when, now=self.clock())

    def test_spent_over_budget_gets_the_allowance_once(self):
        goal = self.g_approved()
        self.set_plan_spent(goal, 5)
        self.set_spent(goal, "T-01", 45)
        self.ask_owner(goal)
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["packet"]["budget_uu"], 75)
        self.assertEqual(t["allowance_uu"], 30)
        self.assertEqual(gp.packet_from_dict(t["packet"]).sha256(), t["sha256"])
        out = "\n".join(self.out)
        self.assertIn("Allowance: 30 UU added once, so the rerun has 75 UU.", out)
        self.assertIn("Budget of the rerun: 30 of 75 UU left", out)
        self.assertNotIn("stops at once for budget", out)

    def test_a_second_yes_grants_nothing(self):
        goal = self.g_approved()
        self.set_plan_spent(goal, 5)
        self.set_spent(goal, "T-01", 45)
        self.ask_owner(goal)
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        day = gs.read_task(self.root, goal, "T-01")["allowance_at"]
        self.set_spent(goal, "T-01", 80)
        self.ask_owner(goal)
        self.out.clear()
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["packet"]["budget_uu"], 75)
        self.assertEqual(t["allowance_uu"], 30)
        out = "\n".join(self.out)
        self.assertIn(f"The task already got its one allowance on {day}. "
                      "Raise its budget in the goal instead.", out)
        self.assertIn("0 of 75 UU left", out)

    def test_budget_left_grants_nothing(self):
        goal = self.g_approved()
        self.ask_owner(goal)
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["packet"]["budget_uu"], 30)
        self.assertNotIn("allowance_uu", t)
        self.assertNotIn("allowance_at", t)
        self.assertNotIn("Allowance:", "\n".join(self.out))

    def test_a_small_goal_budget_grants_what_is_left(self):
        goal = self.g_approved_with(60)
        self.set_plan_spent(goal, 5)
        self.set_spent(goal, "T-01", 45)
        self.ask_owner(goal)
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["allowance_uu"], 10)
        self.assertEqual(t["packet"]["budget_uu"], 55)
        out = "\n".join(self.out)
        self.assertIn("The goal budget has only 10 UU left, so the allowance is 10 UU.", out)
        self.assertIn("Allowance: 10 UU added once, so the rerun has 55 UU.", out)

    def test_a_spent_goal_budget_grants_nothing(self):
        goal = self.g_approved_with(50)
        self.set_plan_spent(goal, 5)
        self.set_spent(goal, "T-01", 45)
        self.ask_owner(goal)
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["packet"]["budget_uu"], 30)
        self.assertNotIn("allowance_uu", t)
        self.assertIn("The goal budget is spent too.", "\n".join(self.out))

    def test_no_leaves_the_task_as_is(self):
        goal = self.g_approved()
        self.set_spent(goal, "T-01", 45)
        self.ask_owner(goal)
        self.assertEqual(self.call("answer", goal, "T-01", "no"), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["state"], "stopped")
        self.assertEqual(t["packet"]["budget_uu"], 30)
        self.assertNotIn("allowance_uu", t)
        self.assertNotIn("Allowance:", "\n".join(self.out))

    def test_the_g0322_numbers_give_budget_927(self):
        goal = self.g_approved_with(2000)
        self.set_plan_spent(goal, 5)
        self.set_task_budget(goal, "T-01", 415)
        self.set_spent(goal, "T-01", 512)
        self.ask_owner(goal)
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["packet"]["budget_uu"], 927)
        self.assertEqual(t["allowance_uu"], 415)
        self.assertEqual(gp.packet_from_dict(t["packet"]).sha256(), t["sha256"])
        out = "\n".join(self.out)
        self.assertIn("Allowance: 415 UU added once, so the rerun has 927 UU.", out)
        self.assertIn("Budget of the rerun: 415 of 927 UU left (512 UU already spent on this task", out)


if __name__ == "__main__":
    unittest.main()
