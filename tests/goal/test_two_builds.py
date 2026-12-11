"""G-0256 L-03 and L-02: two task runs of different tasks go at once on one root, each under its own task lock; a task is
lost only when its own lock is free; the update of main waits for a planning run."""
import unittest

from tests.goal import runsupport as rs
from tests.goal import test_loop_take_main as take_tests
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import goalsync


class LockTests(rs.RunCase):
    def test_the_run_lock_has_readers_and_a_task_lock_has_one_holder(self):
        with gr.run_lock(self.root, shared=True), gr.run_lock(self.root, shared=True):
            self.assertFalse(gr.run_free(self.root))  # a probe that asks for the root alone
            with self.assertRaises(gs.GoalLockBusy):
                with gr.run_lock(self.root):
                    pass
        self.assertTrue(gr.run_free(self.root))
        self.assertTrue(gs.task_free(self.root, "G-0001", "T-01"))  # no file yet, and the probe makes none
        self.assertFalse((self.root / gs.task_lock_rel("G-0001", "T-01")).exists())
        with gs.task_lock(self.root, "G-0001", "T-01"):
            self.assertFalse(gs.task_free(self.root, "G-0001", "T-01"))
            self.assertTrue(gs.task_free(self.root, "G-0001", "T-02"))
            with self.assertRaises(gs.GoalLockBusy):
                with gs.task_lock(self.root, "G-0001", "T-01"):
                    pass
        self.assertTrue(gs.task_free(self.root, "G-0001", "T-01"))
        for goal, task in (("../x", "T-01"), ("G-0001", "T-1"), (None, "T-01")):
            with self.assertRaises(gs.GoalError):
                with gs.task_lock(self.root, goal, task):
                    pass

    def test_a_running_task_is_lost_only_when_its_own_lock_is_free(self):
        one, two = self.approved(1), self.approved(1)
        for goal in (one, two):
            self.move(goal, "T-01", "running", "start")
        with gs.task_lock(self.root, one, "T-01"):  # the supervisor of the first is alive
            self.assertEqual(gs.find_lost(self.root, holding=True), [(two, "T-01")])
            gs.mark_lost(self.root, when=self.when, now=self.clock(), holding=True)
        self.assertEqual((self.state(one, "T-01"), self.state(two, "T-01")), ("running", "queued"))

    def test_a_second_loop_takes_the_task_of_another_goal_when_the_first_goals_task_is_held(self):
        from tests.goal import goalsupport
        from umwayi import goal as gl
        one, two = self.approved(1), self.approved(1)
        ctx = gl.Ctx(self.root, int(self.clock()), self.out.append, self.out.append)
        self.assertEqual(gl._next_runnable(ctx, None, set()), (one, "T-01"))
        with gs.task_lock(self.root, one, "T-01"):  # another loop is about to run it
            self.assertEqual(gl._next_runnable(ctx, None, set()), (two, "T-01"))
            with gs.task_lock(self.root, two, "T-01"):
                self.assertIsNone(gl._next_runnable(ctx, None, set()))
        self.assertIsNotNone(goalsupport)

    def test_a_second_run_of_the_same_task_starts_nothing(self):
        goal = self.approved(1)
        self.make_env(self.good_scripts())
        with gs.task_lock(self.root, goal, "T-01"):
            out = gr.supervise(self.env, goal)
        self.assertEqual((out.exit, out.state, out.word), (0, "queued", "waiting"))
        self.assertEqual(self.children.started(), 0)

    def test_a_second_task_runs_from_start_to_review_while_the_first_is_still_in_its_builder(self):
        """A logbook write must run in the main thread, so the second supervisor is called from inside the first one's
        watch (its sleep), while the first builder's process is still running. Before L-03 the run lock refused it."""
        one, two = self.approved(1), self.approved(1)
        tail = [{"steps": rs.tester_steps(), "spend": 2}, {"steps": rs.check_steps(), "spend": 1}]
        self.make_env([{"steps": rs.builder_steps(two, "T-01"), "spend": 5}] + tail)
        env_two, kids_two = self.env, self.children
        seen = {}

        def sleep(seconds):
            if "second" not in seen and self.children.started() == 1:
                seen["first while the second starts"] = self.state(one, "T-01")
                seen["second"] = gr.supervise(env_two, two)
                seen["first after the second ended"] = (self.state(one, "T-01"), self.children.procs[0].poll())
            self.sleep(seconds)

        slow = {"steps": [{"sleep": 4}] + rs.builder_steps(one, "T-01"), "spend": 5}
        self.make_env([slow] + tail, sleep=sleep)
        out = gr.supervise(self.env, one)
        for p in kids_two.procs:
            p.wait()
        self.assertEqual((seen["second"].exit, self.state(two, "T-01")), (0, "in review"), self.out)
        self.assertEqual(seen["first while the second starts"], "running")
        self.assertEqual(seen["first after the second ended"], ("running", None))  # its builder was still going
        self.assertEqual((out.exit, self.state(one, "T-01")), (0, "in review"), self.out)
        self.assertEqual((self.children.started(), kids_two.started()), (3, 3))


class TakeMainTests(take_tests.TakeCase):
    def test_main_is_not_moved_while_a_planning_run_or_a_task_run_is_going(self):
        self.behind()
        before = self.sha()
        with gr.plan_lock(self.root):
            taken = goalsync.take_main(self.root)
        self.assertEqual((taken.moved, self.sha()), (False, before))
        self.assertIn("a planning run is going", taken.line)
        with gr.run_lock(self.root, shared=True):  # one task run
            taken = goalsync.take_main(self.root)
        self.assertEqual((taken.moved, self.sha()), (False, before))
        self.assertIn("a goal run is going", taken.line)
        self.assertTrue(goalsync.take_main(self.root).moved)


if __name__ == "__main__":
    unittest.main()
