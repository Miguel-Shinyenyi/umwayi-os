"""G-0120 T-01: `goal start` holds the plan lock (`.umwayi/goal.plan.lock`) for its planning run, not the run lock, and the goal
lock only around each record write.

The fake long run is a helper that sleeps; the watch's sleep of the test (`at_tick`) runs a command in the same process while that
child is still alive, so the locks really compete (flock on separate file descriptors). The command run that way has its own
context, its own children and a sleep that runs no hook.

What is not tested here: the fake child takes no `.umwayi/run.lock`, which the real `agent run` holds for its whole run.
"""

import time
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalgit as gg
from umwayi import goallog
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import logbook, taskqueue


def plan_script(sleep=0.0, folder="umwayi"):
    steps = [{"sleep": sleep}] if sleep else []
    return {"steps": steps + [cs.plan_line(folder=folder)], "spend": 5}


def task_scripts(sleep=0.0):
    steps = [{"sleep": sleep}] if sleep else []
    return [{"steps": steps + rs.builder_steps(), "spend": 10}, {"steps": rs.tester_steps(), "spend": 4},
            {"steps": rs.check_steps(), "spend": 3}]


class PlanLockCase(cs.CmdCase):
    def held(self, rel):
        """True when someone holds the lock file `rel` (a probe: taken and let go at once)."""
        try:
            with gr._file_lock(self.root, rel, "probe", "held"):
                return False
        except gs.GoalLockBusy:
            return True

    def side(self, scripts=()):
        """A command context beside the main one, with its own children, output and a sleep that runs no hook."""
        children = rs.ChildDouble(self, scripts)

        def reap():
            for p in children.procs:
                if p.poll() is None:
                    p.kill()
                    p.wait()

        def sleep(seconds):
            self.clock.advance(seconds)
            time.sleep(0.003)

        self.addCleanup(reap)
        out, err = [], []
        env_kw = dict(clock=self.clock, mono=self.clock, sleep=sleep, spawn=children.spawn, busy_wait=1.0)
        ctx = gl.Ctx(self.root, int(self.clock()), out.append, err.append, tty=lambda: True, gate=self.gate, env_kw=env_kw)
        return ctx, children, err

    def start(self, scripts):
        return self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=scripts)

    def during(self, fn, after=2):
        self.at_tick(self.ticks + after, fn)

    def alive(self, children):
        return bool(children.procs) and children.procs[-1].poll() is None


class PlanLockTests(PlanLockCase):
    def test_start_plans_while_the_run_lock_is_held_and_holds_the_plan_lock_while_the_guide_runs(self):
        seen = {}

        def during():
            seen["alive"] = self.alive(self.children)
            seen["plan"] = self.held(gr.PLAN_LOCK_REL)

        self.during(during)
        with gr.run_lock(self.root):
            code = self.start([plan_script(0.5)])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(seen, {"alive": True, "plan": True})
        self.assertEqual(self.children.started(), 1)
        self.assertIsNotNone(gs.read_goal(self.root, "G-0001")["plan"])
        self.assertFalse(self.held(gr.PLAN_LOCK_REL), "the plan lock is let go when the run ends")

    def test_a_second_start_during_a_planning_run_exits_3_makes_no_goal_and_starts_no_child(self):
        seen = {}

        def during():
            ctx, children, err = self.side([plan_script()])
            seen["alive"] = self.alive(self.children)
            seen["code"] = gl.dispatch(ctx, cs.ARGS["start"](cs.GOAL_TEXT, "claude-guide", 20))
            seen["children"] = children.started()
            seen["goals"] = gs.list_goals(self.root)
            seen["err"] = " ".join(err)

        self.during(during)
        self.assertEqual(self.start([plan_script(0.5)]), 0, self.err)
        self.assertTrue(seen["alive"])
        self.assertEqual(seen["code"], 3)
        self.assertEqual(seen["children"], 0)
        self.assertEqual(seen["goals"], ["G-0001"])
        self.assertIn(gr.PLAN_LOCK_REL, seen["err"])
        self.assertEqual(gs.list_goals(self.root), ["G-0001"])


