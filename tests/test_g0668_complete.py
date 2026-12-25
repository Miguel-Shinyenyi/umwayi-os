"""G-0668 (e2e31 completion): one test for each fix. Fakes only: no network, no process."""
from __future__ import annotations

import types
import unittest
from unittest import mock

from deploy import projects as pj, shadow, signin_assist
from deploy import driver
from umwayi import goal, goalloop, goalstate as gs, panel


def ctx():
    said = []
    return types.SimpleNamespace(root="/nowhere", say=lambda *a: said.extend(a), said=said, now=0, when="t")


class Fixes(unittest.TestCase):
    def test_start_block_passes_over_a_task_another_run_holds(self):  # B28, Q-1355
        c, st = ctx(), goalloop._State()
        c.note = None
        with mock.patch.object(goalloop, "_running_count", return_value=0), \
                mock.patch.object(goalloop.goalwindow, "limit", return_value=3), \
                mock.patch.object(gs, "task_free", return_value=False), \
                mock.patch.object(goalloop._State, "note", lambda self, cx, line: cx.say(line)):
            self.assertEqual(goalloop._start_block(c, st, "G-1", "T-01", []), "lock")
            goalloop._start_block(c, st, "G-1", "T-01", [])
        self.assertEqual(len(c.said), 1)

    def test_build_lane_sees_a_busy_plan_lock(self):  # B15
        def busy(root):
            raise gs.GoalLockBusy("held")
        with mock.patch.object(goalloop.gr, "plan_lock", busy):
            self.assertTrue(goalloop._plan_lock_busy(ctx()))

    def test_one_task_is_on_one_list(self):  # B17, B22
        owner = ("goal G-1 task T-01 needs you (ask): umwayi goal answer G-1 T-01 yes|no", "goal G-1 task T-02 needs you (ask): x")
        handed = ("goal G-1 task T-01 (ask): handled: gap row Q-1 (round 1 of 6)",)
        self.assertEqual(goalloop.without_handled(owner, handed), (owner[1],))

    def test_a_panel_error_is_not_tried_again_in_a_slice(self):  # B12
        self.assertTrue(driver._fault_is_fixed(panel.PanelError("same")))
        self.assertFalse(driver._fault_is_fixed(OSError("x")))

    def test_a_burned_goal_id_is_said(self):  # B34
        c = ctx()
        with mock.patch.object(gs, "list_goals", return_value=["G-1", "G-2"]):
            goalloop._note_burned_id(c, {"G-1"})
        self.assertIn("G-2", c.said[0])

    def test_the_goal_text_holds_the_row_rule(self):  # B33
        self.assertIn("Plan only what this row states", goal.ROW_RULE)

    def test_a_failed_slice_exits_non_zero(self):  # B43
        self.assertEqual(pj.exit_code({"exit": 2}), 2)
        self.assertEqual(pj.exit_code({"exit": 0}), 0)
        self.assertEqual(pj.exit_code("x"), 0)

    def test_the_probe_runs_without_credential_names(self):  # Q-1357
        seen = {}

        def runner(argv, **kw):
            seen.update(kw["env"])
            return types.SimpleNamespace(returncode=0, stdout=b"ok", stderr=b"")
        signin_assist.state_of("copilot", "/h", {"GH_TOKEN": "x", "GITHUB_TOKEN": "y", "PATH": "/bin"}, runner, lambda p: "/bin/copilot")
        self.assertNotIn("GH_TOKEN", seen)
        self.assertNotIn("GITHUB_TOKEN", seen)
        self.assertEqual(seen.get("PATH"), "/bin")

    def test_a_repeat_seat_line_is_given_once(self):  # B19
        roles = types.SimpleNamespace(judges=("a", "b"), reserve=None, repeats=("judge1",))
        shadow._ROTATION_SAID.clear()
        self.assertEqual(len(shadow.rotation_lines(roles, once=True)), 1)
        self.assertEqual(shadow.rotation_lines(roles, once=True), [])
        self.assertEqual(len(shadow.rotation_lines(roles)), 1)


if __name__ == "__main__":
    unittest.main()
