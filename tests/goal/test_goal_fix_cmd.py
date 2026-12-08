"""G-0017 T-01: the owner command `umwayi goal fix GOAL TASK --read`. It prints the try 1 fix packet of a failed or
needs-owner task (umwayi/goalfix.py) and writes nothing. Exit 0 printed, 2 a task in another state or a record that
cannot be read, 64 usage."""

import json
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace

from tests.goal import goalsupport
from tests.goal.fakeroot import REPO
from tests.goal.test_goalfix import snapshot
from umwayi import cli
from umwayi import goal as gl
from umwayi import goallog
from umwayi import goalpacket as gp
from umwayi import goalstate as gs

GOAL = "G-0013"
SECRET = "G0017-SECRET-log-text-never-printed"
CHECKS = [f"Check number {i} of the piece can be answered pass or fail." for i in range(1, 6)]


def plan_bytes():
    return json.dumps({"tasks": [{"goal": "Do the numbered piece of work number 1 now.", "context": [],
                                  "checks": CHECKS, "size": 40,
                                  "files": ["umwayi/piece1.py", "tests/goal/test_piece1.py"]}]}).encode("utf-8")


def fix_args(goal, task, read=True):
    return SimpleNamespace(goal_command="fix", goal=goal, task=task, read=read)


class GoalFixCmdTests(goalsupport.GoalCase):
    def setUp(self):
        super().setUp()
        self.out, self.err = [], []

    def ctx(self):
        return gl.Ctx(self.root, int(self.clock()), self.out.append, self.err.append, tty=lambda: False)

    def call(self, goal, task, read=True):
        return gl.dispatch(self.ctx(), fix_args(goal, task, read))

    def goal_13(self):
        """Goal G-0013 with one task of five checks, approved and queued (twelve goals are made before it)."""
        for _ in range(12):
            self.started()
        goal = self.started()
        self.assertEqual(goal, GOAL)
        gs.record_plan(self.root, goal, gp.parse_plan(plan_bytes()), "claude-guide", when=self.when, now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide", model="sonnet",
                        effort="high", task_budget_uu=30, goal_budget_uu=100, per_day=500, when=self.when,
                        now=self.clock())
        return goal

    def ended(self, state, reason, verdicts=("pass", "fail", "pass", "pass", "unclear")):
        goal = self.goal_13()
        self.move(goal, "T-01", "running", "start")
        w = goallog.Writer(gs.events_path(self.root, goal, "T-01"), self.clock).open()
        w.append("started", {"role": "tester", "agent": "kiro-test", "cap_uu": 5, "pid": 42})
        for i, v in enumerate(verdicts, 1):
            w.append("check_result", {"n": i, "verdict": v})
        self.move(goal, "T-01", state, reason)
        with open(gs.events_path(self.root, goal, "T-01"), "ab") as f:
            f.write(f'{{"text": "{SECRET}"}}\n'.encode("utf-8"))
        (gs.goal_dir(self.root, goal) / "tester.log").write_text(f"FAIL: x\n{SECRET}\n", encoding="utf-8")
        return goal

    # ---- the wiring

    def test_fix_is_a_goal_command_with_a_required_read_flag(self):
        self.assertIn("fix", cli.GOAL_COMMANDS)
        self.assertIn("fix", gl.COMMANDS)
        args = cli.build_parser().parse_args(["goal", "fix", GOAL, "T-01", "--read"])
        self.assertEqual((args.goal_command, args.goal, args.task, args.read), ("fix", GOAL, "T-01", True))
        self.assertEqual(cli.main(["goal", "fix", GOAL, "T-01"]), 64)  # --read is required

    def test_fix_calls_read_fix_with_try_1(self):
        goal = self.ended("failed", "tester")
        seen = []
        real = gl.goalfix.read_fix

        def spy(root, g, t, try_n=1):
            seen.append((g, t, try_n))
            return real(root, g, t, try_n)
        gl.goalfix.read_fix = spy
        try:
            self.assertEqual(gl.fix(self.ctx(), goal, "T-01"), 0)
        finally:
            gl.goalfix.read_fix = real
        self.assertEqual(seen, [(goal, "T-01", 1)])

    # ---- what it prints

    def test_a_failed_task_prints_the_try_the_reason_and_the_failed_checks(self):
        goal = self.ended("failed", "tester")
        self.assertEqual(self.call(goal, "T-01"), 0, self.err)
        self.assertEqual(self.out[0], "Fix of task T-01 of goal G-0013, try 1 of 3.")
        self.assertIn("State: failed (reason: tester).", self.out)
        self.assertIn("Failed checks: 2, 5.", self.out)
        self.assertEqual(self.err, [])

    def test_the_output_holds_the_fix_goal_sentence_and_the_task_checks(self):
        goal = self.ended("failed", "tester")
        self.assertEqual(self.call(goal, "T-01"), 0, self.err)
        self.assertIn("Goal: Fix the failing checks of task T-01 of goal G-0013.", self.out)
        for i, c in enumerate(CHECKS, 1):
            self.assertIn(f"Check {i}: {c}", self.out)
        text = "\n".join(self.out)
        self.assertNotIn(SECRET, text)
        self.assertNotIn("FAIL:", text)

    def test_a_needs_owner_task_prints_its_reason(self):
        goal = self.ended("needs owner", "unclear", ("pass", "unclear", "pass", "pass", "pass"))
        self.assertEqual(self.call(goal, "T-01"), 0, self.err)
        self.assertIn("State: needs owner (reason: unclear).", self.out)
        self.assertIn("Failed checks: 2.", self.out)

    # ---- the refusals

    def test_a_task_in_another_state_is_exit_2(self):
        goal = self.goal_13()  # T-01 is queued
        before = snapshot(self.root)
        self.assertEqual(self.call(goal, "T-01"), 2)
        self.assertEqual(self.out, [])
        self.assertTrue(self.err and self.err[0].startswith("No: Task T-01 of goal G-0013 is not failed or needs owner"))
        self.assertEqual(snapshot(self.root), before)

    def test_an_unreadable_record_is_exit_2(self):
        goal = self.ended("failed", "tester")
        (gs.goal_dir(self.root, goal) / "T-01.json").write_text("{ not json", encoding="utf-8")
        self.assertEqual(self.call(goal, "T-01"), 2)
        self.assertEqual(self.out, [])
        self.assertTrue(self.err and self.err[0].startswith("No: The record of task T-01 of goal G-0013 cannot be read"))

    def test_a_missing_task_or_goal_is_exit_2(self):
        goal = self.ended("failed", "tester")
        self.assertEqual(self.call(goal, "T-02"), 2)
        self.assertEqual(self.call("G-0099", "T-01"), 2)
        self.assertEqual(self.out, [])

    def test_usage_errors_are_exit_64(self):
        goal = self.ended("failed", "tester")
        self.assertEqual(self.call("G-13", "T-01"), 64)
        self.assertEqual(self.call(goal, "T-1"), 64)
        self.assertEqual(self.call(goal, "T-01", read=False), 64)
        self.assertEqual(self.out, [])

    # ---- it writes nothing

    def test_the_goal_folder_holds_the_same_files_with_the_same_bytes_after_the_command(self):
        goal = self.ended("failed", "tester")
        gdir = gs.goal_dir(self.root, goal)
        before, root_before = snapshot(gdir), snapshot(self.root)
        self.assertEqual(self.call(goal, "T-01"), 0, self.err)
        self.assertEqual(snapshot(gdir), before)
        self.assertEqual(snapshot(self.root), root_before)

    # ---- the real command line

    def umwayi(self, *args):
        env = dict(os.environ, PYTHONPATH=str(REPO), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, "-B", "-m", "umwayi", "--root", str(self.root), "goal", *args],
                              capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=120)

    def test_the_command_line_prints_the_packet_and_exits_0(self):
        goal = self.ended("failed", "tester")
        gdir = gs.goal_dir(self.root, goal)
        before = snapshot(gdir)
        p = self.umwayi("fix", goal, "T-01", "--read")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Fix of task T-01 of goal G-0013, try 1 of 3.", p.stdout)
        self.assertIn("Failed checks: 2, 5.", p.stdout)
        self.assertEqual(snapshot(gdir), before)

    def test_the_command_line_without_read_is_exit_64(self):
        goal = self.ended("failed", "tester")
        p = self.umwayi("fix", goal, "T-01")
        self.assertEqual(p.returncode, 64)
        self.assertEqual(p.stdout, "")


if __name__ == "__main__":
    unittest.main()
