"""G-0703d (coordinator, with G-0703b Q-1434): in shadow mode a fix try that ends at the worktree cap is parked like a first run (no AskFirst, no exit 3);
outside shadow mode it is the old AskFirst. Real `fix_run`; only the run, the locks and the shadow read are stood in."""
import unittest
from unittest import mock

from tests import test_g0679c_close as base
from umwayi import goal as gl, goalrun as gr


class FixCapParkTests(unittest.TestCase):
    run_fix = base.FixTryCapTests.run_fix

    def test_shadow_mode_parks_it_with_one_line_and_exit_0(self):
        for word in ("worktree_cap", "worktree_cap_wait"):
            with mock.patch.object(gl, "_shadow_run", return_value=True):
                code, lines = self.run_fix(gr.Outcome(3, "failed", "builder", word))
            self.assertEqual(code, gl.OK)
            self.assertEqual(len(lines), 1)
            self.assertIn("NOT counted", lines[0])
            self.assertIn("next slice", lines[0])

    def test_outside_shadow_mode_it_still_asks_first(self):
        with mock.patch.object(gl, "_shadow_run", return_value=False), self.assertRaises(gl.AskFirst):
            self.run_fix(gr.Outcome(3, "failed", "builder", "worktree_cap"))


if __name__ == "__main__":
    unittest.main()
