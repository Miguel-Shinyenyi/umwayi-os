"""G-0102: the goal loop repairs a conflicting pull request under goal.repair.lock, also beside a running builder.
G-0568: the repair holds the SHARED run lock and the task lock of the repaired task, so it goes on beside builds of other tasks;
only a holder of the root alone (the update of main) or a run of the repaired task itself stops it.

The set up is that of test_goal_loop_conflict.py (real git, a fake GitHub) and of test_goal_ci.py. The run of another
process is played by holding the run lock and recording a task as running.
"""

import contextlib
import unittest
from unittest import mock

from tests.goal import test_goal_ci as ci
from tests.goal import test_goal_loop_conflict as lc
from umwayi import goalci, goalloop, goallog, goalpush, goalrun as gr, goalstate as gs, kill

T1 = lc.T1


class RepairCase(lc.Case):
    def start_other(self):
        """Another goal whose task is running."""
        other = self.approved(1)
        self.start(other)
        return other

    def start(self, goal, **kw):
        gs.change_state(self.root, goal, T1, "running", "start", when=self.when, now=self.clock(), role="builder",
                        agent="claude-build", cap_uu=5, base="a" * 40, **kw)

    def step(self, **kw):
        goalloop._conflict(self.ctx(**kw), goalloop._State())

    def merge_events(self):
        events = goallog.read(gs.events_path(self.root, self.goal, T1).read_bytes())[0]
        return [e["data"]["result"] for e in events if e["kind"] == goallog.MAIN_MERGE_KIND]

    def repair_lock_held(self):
        try:
            with gr.repair_lock(self.root):
                return False
        except gs.GoalLockBusy:
            return True


class BesideABuilderTests(RepairCase):
    def test_the_loop_merges_checks_and_pushes_with_no_force_under_the_repair_lock(self):
        other = self.start_other()
        seen = []
        real = goalpush._git

        def git(argv, **kw):
            if "push" in argv or "fetch" in argv:
                seen.append((list(argv), self.repair_lock_held()))
            return real(argv, **kw)

        with gr.run_lock(self.root, shared=True), mock.patch.object(goalpush, "_git", git):
            self.assertEqual(self.loop(), 0, self.err)
        self.assert_merged_and_pushed()
        self.assertEqual(self.order, ["tool", "check passed", "push"])
        self.assertEqual([held for _argv, held in seen], [True, True])
        push = seen[-1][0]
        self.assertFalse([w for w in push if w.startswith(("--force", "+")) or w == "-f"], push)
        self.assertEqual(self.merge_events(), ["pushed"])
        self.assertEqual(self.task_state(other)[0], "running")
        self.assertFalse(self.repair_lock_held())


class NothingBesideTests(RepairCase):
    def test_a_holder_of_the_root_alone_means_nothing_is_done(self):  # G-0568: the update of main, not a run
        with gr.run_lock(self.root):
            self.loop(passes=2)
        self.assert_nothing_done()
        self.assertEqual(self.merge_events(), [])

    def test_the_repaired_task_running_means_nothing_is_done(self):
        self.start(self.goal, fix_try=True)
        with gr.run_lock(self.root, shared=True), gs.task_lock(self.root, self.goal, T1):  # its own supervisor holds the task lock
            self.step()
        self.assert_nothing_done()

    def test_the_repaired_task_that_starts_after_it_was_picked_is_left_alone(self):
        self.start_other()

        stack = contextlib.ExitStack()

        def runs(*a):
            self.start(self.goal, fix_try=True)
            stack.enter_context(gs.task_lock(self.root, self.goal, T1))
            return []

        with stack, gr.run_lock(self.root, shared=True), mock.patch.object(goalci, "read_runs", runs):
            self.step()
        self.assert_nothing_done()


