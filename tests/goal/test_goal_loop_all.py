"""G-0076 T-01: `umwayi goal loop all`, the goal loop over every approved goal that is not stopped.

The fakes are those of test_goal_loop (a supervisor that moves the next queued task, a merge observation, one pull request
at a time), extended to several goals: merges are named as (goal, task) and each goal can end its tasks in its own way.
"""

import unittest
from unittest import mock

from tests.goal import test_goal_loop as tl
from umwayi import cli
from umwayi import goal as gl
from umwayi import goalloop
from umwayi import goalpr, goalpush
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import kill


class AllCase(tl.LoopCase):
    def setUp(self):
        super().setUp()
        self.endings = {}  # goal -> how its tasks end
        self.auto_merge = False  # the owner merges every task in review at once

    def fake_supervise(self, env, goal):
        self.ending = self.endings.get(goal, "in review")
        return super().fake_supervise(env, goal)

    def fake_publish(self, ctx, goal, only=None):
        if not self.publishing or self.open_prs:
            return
        for task in gs.list_tasks(self.root, goal):
            if (gs.read_task(self.root, goal, task)["state"] == "in review" and (goal, task) not in self.published
                    and only in (None, task)):
                self.published.append((goal, task))
                self.open_prs = [len(self.published)]
                return

    def fake_observe(self, env, goal):
        for task in gs.list_tasks(self.root, goal):
            if gs.read_task(self.root, goal, task)["state"] != "in review":
                continue
            if self.auto_merge or (goal, task) in self.merge_next:
                gs.change_state(self.root, goal, task, "merged", "observed", when=self.when, now=self.clock(), commit="b" * 40)
                self.open_prs = []

    def loop_all(self, passes=10):
        return self.loop(goalloop.ALL, passes=passes)

    def move(self, goal, task, state, reason, **kw):
        gs.change_state(self.root, goal, task, state, reason, when=self.when, now=self.clock(), **kw)

    def to_review(self, goal, task):
        self.move(goal, task, "running", "start")
        self.move(goal, task, "in review", "checked", branch=f"umwayi/{goal.lower()}-{task.lower()}", tip="b" * 40, spent_uu=10)


class CommandLineTests(AllCase):
    def test_the_command_line_accepts_loop_all(self):
        a = cli.build_parser().parse_args(["goal", "loop", "all"])
        self.assertEqual((a.goal_command, a.goal, a.wait_seconds), ("loop", "all", 60))
        r = self.umwayi("loop", "all")  # no goal at all: nothing is left to do
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_any_other_word_that_is_not_a_goal_id_is_64(self):
        for argv in (["loop", "ALL"], ["loop", "All"], ["loop", "every"], ["loop", "al"], ["loop", "all "], ["loop", ""],
                     ["loop", "G-1"], ["loop", "all", "--wait-seconds", "0"]):
            with self.subTest(argv=argv):
                r = self.umwayi(*argv)
                self.assertEqual(r.returncode, 64, r.stdout + r.stderr)

    def test_dispatch_runs_the_tasks_under_all(self):
        goal = self.g_ready(1)
        self.publishing = False
        self.auto_merge = True
        with mock.patch.object(goalpush, "origin_repo", lambda root: None):
            self.assertEqual(self.dispatch(tl.args(goalloop.ALL)), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])


