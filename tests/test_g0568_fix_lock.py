"""G-0568 (owner order 2026-12-24): a fix try or a repair of ONE task holds the shared run lock and that task's own lock, works in the
task's own worktree on its own branch, and runs beside builds of other tasks and goals. Only the update of main, the writer of the goal
branch and publishing keep the root. A fix try that moves the tip of a task marks the later tasks `restack_wanted`."""
import os
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_stacked_tasks as st
from tests.goal.test_fix_try_runner import fix_builder
from umwayi import goal as gl
from umwayi import goalci
from umwayi import goalloop
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import goalsync


class LockTests(rs.RunCase):
    def test_a_fix_try_runs_while_a_build_of_another_goal_holds_the_shared_lock(self):
        one, two = self.approved(1), self.approved(1)
        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, two, "T-01"):  # a build of goal two
            with gr.task_try_locks(self.root, one, "T-01"):
                self.assertFalse(gs.task_free(self.root, one, "T-01"))
                self.assertFalse(gs.task_free(self.root, two, "T-01"))  # the build keeps its own lock
            self.assertTrue(gs.task_free(self.root, one, "T-01"))
            self.assertFalse(gs.task_free(self.root, two, "T-01"))

    def test_two_fix_tries_of_different_tasks_run_together(self):
        one = self.approved(2)
        with gr.task_try_locks(self.root, one, "T-01"), gr.task_try_locks(self.root, one, "T-02"):
            self.assertFalse(gs.task_free(self.root, one, "T-01"))
            self.assertFalse(gs.task_free(self.root, one, "T-02"))

    def test_a_fix_try_of_the_same_task_twice_is_refused_by_the_task_lock(self):
        one = self.approved(1)
        with gr.task_try_locks(self.root, one, "T-01"):
            with self.assertRaises(gs.GoalLockBusy) as cm:
                with gr.task_try_locks(self.root, one, "T-01"):
                    pass
            self.assertIn("T-01", str(cm.exception))

    def test_a_fix_try_of_a_task_that_a_build_runs_is_refused(self):
        one = self.approved(1)
        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, one, "T-01"):
            with self.assertRaises(gs.GoalLockBusy):
                with gr.task_try_locks(self.root, one, "T-01"):
                    pass

    def test_the_lock_of_the_try_is_gone_after_it(self):
        one = self.approved(1)
        with gr.task_try_locks(self.root, one, "T-01"):
            pass
        self.assertTrue(gr.run_free(self.root))
        self.assertTrue(gs.task_free(self.root, one, "T-01"))

    def test_take_main_waits_for_a_fix_try_and_for_a_running_task(self):
        one = self.approved(1)
        with gr.task_try_locks(self.root, one, "T-01"):
            with self.assertRaises(gs.GoalLockBusy):
                with gr.run_lock(self.root):  # the update of main takes the root alone
                    pass
            self.assertTrue(goalsync.take_main(self.root).busy)
        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, one, "T-01"):
            with self.assertRaises(gs.GoalLockBusy):
                with gr.run_lock(self.root):
                    pass
            self.assertTrue(goalsync.take_main(self.root).busy)

    def test_a_fix_try_started_while_take_main_wants_the_root_waits(self):
        one = self.approved(1)
        self.root.joinpath(gr.RUN_WANT_REL).write_text("1", encoding="ascii")  # another process (the loop with take_main) wants the root
        with self.assertRaises(gs.GoalLockBusy) as cm:
            with gr.task_try_locks(self.root, one, "T-01"):
                pass
        self.assertIn("waits for the running tasks to end", str(cm.exception))
        self.assertTrue(gs.task_free(self.root, one, "T-01"))  # the task lock was never taken

    def test_the_goal_branch_has_one_writer_per_goal(self):
        one, two = self.approved(1), self.approved(1)
        with gr.goal_branch_lock(self.root, one):
            with self.assertRaises(gs.GoalLockBusy):
                with gr.goal_branch_lock(self.root, one):
                    pass
            with gr.goal_branch_lock(self.root, two):  # another goal goes on
                pass
        with self.assertRaises(gs.GoalError):
            with gr.goal_branch_lock(self.root, "../x"):
                pass

    def test_a_repair_takes_the_task_locks_and_no_longer_the_root(self):
        one, two = self.approved(1), self.approved(1)
        ctx = gl.Ctx(self.root, int(self.clock()), self.out.append, self.out.append)
        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, two, "T-01"):  # a build is running
            with goalloop._repair_locks(ctx, one, "T-01") as alone:
                self.assertTrue(alone)
                self.assertFalse(gs.task_free(self.root, one, "T-01"))
            with self.assertRaises(gs.GoalLockBusy):  # but not the repair of the task that is built
                with goalloop._repair_locks(ctx, two, "T-01"):
                    pass

    def test_no_fix_path_calls_want_run_or_takes_the_root_alone(self):
        for mod, names in ((goalci, ("_second_failure", "_second_goal_failure")), (goalloop, ("_repair_locks", "_retry_failed")),
                           (gl, ("fix_run",))):
            for name in names:
                src = __import__("inspect").getsource(getattr(mod, name))
                self.assertNotIn("want_run", src, name)
                self.assertNotIn("gr.run_lock(", src, name)


