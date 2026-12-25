"""G-0671m (e2e31 rows B41, B37, B40, B42): the words of four log lines. Fakes only: no network, no process."""
from __future__ import annotations

import unittest
from unittest import mock

from deploy import driver
from umwayi import budget, goalcost, rolerotation


class Words(unittest.TestCase):
    def test_goal_pr_cost_does_not_call_its_sum_the_day_total(self):  # B41
        with mock.patch.object(goalcost, "entries", lambda root, day: [("G-M0110", "T-01", 440, 120)]):
            line = goalcost.cost_line("r", "d")
        self.assertEqual(line, "Goal PR cost: G-M0110 T-01 440 of 120 UU (over); total of these tasks 440 UU")
        self.assertNotIn("day total", line)

    def test_an_unspent_budget_is_not_left_of_itself(self):  # B37
        text = budget.open_pass_text("plan", 20, 20, 600)
        self.assertIn("the plan budget is 20 UU and none of it has been used", text)
        self.assertNotIn("left of", text)

    def test_a_part_spent_budget_still_says_left_of(self):  # B37 stays as it was
        self.assertIn("20 UU left of 30 UU", budget.open_pass_text("task", 20, 30, 100))

    def test_the_role_line_says_drawn(self):  # B42
        with mock.patch.object(rolerotation, "used_today", lambda root, kind, day=None: {"codex": 1} if kind == "builder" else {}):
            self.assertEqual(rolerotation.use_line("r"), "Role seats drawn today: builder codex 1")
        with mock.patch.object(rolerotation, "used_today", lambda root, kind, day=None: {}):
            self.assertEqual(rolerotation.use_line("r"), "Role seats drawn today: no seat drawn yet")

    def test_every_panel_pass_has_a_header(self):  # B40
        for restarts, want in ((0, "[toy] Panel steps: after the loop"), (2, "[toy] Panel steps: after loop restart 2")):
            said = []
            me = mock.MagicMock()
            me.out = said.append
            me.mono.return_value = 0
            me._tally.return_value = 0
            me._answer_turns = (0, 0)
            me._answer_skips = []
            me.p.id = "toy"
            me._panel_steps = lambda *a: driver.Driver._panel_steps(me, *a)  # the real body, reached through the public wrapper below
            with mock.patch.object(driver.rolerotation, "use_line", return_value="x"), \
                    mock.patch.object(driver.headroom, "use_line", return_value=None), \
                    mock.patch.object(driver.headroom, "kept_lines", return_value=[]), \
                    mock.patch.object(driver.judgelog, "counts_line", return_value="y"):
                driver.Driver.panel_steps(me, 5, 0, restarts)  # G-0683 (guide G-0394 ask 5): the public method, so the header the owner reads carries the project tag
            self.assertEqual(said[0], want)


if __name__ == "__main__":
    unittest.main()
