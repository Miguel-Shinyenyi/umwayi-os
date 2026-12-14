"""G-0052 T-02: after `goal run` ends a task in review, it runs the next runnable queued task of any approved goal, until one
task beyond the open pull request is ready, within budgets.

The supervisor is replaced by a small fake that moves the next queued task to a state and says how it ended, and the auto
publish is replaced by a fake that records a publish. What is tested is the loop of `umwayi/goal.py` and the two readers of
`umwayi/goalrun.py` (`next_queued`, `budget_block`).
"""

import subprocess
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class RefillCase(cs.CmdCase):
    ending = "in review"  # how the fake supervisor ends each task it starts
    publishing = True  # whether the fake auto publish opens a draft pull request

    def setUp(self):
        super().setUp()
        self.started = []
        self.published = set()
        self.said = []

    def fake_supervise(self, env, goal):
        task = gr.next_queued(self.root, goal)
        if task is None:
            return gr.Outcome(0, "in review", "checked", "waiting")
        self.started.append((goal, task))
        gs.change_state(self.root, goal, task, "running", "start", when=self.when, now=self.clock())
        if self.ending == "in review":
            gs.change_state(self.root, goal, task, "in review", "checked", when=self.when, now=self.clock(),
                            branch=f"umwayi/{goal.lower()}-{task.lower()}", tip="b" * 40, spent_uu=10)
            return gr.Outcome(0, "in review", "checked", "in_review")
        if self.ending == "failed":
            gs.change_state(self.root, goal, task, "failed", "builder", when=self.when, now=self.clock(), spent_uu=10)
            return gr.Outcome(2, "failed", "builder", "agent_exit_2")
        if self.ending == "stopped":
            gs.change_state(self.root, goal, task, "stopped", "owner", when=self.when, now=self.clock(), spent_uu=10)
            return gr.Outcome(2, "stopped", "owner", "owner_stop")
        return gr.Outcome(3, "needs owner", "ask", "rules_said_ask")

    def fake_publish(self, ctx, goal, only=None):
        """One pull request at a time, as the real publish: nothing is published while a published task is still in review."""
        if not self.publishing:
            return {}
        waiting = [(g, t) for g in gs.list_goals(self.root) for t in gs.list_tasks(self.root, g)
                   if gs.read_task(self.root, g, t)["state"] == "in review"]
        if any(p in waiting for p in self.published):
            return {}
        for g, t in waiting:
            if g == goal and only in (None, t):
                self.published.add((g, t))
                return {}
        return {}

    def run_goal(self, goal, exit_wanted=None):
        c = self.ctx()
        with mock.patch.object(gr, "supervise", self.fake_supervise), \
                mock.patch.object(gl, "auto_publish", self.fake_publish), \
                mock.patch.object(gl, "_published", lambda ctx, g, t: (g, t) in self.published):
            code = gl.run(c, goal)
        if exit_wanted is not None:
            self.assertEqual(code, exit_wanted, self.err)
        return code

    def g_approved(self, tasks=1):
        goal = self.g_start(tasks)
        self.assertEqual(self.g_approve(goal, goal_budget_uu=200), 0, self.err)
        return goal

    def states(self, goal):
        return [gs.read_task(self.root, goal, t)["state"] for t in gs.list_tasks(self.root, goal)]


class RefillTests(RefillCase):
    def test_a_task_in_review_is_followed_by_the_next_queued_task_with_no_new_command(self):
        goal = self.g_approved(3)
        self.run_goal(goal, 0)
        self.assertEqual(self.started, [(goal, "T-01"), (goal, "T-02")])
        self.assertIn(f"Refill: goal {goal} task T-02 starts next.", self.out)

    def test_the_next_task_of_another_approved_goal_starts_too(self):
        first = self.g_approved(1)
        second = self.g_approved(1)
        self.assertNotEqual(first, second)
        self.run_goal(first, 0)
        self.assertEqual(self.started, [(first, "T-01"), (second, "T-01")])

    def test_no_further_task_starts_once_a_task_in_review_is_ready_and_not_published(self):
        goal = self.g_approved(3)
        self.run_goal(goal, 0)
        self.assertEqual(self.states(goal), ["in review", "in review", "queued"])  # T-02 is ready, T-03 waits
        self.assertEqual(len(self.started), 2)

    def test_a_first_task_that_could_not_be_published_is_ready_so_nothing_more_starts(self):
        self.publishing = False
        goal = self.g_approved(2)
        self.run_goal(goal, 0)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertEqual(self.states(goal), ["in review", "queued"])

    def test_a_run_that_started_nothing_does_not_refill(self):
        goal = self.g_approved(1)
        self.run_goal(goal, 0)
        self.started.clear()
        self.run_goal(goal, 0)  # the one task is in review: the fake says waiting
        self.assertEqual(self.started, [])


