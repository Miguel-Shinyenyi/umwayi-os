"""G-0149: the repair lock is one repair lane per root, and it covers every goal of that root (rule 10 of
docs/review-queue-design.md).

The set up is that of tests/goal/test_goal_repair_lock.py (real git, a fake GitHub, one conflicting pull request). A repair
of another goal or root is played by holding its lock. A builder of another task is played as `supervise` holds it: the run
lock shared, and the task recorded as running.
"""

import tempfile
import unittest
from unittest import mock

from tests.goal import test_goal_repair_lock as rl
from umwayi import goalconflict, goalloop, goalpush, goalrun as gr, goalstate as gs

T1 = rl.T1


class OneLanePerRootTests(rl.RepairCase):
    def test_a_held_repair_lock_of_one_root_does_not_stop_a_repair_in_a_second_root(self):
        with tempfile.TemporaryDirectory() as first_root, gr.repair_lock(first_root):
            self.step()  # the second root is self.root
            self.assert_merged_and_pushed()

    def test_a_held_repair_lock_stops_a_repair_of_a_task_of_another_goal_of_the_root(self):
        other = self.approved(1)
        self.assertNotEqual(other, self.goal)
        self.start_other()  # a third goal: its builder holds the run lock, so only the repair lock is between the two
        with gr.run_lock(self.root, shared=True):
            with goalloop._repair_locks(self.ctx(), other, T1) as alone:
                self.assertTrue(alone)  # G-0568: no longer the root alone
                self.step()
                self.assert_nothing_done()
            self.step()  # the lane is free again: the same repair goes through
        self.assert_merged_and_pushed()


class BesideABuilderTests(rl.RepairCase):
    def test_the_main_merge_its_checks_and_its_push_run_under_the_repair_lock(self):
        builder = self.start_other()
        seen = []

        def watched(name, real):
            def call(*a, **kw):
                seen.append((name, self.repair_lock_held()))
                return real(*a, **kw)

            return call

        real_git = goalpush._git

        def git(argv, **kw):
            if "push" in argv:
                seen.append(("push", self.repair_lock_held()))
            return real_git(argv, **kw)

        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, builder, T1), \
                mock.patch.object(goalpush, "_merge_tool", watched("merge", goalpush._merge_tool)), \
                mock.patch.object(goalconflict, "_run_check", watched("check", goalconflict._run_check)), \
                mock.patch.object(goalpush, "_git", git):
            self.step()
        self.assert_merged_and_pushed()
        self.assertEqual(seen, [("merge", True), ("check", True), ("push", True)])
        self.assertEqual(self.task_state(builder)[0], "running")
        self.assertFalse(self.repair_lock_held())


if __name__ == "__main__":
    unittest.main()
