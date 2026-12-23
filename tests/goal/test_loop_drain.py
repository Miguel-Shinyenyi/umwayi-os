"""G-0256: SIGUSR1 asks the goal loop to end after the work in hand, and a task whose supervisor was lost returns to the
queue as an open task row."""
import os
import signal
import unittest
from unittest import mock

from tests.goal import test_goal_loop as loop_tests
from umwayi import goalloop, goalstate as gs, taskqueue

needs_usr1 = unittest.skipUnless(hasattr(signal, "SIGUSR1"), "no SIGUSR1 on this platform")


class DrainTests(loop_tests.LoopCase):
    def drain(self):
        os.kill(os.getpid(), signal.SIGUSR1)

    @needs_usr1
    def test_a_drain_during_a_task_lets_it_end_and_starts_nothing_more(self):
        goal = self.g_ready(3)
        real = self.fake_supervise

        def supervise(env, g):
            self.drain()  # arrives while the task runs
            return real(env, g)

        self.fake_supervise = supervise
        self.assertEqual(self.loop(goal), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertEqual(self.states(goal)[0], "in review")  # the task in hand reached its own end
        self.assertEqual(self.out.count(goalloop.DRAIN_LINE), 1)
        self.assertEqual(self.naps, 0)

    @needs_usr1
    def test_a_drain_during_the_publish_starts_no_new_task_and_prepares_none(self):
        """G-0491: the drain came in the middle of a pass (the publish step); the pass used to go on to take main and start
        the next task. Now it says one line and ends before the preparation."""
        goal = self.g_ready(3)
        real = goalloop._publish

        def publish(ctx, st, every):
            real(ctx, st, every)
            self.drain()  # arrives while the pass is publishing, before the next task is picked

        prepared = []
        with mock.patch.object(goalloop, "_publish", publish), \
                mock.patch.object(goalloop.goalsync, "take_main", lambda root: prepared.append(1)):
            self.assertEqual(self.loop(goal), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertEqual(prepared, [])  # no merge of main, no worktree, no claim for a task that never builds
        self.assertEqual(self.states(goal), ["queued"] * 3)
        self.assertEqual(goalloop.NO_NEW_LINE, "Loop: no new task starts in this pass; the loop starts again after the panel step")
        self.assertEqual(self.out.count(goalloop.NO_NEW_LINE), 1)
        self.assertNotIn(goalloop.DRAIN_LINE, self.out)

    @needs_usr1
    def test_a_drain_during_a_wait_ends_the_loop_within_a_second_of_it(self):
        goal = self.g_ready(1)
        self.on_nap = lambda n: self.drain() if n == 2 else None
        self.assertEqual(self.loop(goal, wait=30), 0, self.err)
        self.assertEqual(self.naps, 2)
        self.assertIn(goalloop.DRAIN_LINE, self.out)

    @needs_usr1
    def test_a_drain_is_for_one_loop_only_and_the_old_handler_comes_back(self):
        goal = self.g_ready(2)
        seen = []
        old = signal.signal(signal.SIGUSR1, lambda *_a: seen.append(1))
        self.addCleanup(signal.signal, signal.SIGUSR1, old)
        self.on_nap = lambda n: self.drain()
        self.assertEqual(self.loop(goal, wait=5), 0)
        self.drain()  # after the loop: the handler of before
        self.assertEqual(seen, [1])
        self.out.clear()
        self.on_nap = None
        self.open_prs, self.merge_next = [], ["T-01"]
        self.assertEqual(self.loop(goal, passes=2), 0)  # a new loop does not remember the old drain
        self.assertNotIn(goalloop.DRAIN_LINE, self.out)

    def test_the_kill_switch_still_comes_first(self):
        goal = self.g_ready(1)
        goalloop._DRAIN.set()
        self.addCleanup(goalloop._DRAIN.clear)
        from umwayi import kill
        kill.turn_on(self.root, self.when)
        self.assertEqual(goalloop._halt(self.ctx(), goal)[0], goalloop.ASK)


class LostTests(loop_tests.LoopCase):
    def rows(self):
        return [r.title for r in taskqueue.list_rows(self.root) if r.status == "open"]

    def lose(self, goal, task="T-01"):
        gs.change_state(self.root, goal, task, "running", "start", when=self.when, now=self.clock())  # and no supervisor

    def test_a_task_whose_supervisor_ended_goes_back_to_the_queue_and_runs_again(self):
        goal = self.g_ready(2)
        self.lose(goal)
        self.assertEqual(self.dispatch(loop_tests.cs.ARGS["status"]()), 0, self.err)  # reading changes nothing
        self.assertEqual(self.states(goal)[0], "running")
        self.loop(goal, passes=1, observe=False)
        self.assertEqual(self.states(goal)[0], "in review")  # resumed, then run by the loop
        self.assertEqual(self.started[0], (goal, "T-01"))
        self.assertEqual(self.rows(), [])  # a task that goes on needs no row

    def test_after_three_resumes_the_task_is_stopped_and_gets_one_open_task_row(self):
        goal = self.g_ready(1)
        for n in range(gs.MAX_RESUMES):
            self.lose(goal)
            self.assertEqual(gs.mark_lost(self.root, when=self.when, now=self.clock(), holding=True), [(goal, "T-01")])
            t = gs.read_task(self.root, goal, "T-01")
            self.assertEqual((t["state"], t["reason"]), ("queued", "resumed"), n)
        self.lose(goal)
        self.loop(goal, passes=2, observe=False)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "supervisor"))
        title = taskqueue.gap_title(goal, "T-01", "lost")
        self.assertEqual(self.rows().count(title), 1)
        self.loop(goal, passes=2, observe=False)
        self.assertEqual(self.rows().count(title), 1)  # once

    def test_the_row_holds_ids_and_fixed_words_only(self):
        text = taskqueue.gap_recommendation("G-0007", "T-02", "lost")
        self.assertIn("goal G-0007 task T-02", text)
        self.assertIn("Answering this queue item starts nothing.", text)
        taskqueue.add_lost(self.root / "missing" / "deeper", [("G-0007", "T-02")], self.when)  # cannot be written: no error
        taskqueue.add_lost(self.root, None, self.when)


if __name__ == "__main__":
    unittest.main()
