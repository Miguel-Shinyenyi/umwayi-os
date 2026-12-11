"""G-0135 T-01: an idle goal loop takes a moved `origin/main` and restarts itself (umwayi/goalloop.py,
umwayi/goalsync.py, umwayi/goal.py).

The set up is that of test_loop_take_main.py: a real git, a bare `origin` on this computer, and the fake supervisor,
publish and GitHub of the loop tests.
"""

import os
import subprocess
import sys
import unittest
from unittest import mock

from tests.goal import test_loop_take_main as take_tests
from tests.goal.fakeroot import REPO
from umwayi import goal as gl
from umwayi import goalloop, goalpush, goalrun as gr, goalstate as gs, goalsync

PUBLISH = "owner/project"


class RestartCase(take_tests.TakeCase):
    def setUp(self):
        super().setUp()
        self.publishing = False  # a task in review stays ready, so the next pass has nothing to do but wait

    def ready_and_behind(self):
        """T-01 is in review and the loop waits for its merge. Then origin/main moves."""
        self.add_origin()
        self.assertEqual(self.loop(self.goal, passes=1), 0, self.err)
        new = self.move_origin()
        self.out.clear()
        return new

    def loop_spied(self, passes=3):
        calls, patch = self.spied()
        with patch:
            code = self.loop(self.goal, passes=passes)
        return code, [argv for argv, _home in calls if "merge" in argv]


class IdleMoveTests(RestartCase):
    def test_an_idle_loop_takes_a_moved_origin_main_with_ff_only_says_one_line_and_ends_to_restart(self):
        new = self.ready_and_behind()
        code, merges = self.loop_spied()
        self.assertEqual(code, goalloop.RESTART)
        self.assertNotIn(goalloop.RESTART, (0, 1, 2, 3, 64))
        self.assertEqual(self.sha(), new)
        self.assertEqual(len(merges), 1)
        self.assertEqual(merges[0][merges[0].index("merge") + 1], "--ff-only")
        self.assertEqual([line for line in self.out if "main" in line], [goalloop.RESTART_LINE])
        self.assertEqual(self.naps, 0)
        self.assertEqual(self.started, [(self.goal, "T-01")])

    def test_a_move_made_before_a_start_restarts_the_loop_at_the_next_wait(self):
        new = self.behind()
        self.assertEqual(self.loop(self.goal, passes=5), goalloop.RESTART)
        self.assertEqual(self.sha(), new)
        self.assertEqual(self.started, [(self.goal, "T-01")])
        self.assertEqual(self.out.count(goalloop.RESTART_LINE), 1)

    def test_an_origin_main_that_did_not_move_means_no_restart_and_no_line(self):
        self.add_origin()
        self.assertEqual(self.loop(self.goal, passes=3), 0, self.err)
        self.assertNotIn("while idle", self.text())
        self.assertNotIn(goalloop.RESTART_LINE, self.out)
        self.assertEqual(self.naps, 1)

    def test_a_root_with_no_origin_main_waits_and_says_nothing_of_main_while_idle(self):
        self.assertEqual(self.loop(self.goal, passes=3), 0, self.err)
        self.assertNotIn("while idle", self.text())


class BusyTests(RestartCase):
    def assert_held(self, lock, why):
        self.ready_and_behind()
        old = self.sha()
        with lock:
            code, merges = self.loop_spied()
        self.assertEqual(code, 0, self.err)
        self.assertEqual(merges, [])
        self.assertEqual(self.sha(), old)
        self.assertNotIn(goalloop.RESTART_LINE, self.out)
        self.assertEqual(self.out.count(f"Loop: while idle, main was not updated: {why}."), 1)

    def test_a_running_helper_holds_the_update(self):
        self.assert_held(gr.run_lock(self.root), "a goal run is going")

    def test_a_running_publish_holds_the_update(self):
        self.assert_held(goalsync.publishing(self.root), "a publish or a repair is going")

    def test_a_running_repair_publish_holds_the_update(self):
        self.assert_held(gr.repair_lock(self.root), "a publish or a repair is going")

    def test_goal_publish_holds_the_update_for_as_long_as_it_pushes(self):
        self.ready_and_behind()
        old = self.sha()
        seen = []

        def push(*a, **kw):
            seen.append(goalsync.take_main_idle(self.root))
            return "ask"

        with mock.patch.object(goalpush, "push", push):
            self.assertEqual(gl.publish(self.ctx(), self.goal, "T-01", PUBLISH), 3)
        self.assertEqual([t.moved for t in seen], [False])
        self.assertEqual(self.sha(), old)
        self.assertTrue(goalsync.take_main_idle(self.root).moved)  # the publish ended: the lock is free again

    def test_two_publishes_do_not_hold_up_each_other(self):
        with goalsync.publishing(self.root), goalsync.publishing(self.root):
            pass


class CannotFastForwardTests(RestartCase):
    def test_a_diverged_main_is_only_said_once_stays_and_does_not_restart(self):
        self.ready_and_behind()
        (self.root / "mine.txt").write_text("mine\n", encoding="utf-8")
        take_tests.rs.git(self.root, "add", "mine.txt")
        take_tests.rs.git(self.root, "commit", "-q", "-m", "mine")
        old = self.sha()
        self.assertEqual(self.loop(self.goal, passes=3), 0, self.err)
        self.assertEqual(self.sha(), old)
        self.assertNotIn(goalloop.RESTART_LINE, self.out)
        self.assertEqual([line for line in self.out if "main was not updated" in line],
                         ["Loop: while idle, main was not updated: git refused the fast-forward to origin/main "
                          "(has main diverged from it?)."])


class CommandTests(RestartCase):
    def test_on_a_restart_the_command_names_itself_exits_3_and_starts_no_process(self):
        with mock.patch.object(goalloop, "run_loop", return_value=goalloop.RESTART), \
                mock.patch.object(os, "execv") as execv:
            code = gl.loop(self.ctx(), "all", 7)
        self.assertEqual(code, 3)
        execv.assert_not_called()
        self.assertEqual(self.out[-1], "Start it with: umwayi goal loop all --wait-seconds 7")

    def test_any_other_code_is_returned_as_it_is(self):
        for given in (0, 2, 3):
            with mock.patch.object(goalloop, "run_loop", return_value=given):
                self.assertEqual(gl.loop(self.ctx(), "all", 7), given)


if __name__ == "__main__":
    unittest.main()
