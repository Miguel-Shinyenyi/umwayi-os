"""Q-1991 (e2e65): the update of `main` needs the plan lock (`goalsync.take_main`), and the plan loop took that lock at every attempt and
refused with `main_behind_origin`, so main never moved and no plan or task could start.

The loop now leaves a second wish (`.umwayi/goal.plan.want`) when, and only when, a planning run is what keeps the update out. A planning
start (`goal.start`) reads it and waits its turn, with no goal id made and no failure counted. The loops of a run are threads of one process,
so the wish of this very process holds the planning start back, and the update that wrote it is not held back by it (it takes the lock
directly and clears the wish). The wish of the task runs (`goal.run.want`) does not hold planning back: tasks, not planning, keep that update out."""
import os
import unittest
from unittest import mock

from tests import test_g0525_stuck_tasks as stuck
from tests.goal import test_loop_take_main as take_tests
from tests.goal import test_plan_lock as pl
from umwayi import goal as gl
from umwayi import goalloop
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import goalsync


class PlanYieldsTests(pl.PlanLockCase):
    def wish(self, age=0):
        (self.root / ".umwayi").mkdir(exist_ok=True)
        gr.want_plan(self.root)
        if age:
            path = self.root / gr.PLAN_WANT_REL
            old = path.stat().st_mtime - age
            os.utime(path, (old, old))

    def test_a_fresh_plan_wish_of_this_process_holds_back_a_planning_start_and_makes_nothing(self):
        self.wish()
        code = self.start([pl.plan_script()])
        self.assertEqual(code, 3, self.err)
        said = " ".join(self.err)
        self.assertIn("the update of main waits for the plan lock", said)
        self.assertIn(gr.PLAN_WANT_REL, said)  # the loop counts a message with `plan lock` as a wait, and names this cause by the file
        self.assertEqual(gs.list_goals(self.root), [])  # no goal id was taken
        self.assertEqual(self.children.started(), 0)

    def test_with_no_wish_the_planning_start_goes_as_before(self):
        code = self.start([pl.plan_script()])
        self.assertEqual(code, 0, self.err)
        self.assertEqual(self.children.started(), 1)

    def test_a_wish_of_the_task_runs_does_not_hold_planning_back(self):
        (self.root / ".umwayi").mkdir(exist_ok=True)
        gr.want_run(self.root)  # tasks keep the update out, so a planning start gains nothing by waiting
        code = self.start([pl.plan_script()])
        self.assertEqual(code, 0, self.err)

    def test_an_old_wish_holds_nothing(self):
        self.wish(age=gr.RUN_WANT_S + 30)
        code = self.start([pl.plan_script()])
        self.assertEqual(code, 0, self.err)

    def test_a_wish_older_than_its_longest_period_holds_nothing(self):
        (self.root / ".umwayi").mkdir(exist_ok=True)
        path = self.root / gr.PLAN_WANT_REL
        now = path.parent.stat().st_mtime + 1000.0
        path.write_text(f"{os.getpid()} {int(now) - gr.RUN_WANT_MAX_S - 5}", encoding="ascii")
        os.utime(path, (now, now))
        self.assertFalse(gr.plan_wanted(self.root, now=now))

    def test_the_task_run_reading_still_ignores_the_wish_of_its_own_process(self):
        (self.root / ".umwayi").mkdir(exist_ok=True)
        gr.want_run(self.root)
        self.assertFalse(gr.run_wanted(self.root))


class UpdateAndLoopTests(take_tests.TakeCase):
    def plan_wish(self):
        return (self.root / gr.PLAN_WANT_REL).exists()

    def test_take_main_moves_main_while_the_plan_wish_stands_and_clears_it(self):
        self.behind()
        (self.root / ".umwayi").mkdir(exist_ok=True)
        gr.want_plan(self.root)
        taken = goalsync.take_main(self.root)
        self.assertTrue(taken.moved, taken.line)
        self.assertFalse(self.plan_wish())

    def test_the_loop_leaves_the_plan_wish_when_a_planning_run_keeps_the_update_out(self):
        self.behind()
        with gr.plan_lock(self.root):
            self.loop(self.goal, passes=1)
        self.assertIn(goalsync.PLANNING_BUSY, self.text())
        self.assertTrue(self.plan_wish())

    def test_the_loop_leaves_no_plan_wish_when_a_task_run_keeps_the_update_out(self):
        self.behind()
        with gr.run_lock(self.root):
            self.loop(self.goal, passes=1)
        self.assertIn("a goal run is going", self.text())
        self.assertFalse(self.plan_wish())


class WaitIsNotAMissTests(stuck.Stuck):
    def test_a_plan_start_that_waits_for_the_update_counts_no_miss_and_says_why(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        said, warned = [], []
        ctx = gl.make_ctx(self.root, out=said.append, err=warned.append)
        st = goalloop._State()

        def fake_next(held, *a, **k):
            raise gs.GoalLockBusy(f"the update of main waits for the plan lock, so no planning run starts now ({gr.PLAN_WANT_REL}). Nothing was made.")

        with mock.patch.object(gl, "next_goal", fake_next), mock.patch.object(goalloop, "_guide_turn", lambda c, g: (g["guide"], "", "")):
            g = goalloop._recorded_planner(ctx, goalloop.ALL)
            self.assertEqual(goalloop._plan_once(ctx, goalloop.ALL, g, st), "nothing")
        self.assertEqual(st.plan_misses, 0)
        self.assertTrue(any("the update of main needs the plan lock first" in x for x in said), said)
        self.assertFalse(any("no plan was made" in x for x in warned + said), warned)


if __name__ == "__main__":
    unittest.main()
