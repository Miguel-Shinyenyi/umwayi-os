"""G-0047 T-03: the owner command `umwayi goal fix GOAL TASK --run` (one fix try of a failed task, through
`goalrun.run_fix_try`) and the fix try count in `goal status` (docs/goal-fix-loop-design.md, part 2).

The command runs in a real git root with fake agents started as real child processes through the spawn seam, as in
test_fix_try_runner.py. The guard of W19.1 is replaced in the dispatch tests (the root has no guidance.yaml); one test
keeps it and sees Ask me first.
"""

import os
import subprocess
import sys
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.fakeroot import REPO
from tests.goal.test_fix_try_runner import FixCase, fix_builder
from umwayi import cli
from umwayi import goal as gl
from umwayi import goalfix as gf
from umwayi import goalstate as gs

T1 = "T-01"


class Args:
    def __init__(self, goal, task, read=False, run=False):
        self.goal_command, self.goal, self.task, self.read, self.run = "fix", goal, task, read, run


class RunCmdCase(FixCase):
    def setUp(self):
        super().setUp()
        self.said, self.warned = [], []
        p = mock.patch.object(gl, "_guard", lambda ctx: None)
        p.start()
        self.addCleanup(p.stop)

    def ctx(self):
        return gl.Ctx(self.root, int(self.clock()), self.said.append, self.warned.append, tty=lambda: False,
                      gate=self.env.gate, env_kw=dict(clock=self.clock, mono=self.clock, sleep=self.sleep,
                                                      spawn=self.children.spawn, busy_wait=1.0))

    def cmd(self, goal, scripts=(), read=False, run=True):
        self.make_env(scripts)
        self.said, self.warned = [], []
        return gl.dispatch(self.ctx(), Args(goal, T1, read=read, run=run))

    def result_lines(self):
        """The said lines without the `Orientation:` notes of G-0716m (the options principle is in the prompt of each role)."""
        return [x for x in self.said if ": Orientation: options principle in prompt" not in x]

    def failing(self, n):
        return [{"steps": fix_builder(n), "spend": 1}, {"steps": rs.tester_steps(("fail",)), "spend": 1}]

    def passing(self, n):
        return [{"steps": fix_builder(n), "spend": 1}, {"steps": rs.tester_steps(), "spend": 1},
                {"steps": rs.check_steps(), "spend": 1}]

    def status(self, goal):
        self.make_env([])
        self.said, self.warned = [], []
        self.assertEqual(gl.status(self.ctx(), goal), 0)
        return list(self.said)

    def builders_started(self):
        return sum(1 for argv, _cwd in self.children.calls if argv[5] == "claude-build")


# ----------------------------------------------------------------------------------------------- the wiring