class WhichGoalsTests(AllCase):
    def test_all_runs_two_approved_goals_and_starts_nothing_for_an_unapproved_or_stopped_goal(self):
        stopped = self.g_ready(1)
        self.assertEqual(self.call("stop", stopped), 0, self.err)
        first, second = self.g_ready(2), self.g_ready(1)
        unapproved = self.g_start(1)
        self.auto_merge = True
        self.assertEqual(self.loop_all(), 0, self.err)
        self.assertEqual(self.started, [(first, "T-01"), (first, "T-02"), (second, "T-01")])
        self.assertEqual(self.states(first) + self.states(second), ["merged"] * 3)
        self.assertEqual(gs.list_tasks(self.root, unapproved), [])
        self.assertNotIn(stopped, [g for g, _t in self.started])

    def test_stopping_one_goal_does_not_end_the_loop(self):
        first, second = self.g_ready(3), self.g_ready(1)
        self.publishing = False  # two tasks of the first goal stay ready, so the loop waits
        self.on_nap = lambda n: (self.call("stop", first), setattr(self, "publishing", True))
        self.loop_all(passes=4)
        self.assertEqual(self.started, [(first, "T-01"), (first, "T-02"), (second, "T-01")])


class PublishTests(AllCase):
    def two_ready_goals(self):
        first, second = self.g_ready(2), self.g_ready(1)
        for goal, task in ((first, "T-01"), (first, "T-02"), (second, "T-01")):
            self.to_review(goal, task)
        return first, second

    def one_pass(self, open_prs):
        """One pass with the real auto publish; only the checked publish itself is replaced and records each call."""
        calls = []

        def checked(ctx, goal, task, repo, own_only):
            calls.append((goal, task))
            return 0, None
        with mock.patch.object(gr, "observe_merges", lambda env, goal: None), \
                mock.patch.object(gr, "supervise", side_effect=AssertionError("started")), \
                mock.patch.object(goalpush, "origin_repo", lambda root: "owner/project"), \
                mock.patch.object(goalpr, "open_numbers", lambda repo: list(open_prs)), \
                mock.patch.object(gl, "_publish_checked", checked):
            self.assertEqual(goalloop.run_loop(self.ctx(), goalloop.ALL, 1, 1, self.nap), 0, self.err)
        return calls

    def test_all_publishes_only_one_ready_task_when_no_pull_request_is_open(self):
        first, _second = self.two_ready_goals()
        self.assertEqual(self.one_pass([]), [(first, "T-01")])

    def test_all_publishes_nothing_while_a_pull_request_is_open(self):
        self.two_ready_goals()
        self.assertEqual(self.one_pass([7]), [])
        self.assertIn("Publish waits: pull request #7 is open", self.text())


class OwnerGateTests(AllCase):
    """The owner, 2026-12-13: a task that needs the owner halts only its own goal. Before this it held every start: one
    task that waited for an answer (G-0171 T-01) kept three approved tasks of another goal idle for hours."""

    def test_a_task_that_needs_the_owner_halts_only_its_own_goal_and_is_named(self):
        first, second = self.g_ready(1), self.g_ready(2)
        self.move(second, "T-01", "needs owner", "unclear")
        self.assertEqual(self.loop_all(passes=3), 0, self.err)
        self.assertEqual(self.started, [(first, "T-01")])  # the other goal goes on
        self.assertEqual(self.states(second), ["needs owner", "queued"])  # nothing more of the goal that waits starts
        self.assertIn(f"Waiting for you: goal {second} task T-01 needs you (unclear). Nothing more of goal {second} starts "
                      "until you answer; the other goals go on.", self.text())

    def test_a_task_that_ends_needing_the_owner_lets_the_next_goal_start(self):
        first, second = self.g_ready(2), self.g_ready(1)
        self.endings[first] = "needs owner"
        self.assertEqual(self.loop_all(passes=3), 0, self.err)
        self.assertEqual(self.started, [(first, "T-01"), (second, "T-01")])
        self.assertEqual(self.states(first)[1], "queued")  # the second task of the goal that waits is not started
        self.assertIn(f"Handled, no action for you: goal {first} task T-01 needs goal creation (reason ask): gap row Q-", self.text())  # G-0547: its gap row is open

    def test_records_that_cannot_be_read_still_hold_every_start(self):
        first, second = self.g_ready(1), self.g_ready(1)
        real = gs.read_goal

        def read(root, goal):
            if goal == second:
                raise gs.GoalError("the goal file cannot be read")
            return real(root, goal)

        with mock.patch.object(goalloop.gs, "read_goal", read):
            lines, goals, unreadable = goalloop._gate_all(self.ctx(), own_goal_only=True)
        self.assertTrue(unreadable)
        self.assertTrue(any(f"the records of goal {second} cannot be read. Nothing more starts." in line for line in lines))


