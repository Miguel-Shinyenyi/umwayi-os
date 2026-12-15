"""G-0214: two root isolation of the repair lock. Each root has its own repair lane (rule 10 of
docs/review-queue-design.md).

The second root is that of tests/goal/test_goal_repair_lock.py (real git, a fake GitHub, one conflicting pull request).
The first root is another folder, and a repair in it is played by holding its repair lock.
"""

import tempfile
import unittest
from unittest import mock

from tests.goal import test_goal_repair_lock as rl
from umwayi import goalpush, goalrun as gr, goalstate as gs


class TwoRootRepairLockTests(rl.RepairCase):
    def assert_held(self, root):
        with self.assertRaises(gs.GoalLockBusy), gr.repair_lock(root):
            pass

    def test_a_second_root_repair_proceeds_while_the_first_root_holds_its_repair_lock(self):
        """Two root isolation: a held repair lock stops repairs of its own root only. While the first root holds its
        repair lock, the second root takes its own and merges and pushes its repair."""
        held_at_push = []
        real_git = goalpush._git

        with tempfile.TemporaryDirectory() as first_root, gr.repair_lock(first_root):
            def git(argv, **kw):
                if "push" in argv:
                    held_at_push.append((self.repair_lock_held(), self.root))
                    self.assert_held(first_root)
                return real_git(argv, **kw)

            with mock.patch.object(goalpush, "_git", git):
                with gr.repair_lock(self.root):  # the second root's own lock does stop its repair
                    self.step()
                    self.assert_nothing_done()
                self.step()  # only the first root's lock is held now
            self.assert_merged_and_pushed()
            self.assertEqual(held_at_push, [(True, self.root)])
            self.assert_held(first_root)  # the second root's repair did not let go of the first root's lock


if __name__ == "__main__":
    unittest.main()