class GoalLockTests(PlanLockCase):
    def traced(self, scripts):
        """Run `goal start` and note, for every record write of umwayi, whether the goal lock was held."""
        writes = []

        def note(name):
            writes.append((name, not gs.lock_free(self.root)))

        def wrap(owner, attr, name):
            real = getattr(owner, attr)

            def traced(*a, **kw):
                note(name(*a))
                return real(*a, **kw)

            return mock.patch.object(owner, attr, traced)

        real_append = logbook.append

        def append(root, entry):
            if entry.source != "umwayi budget":  # the budget entries here are the child double's, not the planning run's
                note("entry " + entry.source)
            return real_append(root, entry)

        with mock.patch.object(logbook, "append", append), \
                wrap(goallog.Writer, "append", lambda writer, kind, *a: "event " + kind), \
                wrap(taskqueue, "add_once", lambda *a: "queue add"), \
                wrap(taskqueue, "close", lambda *a: "queue close"):
            code = self.start(scripts)
        return code, writes

    def assert_all_locked(self, writes):
        self.assertTrue(writes)
        self.assertEqual([name for name, locked in writes if not locked], [])

    def test_the_goal_lock_is_free_while_the_guide_runs_and_held_for_each_record_write(self):
        free = []
        for after in (2, 20, 60):
            self.during(lambda: free.append((self.alive(self.children), gs.lock_free(self.root))), after)
        code, writes = self.traced([plan_script(0.8)])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(free, [(True, True)] * 3)
        self.assert_all_locked(writes)
        names = {name for name, _locked in writes}
        self.assertLessEqual({"event worktree", "event started", "event poll"}, names)
        self.assertIn("entry " + gs.SOURCE, names)
        self.assertIn("queue add", names)
        self.assertTrue(gs.lock_free(self.root))

    def test_the_writes_of_a_refused_plan_are_under_the_goal_lock(self):
        code, writes = self.traced([{"steps": [{"exit": 0}], "spend": 1}])
        self.assertEqual(code, 2, self.err)
        self.assert_all_locked(writes)
        self.assertIsNotNone(gs.read_goal(self.root, "G-0001")["refused"])

    def test_the_writes_of_a_run_that_asks_the_owner_are_under_the_goal_lock(self):
        text = rs.RULES.replace("      type: goal_start\n", "      type: nothing_here\n")
        (self.root / "rules.yaml").write_text(text, encoding="utf-8")
        code, writes = self.traced([plan_script()])
        self.assertEqual(code, 3, self.err)
        self.assert_all_locked(writes)
        self.assertIn("queue add", {name for name, _locked in writes})