class FailedTaskTests(AllCase):
    def test_a_failed_task_halts_only_its_own_goal(self):
        first, second = self.g_ready(2), self.g_ready(1)
        self.endings[first] = "failed"
        self.auto_merge = True
        self.assertEqual(self.loop_all(), 2)
        self.assertEqual(self.started, [(first, "T-01"), (second, "T-01")])
        self.assertEqual(self.states(first), ["failed", "queued"])
        self.assertEqual(self.states(second), ["merged"])
        self.assertIn(f"goal {first} is halted", self.text())

    def test_a_failed_task_that_halts_its_goal_is_fed_to_goal_creation_once(self):
        # G-0502: a failed task that stays failed is a gap, like a wait (G-0495): one queue row, once per goal, task and reason
        # G-0711b (E38-19): a task with a fix try left is the loop's work and makes no gap row; only a task all its tries were used on halts its goal
        from umwayi import goalfix, taskqueue
        first, _second = self.g_ready(2), self.g_ready(1)
        self.endings[first] = "failed"
        with mock.patch.object(goalfix, "failed_tries", lambda events: goalfix.MAX_TRIES):
            self.loop_all()
            self.loop_all()
        rows = [r for r in taskqueue.open_tasks(self.root) if " parked as " in r.title]
        self.assertEqual(len(rows), 1, self.text())
        self.assertIn(f"{first} T-01 parked as fix_cap", rows[0].title)  # the reason a capped task is parked under (G-0711b)

    def test_an_error_that_leaves_no_failed_record_still_ends_the_loop(self):
        self.g_ready(1)
        # G-0715i: the words `record` and `unlogged` and a task left `running` are now a fault of that task (the lane goes on, see
        # tests/test_g0715i_loop_robustness.py); any other error that leaves no failed record still ends the loop
        with mock.patch.object(self, "fake_supervise", lambda env, g: gr.Outcome(2, "", "", "state")):
            self.assertEqual(self.loop_all(), 2)
        self.assertEqual(self.naps, 0)


class ExitCodeTests(AllCase):
    def test_all_exits_3_on_the_kill_switch(self):
        self.g_ready(1)
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop_all(), 3)
        self.assertEqual(self.started, [])

    def test_all_exits_3_when_the_kill_switch_comes_on_during_a_wait(self):
        first = self.g_ready(3)
        self.publishing = False
        self.on_nap = lambda n: kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop_all(), 3)
        self.assertEqual((self.naps, self.started), (1, [(first, "T-01"), (first, "T-02")]))

    def test_all_exits_0_when_every_task_is_merged(self):
        first, second = self.g_ready(1), self.g_ready(1)
        for goal in (first, second):
            self.to_review(goal, "T-01")
            self.move(goal, "T-01", "merged", "observed", commit="b" * 40)
        self.assertEqual(self.loop_all(), 0, self.err)
        self.assertEqual((self.started, self.naps), ([], 0))

    def test_all_exits_2_when_only_goals_with_a_failed_task_remain(self):
        failed, done = self.g_ready(2), self.g_ready(1)
        self.move(failed, "T-01", "running", "start")
        self.move(failed, "T-01", "failed", "builder", spent_uu=10)
        self.to_review(done, "T-01")
        self.move(done, "T-01", "merged", "observed", commit="b" * 40)
        self.assertEqual(self.loop_all(), 2)
        self.assertEqual((self.started, self.naps), ([], 0))
        self.assertIn(f"only halted goals remain ({failed})", self.text())


if __name__ == "__main__":
    unittest.main()
