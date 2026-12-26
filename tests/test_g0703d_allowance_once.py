"""Q-1446 (G-0703d): when the allowance of a task was said `not added yet`, the grant that follows says once that it is added now, for the same goal
and task. A grant with no earlier `not added yet` line is as before. Real `_grant_allowance`; only the cap read is stood in."""
import dataclasses
from unittest import mock

from tests.goal import cmdsupport as cs
from umwayi import goal as gl, goalstate as gs


class Once(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.goal = self.g_approved()
        t = gs.read_task(self.root, self.goal, "T-01")
        gs.write_task(self.root, self.goal, "T-01", dict(t, spent_uu=500))
        gs.change_state(self.root, self.goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())

    def grant(self):
        from tests.test_muse_try_06 import _open_units
        (self.root / "units.yaml").write_text(_open_units("open"), encoding="utf-8")
        return gl._grant_allowance(dataclasses.replace(self.ctx(), panel="panel_answer"), self.goal, "T-01", "fix_cap")

    def capped(self):
        return mock.patch.object(gl.gg, "leftover", lambda root, goal, task=None: [("cap", "8")])

    def test_the_grant_after_a_not_added_yet_line_says_so_once(self):
        with self.capped():
            self.assertIn("not added yet", self.grant()[0])
        first = self.grant()  # the task can start now
        self.assertEqual(sum("is added now" in line for line in first), 1, first)
        self.assertIn("UU added", first[0])
        self.assertFalse(gl._pending_path(self.ctx(), self.goal, "T-01").exists())

    def test_a_second_not_added_yet_line_does_not_fire_the_note_early(self):
        with self.capped():
            self.grant()
            self.grant()
        self.assertEqual(sum("is added now" in line for line in self.grant()), 1)

    def test_a_grant_with_no_earlier_line_is_the_plain_grant(self):
        lines = self.grant()
        self.assertNotIn("added now", " ".join(lines))
        self.assertIn("UU added", lines[0])