class FixBesideBuildTests(st.StackCase):
    def fix_t01(self, n):
        self.make_env([{"steps": fix_builder(n), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                       {"steps": rs.check_steps(), "spend": 1}])
        return gr.run_fix_try(self.env, self.goal, "T-01")

    def test_a_fix_try_goes_on_beside_a_build_of_another_goal_and_corrupts_nothing(self):
        self.t01_in_review()
        other = self.approved(1)
        before = gs.read_task(self.root, other, "T-01")
        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, other, "T-01"):  # a build of the other goal holds its locks
            with gr.task_try_locks(self.root, self.goal, "T-01"):
                out = self.fix_t01(1)
        self.assertEqual((out.exit, out.state), (0, "in review"), out)
        self.assertEqual(gs.read_task(self.root, other, "T-01"), before)  # the other goal's record is as it was
        t = gs.read_task(self.root, self.goal, "T-01")
        self.assertEqual(rs.git(self.root, "rev-parse", t["branch"]), t["tip"])
        self.assertFalse(self.root.joinpath(gr.RUN_WANT_REL).exists())  # no want_run: nothing waited for the root

    def test_the_try_counts_in_the_goal_budget_while_a_build_of_the_same_goal_is_running(self):
        self.t01_in_review(n=3)
        self.make_env([])
        self.move(self.goal, "T-02", "running", "start")  # a build of the same goal is going
        run = gr._FixRun(self.env, self.goal, "T-01", fix_budget_uu=7)
        left = run.account().goal_left()
        run.spent["builder"] = 5  # this try spent 5 UU
        self.assertEqual(run.account().goal_left(), left - 5)
        self.assertEqual(run.fix_budget, 7)

    def test_a_passed_fix_try_marks_the_later_tasks_that_stacked_on_it(self):
        self.t01_in_review(n=3)
        out = self.supervise(st.scripts(self.goal, "T-02", 2))  # T-02 is built on the tip of T-01
        self.assertEqual(out.state, "in review", out)
        old_tip = gs.read_task(self.root, self.goal, "T-01")["tip"]
        out = self.fix_t01(1)
        self.assertEqual(out.state, "in review", out)
        self.assertNotEqual(gs.read_task(self.root, self.goal, "T-01")["tip"], old_tip)
        self.assertEqual(gs.read_task(self.root, self.goal, "T-02")[gs.RESTACK_KEY], ["T-01"])
        self.assertNotIn(gs.RESTACK_KEY, gs.read_task(self.root, self.goal, "T-01"))
        self.assertNotIn(gs.RESTACK_KEY, gs.read_task(self.root, self.goal, "T-03"))  # a queued task builds on the new tip by itself
        self.assertTrue(any("want a restack" in line for line in self.out))


class RestackTests(rs.RunCase):
    def test_only_later_built_tasks_are_marked_and_once(self):
        goal = self.approved(4, goal_budget=200)
        for task in ("T-01", "T-02", "T-03"):
            self.move(goal, task, "running", "start")
            self.move(goal, task, "in review", "checked", branch=f"umwayi/{goal.lower()}-{task.lower()}", tip="a" * 40)
        self.assertEqual(gs.mark_restack(self.root, goal, "T-01"), ["T-02", "T-03"])
        self.assertEqual(gs.mark_restack(self.root, goal, "T-01"), [])  # marked once
        self.assertEqual(gs.mark_restack(self.root, goal, "T-02"), ["T-03"])
        self.assertEqual(gs.read_task(self.root, goal, "T-03")[gs.RESTACK_KEY], ["T-01", "T-02"])
        self.assertEqual(gs.read_task(self.root, goal, "T-02")[gs.RESTACK_KEY], ["T-01"])
        self.assertNotIn(gs.RESTACK_KEY, gs.read_task(self.root, goal, "T-04"))  # queued

    def test_the_field_must_be_a_list_of_task_ids(self):
        goal = self.approved(2)
        t = gs.read_task(self.root, goal, "T-02")
        for bad in ("T-01", ["x"], ["T-01", "T-01"], [1]):
            with self.assertRaises(gs.GoalError):
                gs.write_task(self.root, goal, "T-02", dict(t, **{gs.RESTACK_KEY: bad}))
        gs.write_task(self.root, goal, "T-02", dict(t, **{gs.RESTACK_KEY: ["T-01"]}))
        self.assertEqual(gs.read_task(self.root, goal, "T-02")[gs.RESTACK_KEY], ["T-01"])


if __name__ == "__main__":
    unittest.main()
