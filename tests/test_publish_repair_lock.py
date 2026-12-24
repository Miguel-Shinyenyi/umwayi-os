"""G-0116: the goal loop publishes a passed fix try under goal.repair.lock, also beside a builder in another worktree.

The set up is that of tests/goal/test_loop_publish_fix.py (real git, a fake GitHub, one passed fix try). The run of
another process is played by holding the run lock and recording a task as running.
"""

import contextlib
import unittest
from unittest import mock

from tests.goal import test_loop_publish_fix as lp
from umwayi import goalci, goalloop, goallog, goalpublish, goalpush, goalrun as gr, goalstate as gs, kill

T1 = lp.T1


class Case(lp.Case):
    def start(self, goal, **kw):
        gs.change_state(self.root, goal, T1, "running", "start", when=self.when, now=self.clock(), role="builder",
                        agent="claude-build", cap_uu=5, base="a" * 40, **kw)

    def start_other(self):
        """Another goal whose task is running, so its builder is in another worktree."""
        other = self.approved(1)
        self.start(other)
        return other

    def look(self, **kw):
        """One CI step, as one pass of the loop makes it."""
        self.lines = []
        return goalci.step(self.ctx(**kw), self.lines.append, set())

    def publish_events(self):
        events = goallog.read(gs.events_path(self.root, self.goal, T1).read_bytes())[0]
        return [e["data"]["tip"] for e in events if e["kind"] == goallog.FIX_PUBLISH_KIND]

    def held(self, lock):
        try:
            with lock(self.root):
                return False
        except gs.GoalLockBusy:
            return True

    def locks_at_push(self):
        """Records (repair lock held, run lock held) at each push."""
        seen = []
        real = goalpush._git

        def git(argv, **kw):
            if "push" in argv:
                seen.append((self.held(gr.repair_lock), self.held(gr.run_lock)))
            return real(argv, **kw)

        p = mock.patch.object(goalpush, "_git", git)
        p.start()
        self.addCleanup(p.stop)
        return seen

    def assert_not_published(self):
        self.assert_nothing_pushed()
        self.assertEqual(self.publish_events(), [])


class BesideABuilderTests(Case):
    def test_a_loop_pass_pushes_the_fix_tip_under_the_repair_lock(self):
        other = self.start_other()
        seen = self.locks_at_push()
        with gr.run_lock(self.root, shared=True):
            self.assertEqual(self.loop(), 0, self.err)  # `loop` also checks that no AI helper started
        self.assertEqual(self.github.head(), self.new, self.said())
        self.assertEqual(self.pushes, [f"{self.new}:refs/heads/{self.branch}"])
        self.assertEqual(seen, [(True, True)])
        self.assertEqual(self.publish_events(), [self.new])
        self.assertEqual(self.task_state(other)[0], "running")
        self.assertFalse(self.held(gr.repair_lock))

    def test_with_the_run_lock_free_the_publish_holds_both_locks(self):
        seen = self.locks_at_push()
        self.loop()
        self.assertEqual(seen, [(True, True)])

    def test_a_goal_lock_the_builder_holds_for_a_moment_is_waited_for(self):
        self.start_other()
        held, waits = [], []
        real = goalpublish.decide

        def decide(*a, **kw):
            if not held and not waits:
                cm = gs.lock(self.root)
                cm.__enter__()
                held.append(cm)
            return real(*a, **kw)

        def sleep(seconds):
            waits.append(seconds)
            while held:
                held.pop().__exit__(None, None, None)

        with gr.run_lock(self.root, shared=True), mock.patch.object(goalpublish, "decide", decide):
            self.assertTrue(self.look(sleep=sleep), self.lines)
        self.assertEqual(waits, [gr.LOCK_WAIT_S])
        self.assertEqual(self.github.head(), self.new, self.lines)


class NoBuilderElsewhereTests(Case):
    def test_a_holder_of_the_root_alone_means_nothing_is_pushed(self):  # G-0568: the update of main, not a run
        with gr.run_lock(self.root):
            self.loop(passes=2)
        self.assert_not_published()
        self.assertIn("holds a goal lock", self.said())
        self.loop()  # nothing was marked: a later pass publishes
        self.assertEqual(self.github.head(), self.new, self.said())

    def test_the_published_task_that_starts_to_run_means_nothing_is_pushed(self):
        self.start_other()
        real = goalci._unpublished_fix

        def unpublished(*a):
            found = real(*a)
            self.start(self.goal, fix_try=True)
            return found

        stack = contextlib.ExitStack()

        def locked(*a):
            found = unpublished(*a)
            stack.enter_context(gs.task_lock(self.root, self.goal, T1))  # the task's own supervisor holds its lock
            return found

        with stack, gr.run_lock(self.root, shared=True), mock.patch.object(goalci, "_unpublished_fix", locked):
            self.assertFalse(self.look())
        self.assert_not_published()


class OneRepairAtATimeTests(Case):
    def test_a_held_repair_lock_stops_the_publish_with_the_run_lock_free(self):
        with gr.repair_lock(self.root):
            self.loop(passes=2)
        self.assert_not_published()

    def test_a_held_repair_lock_stops_the_publish_beside_a_builder(self):
        self.start_other()
        with gr.run_lock(self.root, shared=True), gr.repair_lock(self.root):
            self.assertFalse(self.look())
        self.assert_not_published()

    def test_a_tip_published_while_this_loop_looked_is_not_published_again(self):
        real = goalloop._repair_locks

        def locks(ctx, goal, task):
            goallog.Writer(gs.events_path(self.root, goal, task), lambda: ctx.now).open().append(
                goallog.FIX_PUBLISH_KIND, {"pr": lp.PR, "tip": self.new})
            return real(ctx, goal, task)

        with mock.patch.object(goalloop, "_repair_locks", locks):
            self.assertFalse(self.look())
        self.assert_nothing_pushed()
        self.assertEqual(self.publish_events(), [self.new])


class GatesBesideABuilderTests(Case):
    def setUp(self):
        super().setUp()
        self.start_other()

    def test_the_kill_switch_means_nothing_is_pushed(self):
        kill.turn_on(self.root, self.when)
        with gr.run_lock(self.root, shared=True):
            self.assertEqual(self.loop(passes=2), 3)
        self.assert_not_published()

    def test_a_kill_switch_turned_on_during_the_pass_means_nothing_is_pushed(self):
        self.github.on_view = lambda: kill.turn_on(self.root, self.when)
        with gr.run_lock(self.root, shared=True):
            self.assertFalse(self.look())
        self.assert_not_published()
        self.assertIn("kill switch is on", "\n".join(self.lines))

    def test_no_yes_rule_for_goal_publish_means_nothing_is_pushed(self):
        path = self.root / "rules.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace(lp.PUBLISH_YES, ""), encoding="utf-8")
        with gr.run_lock(self.root, shared=True):
            self.loop(passes=2)
        self.assert_not_published()
        self.assertIn("goal_publish rule did not say Yes", self.said())


if __name__ == "__main__":
    unittest.main()