class OverlapTests(PlanLockCase):
    def test_a_planning_run_during_a_task_run_and_both_end_well(self):
        goal = self.g_approved()
        seen = {}
        # G-0689a (R2-23): a plan that lists a file of another open goal is asked for twice; the planning run here lists a folder of its own
        (self.root / "umwayi" / "zoneA").mkdir(parents=True, exist_ok=True)
        (self.root / "umwayi" / "zoneA" / "notes.md").write_text("notes\n", encoding="utf-8")
        rs.git(self.root, "add", "umwayi/zoneA")
        rs.git(self.root, "commit", "-q", "-m", "zone A")

        def during():
            ctx, children, err = self.side([plan_script(folder="umwayi/zoneA")])
            seen["code"] = gl.dispatch(ctx, cs.ARGS["start"](cs.GOAL_TEXT, "claude-guide", 20))
            seen["err"] = err
            seen["guides"] = children.started()
            seen["builder_alive"] = self.alive(self.children)
            seen["task"] = gs.read_task(self.root, goal, "T-01")["state"]

        self.during(during)
        self.assertEqual(self.call("run", goal, scripts=task_scripts(3.0)), 0, self.err)
        self.assertEqual(seen["code"], 0, seen["err"])
        self.assertEqual(seen["guides"], 1)
        self.assertTrue(seen["builder_alive"], "the builder must still be running when the planning run ended")
        self.assertEqual(seen["task"], "running", "the planning run must not mark the running task lost")
        self.assertEqual(self.task_state(goal), ("in review", "checked"))
        self.assertIsNotNone(gs.read_goal(self.root, "G-0002")["plan"])

    def test_a_task_run_during_a_planning_run_and_both_end_well(self):
        goal = self.g_approved()
        seen = {}

        def during():
            ctx, children, err = self.side(task_scripts())
            seen["code"] = gl.dispatch(ctx, cs.ARGS["run"](goal))
            seen["err"] = err
            seen["children"] = children.started()
            seen["guide_alive"] = self.alive(self.children)

        self.during(during)
        self.assertEqual(self.start([plan_script(5.0)]), 0, self.err)
        self.assertEqual(seen["code"], 0, seen["err"])
        # 2026-12-13: one more run than before, the guide's final look at the tester's evidence (the owner's word).
        self.assertEqual(seen["children"], 4)
        self.assertTrue(seen["guide_alive"], "the guide must still be running when the task run ended")
        self.assertEqual(self.task_state(goal), ("in review", "checked"))
        self.assertIsNotNone(gs.read_goal(self.root, "G-0002")["plan"])

    def test_a_task_run_waits_for_a_goal_lock_held_for_a_moment(self):
        goal = self.g_approved()
        cm = gs.lock(self.root)
        cm.__enter__()
        self.during(lambda: cm.__exit__(None, None, None), after=3)
        self.assertEqual(self.call("run", goal, scripts=task_scripts()), 0, self.err)
        self.assertEqual(self.task_state(goal), ("in review", "checked"))

    def test_a_worktree_of_the_other_run_that_reads_as_unlisted_is_asked_about_once_more(self):
        once = mock.Mock(side_effect=[gg.Refused("leftover", [("unlisted", "x")]), "base"])
        self.assertEqual(gr._again_if_unlisted(once), "base")
        always = mock.Mock(side_effect=gg.Refused("leftover", [("unlisted", "x")]))
        with self.assertRaises(gg.Refused):
            gr._again_if_unlisted(always)
        self.assertEqual(always.call_count, 2)
        other = mock.Mock(side_effect=gg.Refused("leftover", [("unlisted", "x"), ("folder", "y")]))
        with self.assertRaises(gg.Refused):
            gr._again_if_unlisted(other)
        self.assertEqual(other.call_count, 1)


class LostTaskTests(PlanLockCase):
    def running_task(self):
        goal = self.g_approved()
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", cap_uu=5, base="a" * 40)
        return goal

    def test_start_does_not_mark_a_running_task_lost_while_a_task_run_holds_the_run_lock(self):
        goal = self.running_task()
        with gr.run_lock(self.root):
            self.assertEqual(self.start([plan_script()]), 0, self.err)
        self.assertEqual(self.task_state(goal), ("running", "start"))

    def test_start_still_marks_a_running_task_lost_when_no_run_holds_the_run_lock(self):
        goal = self.running_task()
        self.assertEqual(self.start([plan_script()]), 0, self.err)
        self.assertEqual(self.task_state(goal), ("queued", "resumed"))  # G-0256: a lost task run goes on


class MapTests(PlanLockCase):
    def test_the_goal_map_says_alive_while_only_the_plan_lock_is_held(self):
        self.g_start()

        def holder(path):
            return (True, True) if str(path).endswith(gr.PLAN_LOCK_REL) else (False, False)

        with mock.patch.object(gl, "_map_flock_holder", holder):
            sup = gl.map_data(self.root, int(self.clock()))["supervisor"]
        self.assertEqual((sup["alive"], sup["state"]), (True, "alive"))


if __name__ == "__main__":
    unittest.main()
