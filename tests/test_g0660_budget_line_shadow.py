"""G-0660 (e2e30 read2 N14): the owner list printed one stray line about open budget mode, with five commands for a user. In shadow mode
there is no user, so the line is not on the list. Outside shadow mode it stays. Fakes only."""
from unittest import mock

from tests.goal import test_goal_loop_all as ta
from umwayi import goalloop


class BudgetLine(ta.AllCase):
    def lines(self, shadow):
        if shadow:
            (self.root / "main-goal.md").write_text("# Goal\n\n## Current module\n`Shadow mode`\n", encoding="utf-8")
        with mock.patch.object(goalloop, "_open_mode", lambda ctx: True):
            return goalloop.waiting_for_owner(self.ctx())

    def test_the_line_is_on_the_list_outside_shadow_mode(self):
        self.assertTrue(any("the budget mode is open" in l for l in self.lines(False)))

    def test_the_line_is_not_on_the_list_in_shadow_mode(self):
        self.assertFalse(any("the budget mode is open" in l for l in self.lines(True)))