class OneRepairAtATimeTests(RepairCase):
    def test_a_held_repair_lock_stops_a_repair_with_the_run_lock_free(self):
        with gr.repair_lock(self.root):
            self.loop(passes=2)
        self.assert_nothing_done()
        self.loop()
        self.assert_merged_and_pushed()

    def test_a_held_repair_lock_stops_a_repair_beside_a_builder(self):
        self.start_other()
        with gr.run_lock(self.root, shared=True), gr.repair_lock(self.root):
            self.step()
        self.assert_nothing_done()

    def test_a_head_dealt_with_while_this_loop_looked_is_not_repaired_again(self):
        def runs(*a):
            goalloop._merge_record(self.ctx(), self.goal, T1, "asked", lc.PR, self.head)
            return []

        with mock.patch.object(goalci, "read_runs", runs):
            self.step()
        self.assert_nothing_done()


class GatesBesideABuilderTests(RepairCase):
    def setUp(self):
        super().setUp()
        self.start_other()

    def test_the_kill_switch_means_no_merge_no_push_and_no_row(self):
        kill.turn_on(self.root, self.when)
        with gr.run_lock(self.root, shared=True):
            self.step()
        self.assert_nothing_done()

    def test_no_yes_rule_for_goal_publish_means_no_merge_no_push_and_no_row(self):
        path = self.root / "rules.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace(lc.PUBLISH_YES, ""), encoding="utf-8")
        with gr.run_lock(self.root, shared=True):
            self.step()
        self.assert_nothing_done()


class BusyGoalLockCase(RepairCase):
    def step_with_a_goal_lock_taken_by(self, name):
        """The running builder takes the goal lock when `name` of goalpush is called and lets it go at the first wait."""
        self.start_other()
        held, waits = [], []
        real = getattr(goalpush, name)

        def take(*a, **kw):
            result = real(*a, **kw)
            cm = gs.lock(self.root)
            cm.__enter__()
            held.append(cm)
            return result

        def sleep(seconds):
            waits.append(seconds)
            while held:
                held.pop().__exit__(None, None, None)

        with gr.run_lock(self.root, shared=True), mock.patch.object(goalpush, name, take):
            self.step(sleep=sleep)
        self.assertEqual(waits, [gr.LOCK_WAIT_S])


class BusyGoalLockAfterPushTests(BusyGoalLockCase):
    def test_the_main_merge_event_is_not_lost(self):
        self.step_with_a_goal_lock_taken_by("_push_logged")
        self.assert_merged_and_pushed()
        self.assertEqual(self.merge_events(), ["pushed"])


class BusyGoalLockBeforeAskTests(BusyGoalLockCase):
    theirs = {"breaks.txt": "main breaks the task's check\n"}  # asks at once; a `conflict` waits for the run (G-0127)

    def test_neither_the_queue_row_nor_the_event_is_lost(self):
        self.step_with_a_goal_lock_taken_by("_merge_tool")
        self.assertNotIn("push", self.order)
        self.assertEqual(self.github.head(), self.head)
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.merge_events(), ["asked"])


class CiBesideARepairTests(ci.CiCase):
    def test_no_fix_try_starts_while_the_repair_lock_is_held_and_a_later_pass_starts_it(self):
        self.look()
        self.github.fails_again()
        with gr.repair_lock(self.root):
            self.assertFalse(self.look(self.fix_scripts()))
        self.assertEqual(self.children.started(), 0)
        self.assertEqual(self.ci_steps(), ["rerun"])
        self.assertEqual(self.tries(), [])
        self.assertTrue(self.look(self.fix_scripts()), self.said)  # the same loop: nothing was put on hold
        self.assertEqual(self.tries(), ["passed"])

    def test_a_passed_fix_try_is_not_published_while_the_repair_lock_is_held(self):
        self.look()
        self.github.fails_again()
        self.assertTrue(self.look(self.fix_scripts()), self.said)
        with gr.repair_lock(self.root):
            self.assertFalse(self.look())
        self.assertEqual([e for e in self.events() if e["kind"] == goallog.FIX_PUBLISH_KIND], [])
        self.assertEqual(self.held, set())


if __name__ == "__main__":
    unittest.main()
