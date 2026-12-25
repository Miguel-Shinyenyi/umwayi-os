"""G-0114: the goal loop gives a conflicting or CI failed pull request one repair try of at most 120 seconds. (G-0149) The
next task starts only when the pull request then neither conflicts with main nor has a failed CI run on its head.

The set up is that of test_goal_loop_conflict.py and test_goal_ci.py: GitHub is faked, git and the supervisor are real and
the helpers are fake child processes. The goals here have a second task. Time is faked at `goalrun._clock`: it jumps past
the limit as soon as the slow step has written its process id, so no test waits 120 seconds.
"""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_goal_ci as ci
from tests.goal import test_goal_loop_conflict as conflict
from umwayi import goalloop, goalrun as gr, goalstate as gs, kill

T1, T2 = "T-01", "T-02"
SLOW_CHECK = """import os, pathlib, time, unittest


class T(unittest.TestCase):
    def test_slow(self):
        pathlib.Path({marker!r}).write_text(str(os.getpid()))
        time.sleep(60)
"""


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class Repair:
    """Mixed into the two set ups: the next task that starts is recorded, and not run."""

    def watch_starts(self):
        self.starts = []

        def run_one(ctx, goal, task=None):
            self.starts.append(goal)
            return gr.Outcome(0, "in review", "checked", "waiting")

        patch = mock.patch.object(goalloop.gl, "_run_one", run_one)
        patch.start()
        self.addCleanup(patch.stop)

    def lines(self, word):
        return [line for line in self.out + self.err if word in str(line)]

    def slow_clock(self, marker, jump=120.0):
        patch = mock.patch.object(gr, "_clock", lambda: jump if marker.exists() else 0.0)
        patch.start()
        self.addCleanup(patch.stop)

    def marker(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name) / "pid"


class TwoTaskConflict(Repair, conflict.Case):
    def make_goal(self):
        task = {"goal": "Add one line to the list of lines now.", "context": [], "checks": list(self.checks),
                "size": 40, "files": ["lines.txt"]}
        plan = {"tasks": [task, dict(task, goal="Add one more line to the list of lines now.")]}
        steps = [{"result": "UMWAYI-PLAN", "body": plan}]
        self.assertEqual(self.call("start", conflict.cs.GOAL_TEXT, "claude-guide", 20,
                                   scripts=[{"steps": steps, "spend": 5}]), 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        self.assertEqual(self.g_approve(goal), 0, self.err)
        return goal

    def setUp(self):
        super().setUp()
        self.watch_starts()
        del self.out[:], self.err[:]


class MergeRepairTests(TwoTaskConflict):
    def test_one_merge_try_and_the_next_task_starts_in_the_same_pass(self):
        real = conflict.goalpush.merge_open

        def merge(*a, **kw):
            word = real(*a, **kw)
            self.github.mergeable = "MERGEABLE"  # what GitHub says of the pushed head
            return word

        with mock.patch.object(conflict.goalpush, "merge_open", merge):
            self.assertEqual(self.loop(passes=1), 0, self.err)
        self.assert_merged_and_pushed()
        self.assertEqual(self.order, ["tool", "check passed", "push"])
        self.assertEqual(self.starts, [self.goal])


class FailedMergeRepairTests(TwoTaskConflict):
    ours = "first, changed by the task\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first, changed by main\nlast\n"}

    def test_a_failed_try_says_one_line_is_not_tried_again_and_no_task_starts(self):
        # G-0127: a changed line starts one fix try before the owner is asked. The stand-in helper resolves nothing, so the
        # try fails, the owner is asked once, and nothing is tried again.
        self.assertEqual(self.loop(passes=3, helpers=1), 0, self.err)
        self.assert_unmoved()
        self.assertEqual(self.order, ["tool"])
        self.assertEqual(len(self.lines("Ask me first: pull request #7 conflicts with main")), 1, self.out + self.err)
        self.assertEqual(len(self.lines("so no new task starts")), 1, self.out + self.err)
        self.assertEqual(self.starts, [])


class SlowMergeRepairTests(TwoTaskConflict):
    theirs = {"other.txt": "from main\n"}

    def test_a_slow_check_is_cut_off_at_120_seconds_and_no_process_is_left(self):
        marker = self.marker()
        self.slow_clock(marker)
        real = conflict.goalconflict._run_check

        def slow(argv, worktree):
            Path(worktree, "tests", "test_mine.py").write_text(SLOW_CHECK.format(marker=str(marker)))
            return real(argv, worktree)

        began = time.monotonic()
        with mock.patch.object(conflict.goalconflict, "_run_check", slow):
            self.assertEqual(self.loop(passes=2), 0, self.err)
        self.assertLess(time.monotonic() - began, 40)
        self.assertEqual(goalloop.REPAIR_S, 120)
        self.assertFalse(alive(int(marker.read_text())))
        self.assertEqual(self.github.head(), self.head)
        self.assertNotIn("push", self.order)
        self.assertEqual(len(self.lines("cut off after 120 seconds")), 1, self.out + self.err)
        self.assertEqual(self.lines("Main merge"), self.lines("cut off after 120 seconds"))
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.starts, [])  # G-0149: the pull request still conflicts
        self.assertEqual(gs.read_task(self.root, self.goal, T1)["state"], "in review")