class WiringTests(unittest.TestCase):
    def test_run_is_a_flag_of_goal_fix(self):
        args = cli.build_parser().parse_args(["goal", "fix", "G-0001", T1, "--run"])
        self.assertEqual((args.goal_command, args.goal, args.task, args.run, args.read), ("fix", "G-0001", T1, True, False))
        args = cli.build_parser().parse_args(["goal", "fix", "G-0001", T1, "--read"])
        self.assertEqual((args.read, args.run), (True, False))

    def test_both_flags_on_the_command_line_are_64(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(cli.main(["goal", "fix", "G-0001", T1, "--read", "--run"]), 64)
            self.assertEqual(cli.main(["goal", "fix", "G-0001", T1]), 64)


# ----------------------------------------------------------------------------------------------- check 2


class RunTests(RunCmdCase):
    def test_a_failed_task_gets_exactly_one_passing_try_and_exit_0(self):
        goal = self.failed_task()
        code = self.cmd(goal, self.passing(1))
        self.assertEqual(code, 0, self.warned)
        self.assertEqual(self.builders_started(), 1)
        self.assertEqual(self.children.started(), 3)
        self.assertEqual(self.tries(goal), [(1, "passed")])
        self.assertEqual(self.record(goal)["state"], "in review")
        self.assertTrue(self.result_lines()[0].startswith(f"Fix try 1 of task {T1} of goal {goal} passed"), self.said)

    def test_a_failed_task_gets_exactly_one_failing_try_and_exit_0(self):
        goal = self.failed_task()
        code = self.cmd(goal, self.failing(1) + self.passing(2))
        self.assertEqual(code, 0, self.warned)
        self.assertEqual(self.builders_started(), 1)
        self.assertEqual(self.children.started(), 2)
        self.assertEqual(self.tries(goal), [(1, "failed")])
        self.assertEqual(self.record(goal)["state"], "failed")
        self.assertIn("Fix tries: 1 (1 failed).", self.result_lines()[0])

    def test_the_command_calls_run_fix_try_once(self):
        goal = self.failed_task()
        seen = []
        real = gl.gr.run_fix_try

        def spy(env, g, t, *a, **k):
            seen.append((g, t))
            return real(env, g, t, *a, **k)
        with mock.patch.object(gl.gr, "run_fix_try", spy):
            self.assertEqual(self.cmd(goal, self.passing(1)), 0, self.warned)
        self.assertEqual(seen, [(goal, T1)])

    def test_the_third_failed_try_is_exit_3_with_fix_cap(self):
        goal = self.failed_task()
        for n in (1, 2):
            self.assertEqual(self.cmd(goal, self.failing(n)), 0, self.warned)
        self.assertEqual(self.cmd(goal, self.failing(3)), 3)
        self.assertEqual(self.tries(goal), [(1, "failed"), (2, "failed"), (3, "failed")])
        t = self.record(goal)
        self.assertEqual((t["state"], t["reason"]), ("needs owner", gf.CAP_CAUSE))
        self.assertIn("cause fix_cap", self.warned[0])


# ----------------------------------------------------------------------------------------------- check 3


class RefusalTests(RunCmdCase):
    def assert_refused(self, goal, code=2):
        seq = self.record(goal)["seq"]
        events = len(self.events(goal)) if gs.events_path(self.root, goal, T1).exists() else 0
        self.assertEqual(self.cmd(goal, self.passing(1)), code)
        self.assertEqual(self.children.started(), 0)
        self.assertEqual(self.record(goal)["seq"], seq)
        after = len(self.events(goal)) if gs.events_path(self.root, goal, T1).exists() else 0
        self.assertEqual(after, events)
        self.assertEqual(self.said, [])

    def test_a_queued_task_is_exit_2_and_starts_nothing(self):
        goal = self.approved(n=1)
        self.assert_refused(goal)
        self.assertIn("is queued, not failed", self.warned[0])

    def test_a_task_in_review_is_exit_2_and_starts_nothing(self):
        goal = self.in_review_task()
        self.assert_refused(goal)
        self.assertIn("is in review, not failed", self.warned[0])

    def test_a_task_at_the_cap_is_exit_2_and_starts_nothing(self):
        goal = self.failed_task()
        for n in (1, 2, 3):
            self.cmd(goal, self.failing(n))
        self.assert_refused(goal)
        self.assertIn("is needs owner, not failed", self.warned[0])

    def test_a_missing_task_or_goal_is_exit_2(self):
        goal = self.failed_task()
        self.make_env([])
        self.assertEqual(gl.dispatch(self.ctx(), Args(goal, "T-02", run=True)), 2)
        self.assertEqual(gl.dispatch(self.ctx(), Args("G-0099", T1, run=True)), 2)
        self.assertEqual(self.children.started(), 0)

    def test_a_refusal_comes_before_the_guard(self):
        goal = self.approved(n=1)
        with mock.patch.object(gl, "_guard", mock.Mock(side_effect=AssertionError("guard called"))):
            self.assertEqual(self.cmd(goal, self.passing(1)), 2)

    def test_the_guard_saying_ask_is_exit_3_and_starts_nothing(self):
        goal = self.failed_task()
        with mock.patch.object(gl, "_guard", mock.Mock(side_effect=gl.AskFirst("the guard asks"))):
            self.assertEqual(self.cmd(goal, self.passing(1)), 3)
        self.assertEqual(self.children.started(), 0)
        self.assertEqual(self.tries(goal), [])

    def test_a_held_goal_lock_is_exit_3_and_starts_nothing(self):
        goal = self.failed_task()
        with gs.lock(self.root):
            self.assertEqual(self.cmd(goal, self.passing(1)), 3)
        self.assertEqual(self.children.started(), 0)


# ----------------------------------------------------------------------------------------------- check 4


class UsageTests(RunCmdCase):
    def test_both_read_and_run_are_exit_64_and_start_nothing(self):
        goal = self.failed_task()
        self.assertEqual(self.cmd(goal, self.passing(1), read=True, run=True), 64)
        self.assertEqual(self.children.started(), 0)
        self.assertEqual(self.said, [])
        self.assertEqual(self.tries(goal), [])

    def test_neither_flag_and_bad_ids_are_exit_64(self):
        goal = self.failed_task()
        self.assertEqual(self.cmd(goal, read=False, run=False), 64)
        self.make_env([])
        self.assertEqual(gl.dispatch(self.ctx(), Args("G-1", T1, run=True)), 64)
        self.assertEqual(gl.dispatch(self.ctx(), Args(goal, "T-1", run=True)), 64)
        self.assertEqual(self.children.started(), 0)


# ----------------------------------------------------------------------------------------------- checks 5 and 6


class StatusTests(RunCmdCase):
    def test_a_task_with_no_fix_try_shows_no_count(self):
        goal = self.failed_task()
        self.assertFalse(any("Fix tries" in line for line in self.status(goal)))

    def test_status_shows_the_count_after_fix_tries(self):
        goal = self.failed_task()
        self.cmd(goal, self.failing(1))
        lines = self.status(goal)
        self.assertIn("  Fix tries: 1 (1 failed, 0 passed). The cap is 3 failed tries.", lines)
        self.cmd(goal, self.passing(2))
        lines = self.status(goal)
        self.assertIn("  Fix tries: 2 (1 failed, 1 passed). The cap is 3 failed tries.", lines)

    def test_status_shows_fix_cap_and_3_tries_at_the_cap(self):
        goal = self.failed_task()
        for n in (1, 2, 3):
            self.cmd(goal, self.failing(n))
        lines = self.status(goal)
        self.assertIn(f"  Task {T1}  needs owner (fix_cap: fix_cap)", lines)
        self.assertIn("  Fix tries: 3 (3 failed, 0 passed). Cause fix_cap: the cap of 3 failed tries is reached, so umwayi "
                      "tries no more.", lines)


# ----------------------------------------------------------------------------------------------- check 7


class DocsTests(unittest.TestCase):
    def test_goals_md_says_the_w9_rule_changes_for_fix_tries_only(self):
        text = (REPO / "docs" / "goals.md").read_text(encoding="utf-8")
        self.assertIn("The W9 rule changes for fix tries only", text)
        self.assertIn("umwayi goal fix G-0007 T-02 --run", text)


# ----------------------------------------------------------------------------------------------- the real command line


class CommandLineTests(RunCmdCase):
    def umwayi(self, *args):
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-B", "-m", "umwayi", "--root", str(self.root), "goal", *args],
                              capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=120)

    def test_run_on_a_queued_task_is_exit_2(self):
        goal = self.approved(n=1)
        seq = self.record(goal)["seq"]
        p = self.umwayi("fix", goal, T1, "--run")
        self.assertEqual(p.returncode, 2, p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertEqual(self.record(goal)["seq"], seq)

    def test_read_and_run_together_is_exit_64(self):
        goal = self.approved(n=1)
        p = self.umwayi("fix", goal, T1, "--read", "--run")
        self.assertEqual(p.returncode, 64)
        self.assertEqual(p.stdout, "")


if __name__ == "__main__":
    unittest.main()