class StopTests(RefillCase):
    def test_no_further_task_starts_after_a_task_fails_is_stopped_or_needs_the_owner(self):
        for ending, code in (("failed", 2), ("stopped", 2), ("needs owner", 3)):
            with self.subTest(ending):
                self.ending = ending
                self.started.clear()
                goal = self.g_approved(2)
                self.run_goal(goal, code)
                self.assertEqual(self.started, [(goal, "T-01")])
                self.assertEqual(gs.read_task(self.root, goal, "T-02")["state"], "queued")

    def test_a_goal_that_is_not_approved_or_is_stopped_is_skipped(self):
        first = self.g_approved(1)
        planned = self.g_start(1)  # a plan that waits for approval
        stopped = self.g_approved(1)
        self.assertEqual(self.call("stop", stopped), 0, self.err)
        self.assertFalse(gs.read_goal(self.root, planned)["approved"])
        self.run_goal(first, 0)
        self.assertEqual(self.started, [(first, "T-01")])


class BudgetTests(RefillCase):
    def test_a_task_that_would_pass_the_goal_budget_is_not_started_and_one_line_names_it(self):
        goal = self.g_start(2)
        self.assertEqual(self.g_approve(goal, task_budget_uu=30, goal_budget_uu=80), 0, self.err)
        self.assertIsNone(gr.budget_block(self.root, goal, "T-02"))  # 80 - 20 (plan) = 60 left, T-02 needs 30
        real = gs.read_task

        def read(root, g, t):
            r = real(root, g, t)
            return dict(r, spent_uu=45) if (g, t) == (goal, "T-01") else r  # T-01 spent more than the goal can spare
        with mock.patch.object(gs, "read_task", read):
            self.assertEqual(gr.budget_block(self.root, goal, "T-02"), "goal")  # 60 - 45 = 15 left, T-02 needs 30

    def test_the_loop_prints_one_line_for_the_budget_and_starts_nothing(self):
        goal = self.g_approved(2)
        with mock.patch.object(gr, "budget_block", lambda root, g, t: "goal"):
            self.run_goal(goal, 0)
        self.assertEqual(self.started, [(goal, "T-01")])
        lines = [l for l in self.out if "would pass its" in l]
        self.assertEqual(lines, [f"Refill: goal {goal} task T-02 is not started, it would pass its goal budget."])

    def test_a_spent_task_budget_is_named_as_the_task_budget(self):
        goal = self.g_approved(2)
        real = gs.read_task

        def read(root, g, t):
            r = real(root, g, t)
            return dict(r, spent_uu=30) if (g, t) == (goal, "T-02") else r
        with mock.patch.object(gs, "read_task", read):
            self.assertEqual(gr.budget_block(self.root, goal, "T-02"), "task")
            self.run_goal(goal, 0)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertTrue(any(l.endswith("it would pass its task budget.") for l in self.out), self.out)


class NeverMergesTests(RefillCase):
    def test_the_refill_never_merges_and_never_marks_a_pull_request_ready(self):
        goal = self.g_approved(3)
        main = rs.git(self.root, "rev-parse", "main")
        calls = []
        real_popen, real_run = subprocess.Popen, subprocess.run

        def watch(argv):
            words = [str(a) for a in argv] if isinstance(argv, (list, tuple)) else [str(argv)]
            calls.append(words)
            self.assertFalse("merge" in words or "ready" in words or "push" in words, words)

        def popen(argv, *a, **kw):
            watch(argv)
            return real_popen(argv, *a, **kw)

        def run(argv, *a, **kw):
            watch(argv)
            return real_run(argv, *a, **kw)
        with mock.patch.object(subprocess, "Popen", popen), mock.patch.object(subprocess, "run", run):
            self.run_goal(goal, 0)
        self.assertEqual(len(self.started), 2)
        self.assertEqual(rs.git(self.root, "rev-parse", "main"), main)
        self.assertFalse(any("merged" == s for s in self.states(goal)))


if __name__ == "__main__":
    unittest.main()