class TwoTaskCi(Repair, ci.CiCase):
    def approved(self, **kw):
        return super().approved(n=2)

    def setUp(self):
        super().setUp()
        self.look()  # the first failure: the existing step reruns the shard
        self.github.fails_again()
        self.reviewed = gs.read_task(self.root, self.goal, T1)["tip"]
        self.watch_starts()
        del self.out[:], self.err[:]

    def loop(self, scripts, passes=1):
        return goalloop.run_loop(self.ctx(scripts), self.goal, 1, passes, lambda s: None)

    def assert_still_in_review(self):
        t = gs.read_task(self.root, self.goal, T1)
        self.assertEqual((t["state"], t["tip"]), ("in review", self.reviewed))


class CiRepairTests(TwoTaskCi):
    def test_a_failed_shard_gets_one_try_and_no_task_starts_before_the_fix_is_published(self):
        self.assertEqual(self.loop(self.fix_scripts()), 0, self.err)
        self.assertEqual(self.tries(), ["passed"])
        self.assertEqual(self.ci_steps(), ["rerun", "fix"])
        self.assertEqual(self.starts, [])  # G-0149: the head of the pull request is still the failed one

    def test_a_failed_try_says_one_line_is_not_tried_again_and_no_task_starts(self):
        self.assertEqual(self.loop(self.fix_scripts(("fail",)), passes=3), 0, self.err)
        self.assertEqual(self.children.started(), 2)  # the builder and the tester, once
        self.assertEqual(self.tries(), ["failed"])
        self.assertEqual(self.lines("CI:"), self.lines("failed (check_failed)"), self.out + self.err)
        self.assertEqual(len(self.lines("CI:")), 1)
        self.assertEqual(self.starts, [])
        self.assert_still_in_review()

    def test_the_next_task_is_not_stacked_on_what_a_failed_try_left(self):
        self.loop(self.fix_scripts(("fail",)))
        left = rs.git(self.root, "rev-parse", self.branch)
        self.assertNotEqual(left, self.github.head)
        self.assertEqual(gr.reviewed_base(self.root, self.goal, T1, left), self.github.head)

    def test_a_slow_helper_is_cut_off_counts_no_try_and_leaves_no_process(self):
        marker = self.marker()
        self.slow_clock(marker, jump=gr.REPAIR_BUILDER_S + 1.0)  # past the builder limit, so the longer try is cut off
        spawned = []

        def spawn(*a, **k):
            proc = gr_spawn(*a, **k)
            spawned.append(proc)
            marker.write_text(str(proc.pid))
            return proc

        ctx = self.ctx([{"steps": [{"sleep": 60}], "spend": 1}])
        env = ctx.env()
        gr_spawn = env.spawn
        env.spawn = spawn
        began = time.monotonic()
        with mock.patch.object(type(ctx), "env", lambda _self: env):
            self.assertEqual(goalloop.run_loop(ctx, self.goal, 1, 2, lambda s: None), 0, self.err)
        self.assertLess(time.monotonic() - began, 40)
        self.assertEqual(len(spawned), 1)
        self.assertIsNotNone(spawned[0].poll())
        self.assertFalse(alive(spawned[0].pid))
        self.assertEqual(self.tries(), [])
        self.assert_still_in_review()
        self.assertEqual(len(self.lines("CI:")), 1, self.out + self.err)
        self.assertEqual(len(self.lines(f"cut off after {gr.REPAIR_BUILDER_S} seconds")), 1)
        self.assertEqual(self.starts, [])

    def test_the_kill_switch_stops_the_try_and_every_start(self):
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop(self.fix_scripts()), 3)
        self.assertEqual((self.children.started(), self.starts), (0, []))

    def test_the_owner_gate_stops_the_try_and_every_start(self):
        with mock.patch.object(goalloop, "_gate", lambda ctx: ["Waiting for you: a task needs you."]):
            self.assertEqual(self.loop(self.fix_scripts()), 0, self.err)
        self.assertEqual((self.children.started(), self.starts), (0, []))

    def test_a_try_that_ends_needing_the_owner_starts_nothing(self):
        answers = iter([[], ["Waiting for you: a task needs you."]])  # before the try, then after it
        with mock.patch.object(goalloop, "_gate", lambda ctx: next(answers)):
            self.loop(self.fix_scripts())
        self.assertEqual((self.tries(), self.starts), (["passed"], []))


class HealthyTests(TwoTaskCi):
    def test_a_mergeable_pull_request_with_green_ci_changes_nothing(self):
        self.github.passes()
        self.loop(())  # the rerun passed: the flake of the existing step is noted once
        first_said = len(self.lines("so the failure was a flake"))
        before, self.starts[:], self.out[:], self.err[:] = self.ci_steps(), [], [], []
        self.assertEqual(self.loop((), passes=2), 0, self.err)
        self.assertEqual((self.children.started(), self.tries(), self.ci_steps()), (0, [], before))
        self.assertEqual(len(self.github.made("rerun")), 1)
        self.assertEqual(self.lines("Main merge"), [])
        # G-0133: why this head is left alone, said once per cause and head. G-0634: the memory is shared by the loops of one process,
        # so the first loop said its `ci_tried` line (the rerun passed, a flake) and the second loop of the same root says none.
        self.assertEqual(first_said, 1)
        self.assertEqual(self.lines("already noted as a flake"), [])
        self.assertEqual(self.lines("CI"), [])
        self.assertEqual(self.starts, [self.goal] * 2)
        self.assert_still_in_review()


if __name__ == "__main__":
    unittest.main()
