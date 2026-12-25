"""G-0674 (batch D): the last pins named by the e2e 31 audit. Fakes only: no network, no subprocess."""
import json
import unittest
from unittest import mock

from deploy import projects as pj
from tests.goal import cmdsupport as cs
from tests.goal.test_propose import ProposalCase
from tests.test_deploy_projects import GOOD, SELF, text
from tests.test_g0564_cross_goal import GoalLoopCase
from umwayi import goalfiles, panelbackup, switches


class ShadowHintTests(ProposalCase):
    def test_the_add_builder_hint_is_said_outside_shadow_mode_and_not_in_it(self):  # B39
        goal = self.g_start()
        with mock.patch.object(panelbackup, "shadow_on", return_value=False):
            self.out.clear()
            self.assertEqual(self.call("show", goal), 0)
            self.assertIn(cs.gl.PROPOSAL_HINT, "\n".join(self.out))
        with mock.patch.object(panelbackup, "shadow_on", return_value=True):
            self.out.clear()
            self.assertEqual(self.call("show", goal), 0)
            shown = "\n".join(self.out)
        self.assertNotIn(cs.gl.PROPOSAL_HINT, shown)
        self.assertNotIn("add --builder", shown)


class RowRuleTests(unittest.TestCase):
    def test_the_goal_text_of_goal_next_ends_with_the_row_rule(self):  # B33
        row = mock.Mock(id="Q-9", title="Fix the thing", recommendation="Do exactly this " * 400)
        ctx = mock.Mock()
        with mock.patch.object(cs.gl, "_next_row", return_value=row), \
                mock.patch.object(cs.gl.taskqueue, "asks_the_owner", return_value=False), \
                mock.patch.object(cs.gl, "_row_goals", return_value={}):
            text_ = cs.gl._next_text(ctx)
        self.assertTrue(text_.endswith(cs.gl.ROW_RULE), text_[-200:])
        self.assertLessEqual(len(text_), cs.gl.gs.MAX_TEXT)
        self.assertTrue(text_.startswith("Plan the queue task Q-9: Fix the thing"))


class SwitchLineTests(unittest.TestCase):
    def test_the_same_states_give_the_same_line_so_a_second_print_can_be_told_apart(self):  # F8
        # first_line is pure. Nothing in umwayi/switches.py suppresses a second print in one pass: that is the print site's job.
        states = {"session_probe": True, "model_rows": False}
        self.assertEqual(switches.first_line(states), switches.first_line(dict(states)))
        self.assertNotEqual(switches.first_line(states), switches.first_line({"session_probe": False}))


class ProjectCapTests(unittest.TestCase):
    def panel(self, n):
        return pj.parse(text(SELF, dict(GOOD, panel=[f"a{i}" for i in range(n)])))

    def test_a_panel_of_ten_is_allowed_and_eleven_is_refused(self):
        self.assertEqual(len(pj.find(self.panel(10), "toy").panel), 10)
        with self.assertRaises(pj.ProjectsError):
            self.panel(11)


class EarlierConflictOrderTests(GoalLoopCase):
    def test_the_lowest_earlier_goal_is_named_and_the_answer_does_not_change_between_calls(self):
        first, second, third = self.g_ready(1), self.g_ready(1), self.g_ready(1)
        hits = [goalfiles.earlier_conflict(self.root, third, "T-01") for _ in range(3)]
        self.assertEqual(hits[0], hits[1])
        self.assertEqual(hits[1], hits[2])
        self.assertEqual(hits[0][:2], (first, "T-01"), hits[0])
        self.assertIsNone(goalfiles.earlier_conflict(self.root, first, "T-01"))
        self.assertEqual(goalfiles.earlier_conflict(self.root, second, "T-01")[:2], (first, "T-01"))


if __name__ == "__main__":
    unittest.main()
