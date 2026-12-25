"""G-0660 (e2e30 read4 #5, read5 #13): in shadow mode the plan lane line said "5 plans wait for the owner" for plans nobody reads: the
panel tries them again. The line names the panel there, and the wording outside shadow mode is as before. Fakes only."""
from unittest import mock

from tests.goal import test_goal_loop_all as ta
from umwayi import goalloop


class LaneLine(ta.AllCase):
    def line(self, shadow):
        if shadow:
            (self.root / "main-goal.md").write_text("# Goal\n\n## Current module\n`Shadow mode`\n", encoding="utf-8")
        with mock.patch.object(goalloop, "_owner_waiting_count", lambda ctx: 2):
            return goalloop._lane_line(self.ctx(), "nothing")

    def test_outside_shadow_mode_the_owner_is_named(self):
        self.assertIn("2 plans wait for the owner,", self.line(False))

    def test_in_shadow_mode_the_panel_is_named(self):
        text = self.line(True)
        self.assertIn("2 plans wait for the panel to try again (shadow mode, no owner),", text)
        self.assertNotIn("for the owner", text)
