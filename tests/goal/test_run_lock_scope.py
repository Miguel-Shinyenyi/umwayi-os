"""G-0063 T-01: `goal run` holds the goal lock only around its own record writes.

A run holds the run lock (`.umwayi/goal.run.lock`) for its whole time, so a second run on the same root is refused. The goal lock
(`.umwayi/goal.lock`) is taken for one record write and let go, never while a child runs, so `approve` and `answer` work during a
run. The fake long run is a builder that sleeps; the watch's sleep of the test (`at_tick`) runs a command in the same process while
the child is still alive, so the locks really compete (flock on separate file descriptors).
"""

import contextlib
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import logbook
from umwayi.errors import UmwayiError

APPROVE = dict(builder="claude-build", tester="kiro-test", model="sonnet", effort="high", task_budget_uu=30, goal_budget_uu=100)


def long_scripts():
    """A builder that is still running a while after the watch starts, then a good tester and a good check."""
    return [{"steps": [{"sleep": 0.6}] + rs.builder_steps(), "spend": 10}, {"steps": rs.tester_steps(), "spend": 4},
            {"steps": rs.check_steps(), "spend": 3}]


class RunLockScopeCase(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.goal = self.g_approved()  # G-0001, one queued task: the one that runs
        self.plan_goal = self.planned(1)  # a goal whose plan waits for approval
        self.wait_goal = self.approved(1)  # a goal with one task that needs the owner
        self.move(self.wait_goal, "T-01", "running", "start", role="builder", agent="claude-build", cap_uu=5, base="a" * 40)
        self.move(self.wait_goal, "T-01", "needs owner", "unclear")
        self.side_spawns = []

    def side(self, out=None):
        """A context for a command that runs while the main run is going. Its spawn only records, so a start shows."""
        def spawn(argv, cwd, environ):
            self.side_spawns.append(list(argv))
            raise AssertionError("a command started a child during the run")
        env_kw = dict(clock=self.clock, mono=self.clock, sleep=lambda s: None, spawn=spawn, busy_wait=1.0)
        sink = self.out if out is None else out
        return gl.Ctx(self.root, int(self.clock()), sink.append, self.err.append, tty=lambda: True, gate=self.gate, env_kw=env_kw)

    def command(self, name, *args, out=None, **kw):
        return gl.dispatch(self.side(out), cs.ARGS[name](*args, **kw))

    def during_run(self, fn, after=2):
        """Run `fn` at the watch's `after`-th sleep from now (the tick count of the case also holds the setup's ticks)."""
        self.at_tick(self.ticks + after, fn)

    def long_run(self, goal=None):
        return self.call("run", goal or self.goal, scripts=long_scripts())

    def child_alive(self):
        return bool(self.children.procs) and self.children.procs[-1].poll() is None


class DuringARunTests(RunLockScopeCase):
    def test_approve_of_another_goal_works_while_the_run_is_going(self):
        seen = {}

        def during():
            seen["alive"] = self.child_alive()
            seen["code"] = self.command("approve", self.plan_goal, **APPROVE)
            seen["state"] = gs.read_task(self.root, self.goal, "T-01")["state"]

        self.during_run(during)
        self.assertEqual(self.long_run(), 0, self.err)
        self.assertTrue(seen["alive"], "the child must still be running when approve ran")
        self.assertEqual(seen["code"], 0, self.err)
        self.assertEqual(seen["state"], "running", "approve must not mark the running task lost")
        self.assertTrue(gs.read_goal(self.root, self.plan_goal)["approved"])
        self.assertEqual(self.task_state(self.goal), ("in review", "checked"))
        self.assertEqual(self.side_spawns, [])

    def test_answer_on_a_waiting_task_works_while_the_run_is_going(self):
        seen = {}

        def during():
            seen["alive"] = self.child_alive()
            seen["code"] = self.command("answer", self.wait_goal, "T-01", "yes")
            seen["state"] = gs.read_task(self.root, self.goal, "T-01")["state"]

        self.during_run(during)
        self.assertEqual(self.long_run(), 0, self.err)
        self.assertTrue(seen["alive"], "the child must still be running when answer ran")
        self.assertEqual(seen["code"], 0, self.err)
        self.assertEqual(seen["state"], "running")
        self.assertEqual(self.task_state(self.wait_goal), ("queued", "answered"))

    def test_status_says_the_supervisor_is_alive_during_the_run(self):
        seen = {}

        def during():
            lines = []
            seen["code"] = self.command("status", self.goal, out=lines)
            seen["lines"] = lines

        self.during_run(during)
        self.assertEqual(self.long_run(), 0, self.err)
        self.assertEqual(seen["code"], 0)
        self.assertTrue(any("Supervisor: alive" in line for line in seen["lines"]), seen["lines"])
        self.assertFalse(any("Supervisor: lost" in line for line in seen["lines"]), seen["lines"])


class SecondRunTests(RunLockScopeCase):
    def test_a_second_run_of_the_same_goal_starts_no_child_while_the_first_is_going(self):
        """G-0256 (L-03): the run lock no longer refuses a second run of the root. A second run of the same goal finds its
        task running and starts nothing; two runs of different tasks are tests/goal/test_two_builds.py."""
        seen = {}

        def during():
            seen["alive"] = self.child_alive()
            seen["same_goal"] = self.command("run", self.goal)
            seen["other_goal"] = self.command("run", self.wait_goal)
            seen["calls"] = len(self.children.calls)

        self.during_run(during)
        self.assertEqual(self.long_run(), 0, self.err)
        self.assertTrue(seen["alive"])
        self.assertEqual(seen["same_goal"], 0)
        self.assertIn(seen["other_goal"], (0, 3))
        self.assertEqual(seen["calls"], 1, "only the builder of the first run had started")
        self.assertEqual(self.side_spawns, [])
        self.assertEqual(self.task_state(self.goal), ("in review", "checked"))

    def test_the_run_lock_is_let_go_when_the_run_ends(self):
        self.assertEqual(self.long_run(), 0, self.err)
        self.assertTrue(gr.run_free(self.root))
        self.assertTrue(gs.lock_free(self.root))

    # A planning start during a run is allowed since G-0120 (it takes the plan lock): tests/goal/test_plan_lock.py.


class LockTraceTests(RunLockScopeCase):
    def test_the_goal_lock_is_taken_for_each_record_write_and_let_go_before_a_child_starts(self):
        real_lock, real_change = gs.lock, gs.change_state
        trace, depth = [], [0]

        @contextlib.contextmanager
        def traced_lock(root):
            with real_lock(root):
                depth[0] += 1
                trace.append(("enter", depth[0]))
                try:
                    yield
                finally:
                    trace.append(("exit", depth[0]))
                    depth[0] -= 1

        def traced_change(*a, **kw):
            trace.append(("write", depth[0]))
            return real_change(*a, **kw)

        def free_now():
            try:
                with real_lock(self.root):
                    return True
            except gs.GoalLockBusy:
                return False

        self.make_env(long_scripts())
        spawn = self.children.spawn

        def traced_spawn(argv, cwd, environ):
            trace.append(("spawn", depth[0], free_now()))
            return spawn(argv, cwd, environ)

        ctx = gl.Ctx(self.root, int(self.clock()), self.out.append, self.err.append, tty=lambda: True, gate=self.gate,
                     env_kw=dict(clock=self.clock, mono=self.clock, sleep=self.sleep, spawn=traced_spawn, busy_wait=1.0))
        with mock.patch.object(gs, "lock", traced_lock), mock.patch.object(gs, "change_state", traced_change):
            code = gl.dispatch(ctx, cs.ARGS["run"](self.goal))
        self.assertEqual(code, 0, self.err)
        spawns = [t for t in trace if t[0] == "spawn"]
        # 2026-12-13: one more run than before, the guide's final look at the tester's evidence (the owner's word).
        self.assertEqual(len(spawns), 4, "builder, tester, check and the check's final look")
        for kind, held, free in spawns:
            self.assertEqual(held, 0, "the goal lock must be let go before a child starts")
            self.assertTrue(free)
        writes = [t for t in trace if t[0] == "write"]
        self.assertEqual(len(writes), 2, "the move to running and the move to in review")
        self.assertTrue(all(w[1] == 1 for w in writes), "every state write of the run is made under the goal lock")
        self.assertTrue(all(t[1] == 1 for t in trace if t[0] == "enter"), "the lock is never taken twice by one run")
        run_writes = [i for i, t in enumerate(trace) if t[0] == "write"]
        first_spawn = next(i for i, t in enumerate(trace) if t[0] == "spawn")
        self.assertTrue(any(i < first_spawn for i in run_writes), "the start move is written before the builder starts")


class FailedWriteTests(RunLockScopeCase):
    def test_a_failed_record_write_stops_the_child_and_ends_the_run_with_exit_2(self):
        patch = mock.patch.object(logbook, "check_writable", side_effect=UmwayiError("not writable"))

        def during():
            self.assertTrue(self.child_alive())
            patch.start()

        self.during_run(during)
        try:
            code = self.long_run()
        finally:
            with contextlib.suppress(RuntimeError):
                patch.stop()
        self.assertEqual(code, 2)
        self.assertIsNotNone(self.children.procs[-1].poll(), "the child must have been stopped")
        self.assertIn(gs.RECORD_FAILED, self.out)
        self.assertTrue(gs.lock_free(self.root))
        self.assertTrue(gr.run_free(self.root))

    def test_a_goal_lock_that_stays_busy_is_a_failed_write_and_stops_the_child(self):
        held = []

        def during():
            cm = gs.lock(self.root)
            cm.__enter__()
            held.append(cm)

        self.addCleanup(lambda: [cm.__exit__(None, None, None) for cm in held])
        self.during_run(during)
        with mock.patch.object(gr, "LOCK_TRIES", 3):
            code = self.long_run()
        self.assertEqual(code, 2)
        self.assertIn(gs.RECORD_FAILED, self.out)
        self.assertEqual(len(self.children.calls), 2, "the builder ran, then the start of the tester failed its record write")
        self.assertIsNotNone(self.children.procs[-1].poll(), "the child must have been stopped")


if __name__ == "__main__":
    unittest.main()
