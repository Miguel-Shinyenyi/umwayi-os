"""G-0694a (e2e35 S3-01, S3-11, S1-08, S3-12, S1-09; owner decision 2026-12-26): in open budget mode no budget limit stops, refuses or holds a
task, a fix try or a start. per_run still caps every run. Capped mode is unchanged. The build start floor follows the measured run times of the
slice. Real functions on fake roots, a fake clock; no network, no helper."""
import dataclasses
import os
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import test_loop_one_waiting as tw
from tests.test_g0484_review543 import _Case
from tests.test_muse_try_06 import _open_units
from umwayi import goal as gl
from umwayi import goalfiles, goalloop
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class OpenRefill(cs.CmdCase):
    """S3-01: the refill (`goal._next_runnable`) and the panel's allowance."""

    def units(self):
        (self.root / "units.yaml").write_text(_open_units("open"), encoding="utf-8")

    def spent(self, goal, task="T-01", uu=500):
        t = gs.read_task(self.root, goal, task)
        gs.write_task(self.root, goal, task, dict(t, spent_uu=uu))

    def test_the_refill_picks_a_task_with_nothing_left_in_open_mode(self):
        """S3-01: the refill said 'would pass its task budget' and the allowance waited for a start, so the task never started."""
        goal = self.g_approved()
        self.units()
        self.spent(goal)
        said = []
        ctx = dataclasses.replace(self.ctx(), out=said.append)
        self.assertEqual(gl._next_runnable(ctx, None, set()), (goal, "T-01"))
        self.assertFalse(any("would pass its" in line for line in said), said)
        self.assertFalse(gr.task_budget_spent(self.root, goal, "T-01"))

    def test_the_refill_and_the_allowance_do_not_wait_on_each_other(self):
        """S3-01: a task with leftover state gets no allowance (`_cannot_start_now`); the refill must not need the allowance to start it."""
        goal = self.g_approved()
        self.units()
        self.spent(goal)
        with mock.patch.object(gl, "_cannot_start_now", return_value="leftover"):
            ctx = dataclasses.replace(self.ctx(), panel="panel_answer")
            self.assertIn("not added yet", gl._grant_allowance(ctx, goal, "T-01", "fix_cap")[0])
            self.assertEqual(gl._next_runnable(ctx, None, set()), (goal, "T-01"))

    def test_a_goal_with_a_spent_task_is_not_stuck_in_open_mode(self):
        goal = self.g_approved()
        self.units()
        self.spent(goal)
        view = gs.view(self.root)[goal]
        self.assertFalse(goalfiles.goal_stuck(self.root, goal, view))


class OpenModeNeverRefusesForBudget(_Case):
    def spent(self, goal, task="T-01", uu=500):
        t = gs.read_task(self.root, goal, task)
        gs.write_task(self.root, goal, task, dict(t, spent_uu=uu))

    def test_the_run_of_a_task_with_nothing_left_starts_with_the_per_run_cap(self):
        """S3-11, S1-08: 'spent 520 UU of its 520 UU, so no further run starts' stopped a run that open mode had allowed."""
        goal = self.approved(n=1)
        self.units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        run, lines = self.run_of(goal)
        cap, _ = run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)
        self.assertFalse(any("no further run starts" in line for line in lines), lines)

    def test_the_check_of_a_fix_try_and_of_a_task_never_ends_open_mode(self):
        class Acct:
            task_budgets = {"T-01": 120}

            def task_left(self, task):
                return -300
        self.assertFalse(gr.task_cap_crossed(types_ns("open"), Acct(), "T-01"))
        self.assertFalse(gr.fix_cap_crossed(types_ns("open"), 120, -180))

    def test_capped_mode_still_stops_a_spent_task(self):
        goal = self.approved(n=1)
        self.units("capped")
        self.spent(goal, uu=500)
        self.assertEqual(gr.budget_block(self.root, goal, "T-01"), "task")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        run, _lines = self.run_of(goal)
        with self.assertRaises(gr._Done) as got:
            run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(got.exception.outcome.word, "task_budget_spent")


def types_ns(mode):
    import types
    return types.SimpleNamespace(mode=mode)


class OpenLoopStartsSpentTask(tw.WaitingCase):
    def test_the_loop_starts_a_queued_task_with_nothing_left_in_open_mode(self):
        """S3-01: 9 answered tasks sat 'queued (answered) and wait for their turn' while the lanes were idle."""
        goal = self.g_ready(1)
        (self.root / "units.yaml").write_text("version: 1\nlimits:\n  per_run: 100\n  per_day: 500\n  mode: open\n", encoding="utf-8")
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, spent_uu=900))
        self.open_prs = []
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])


class StartFloor(tw.WaitingCase):
    """S3-12, S1-09: 864 and 846 s left stopped every build while the real runs took 51 to 403 s."""

    def setUp(self):
        super().setUp()
        self.open_prs = []
        self.now_s = [0.0]
        for p in (mock.patch.object(goalloop, "_mono", lambda: self.now_s[0]), mock.patch.dict(os.environ, {}, clear=False)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: goalloop._RUNS.__setitem__(slice(None), []))
        goalloop._RUNS[:] = []

    def test_the_flat_floor_is_above_the_longest_measured_run(self):
        self.assertEqual(goalloop.MIN_BUILD_START_S, 420)
        self.assertGreater(goalloop.MIN_BUILD_START_S, 403)

    def test_864_s_left_starts_a_build(self):
        os.environ[goalloop.LEFT_ENV] = "864"
        goal = self.g_ready(1)
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [(goal, "T-01")])
        self.assertEqual([x for x in self.out if "no new build starts" in x], [])

    def test_300_s_left_still_starts_none_and_says_the_floor(self):
        os.environ[goalloop.LEFT_ENV] = "300"
        goal = self.g_ready(1)
        self.assertEqual(self.loop(goal, passes=1), 0, self.err)
        self.assertEqual(self.started, [])
        self.assertIn("Loop: no new build starts, 300 s left, a build needs at least 420 s", self.out)

    def test_the_median_of_the_slice_sets_the_floor_with_a_minimum(self):
        self.assertEqual(goalloop.start_floor(), 420)  # fewer than three runs: the flat floor
        goalloop._RUNS[:] = [51, 61]
        self.assertEqual(goalloop.start_floor(), 420)
        goalloop._RUNS[:] = [51, 61, 65, 124, 125, 153, 230, 403]  # the e2e35 runs
        self.assertEqual(goalloop.median_run_s(), 124)
        self.assertEqual(goalloop.start_floor(), 403)  # n04 (Q-1887): the p90 of 8 runs; was the median 124
        goalloop._RUNS[:] = [10, 20, 30]
        self.assertEqual(goalloop.start_floor(), goalloop.ADAPT_FLOOR_S)  # never below 120 s
        goalloop._RUNS[:] = [700, 800, 900]
        self.assertEqual(goalloop.start_floor(), 900)  # n04: the longest of fewer than 8 runs; was the median 800

    def test_a_short_task_uses_the_lower_of_its_floor_and_the_measured_one(self):
        self.assertEqual(goalloop.build_floor({"docs/a.md"}), goalloop.SHORT_BUILD_START_S)
        goalloop._RUNS[:] = [130, 130, 130]
        self.assertEqual(goalloop.build_floor({"docs/a.md"}), 130)
        self.assertEqual(goalloop.build_floor({"umwayi/x.py"}), 130)

    def test_a_measured_floor_lets_a_build_start_with_200_s_left(self):
        goalloop._RUNS[:] = [100, 130, 150]
        os.environ[goalloop.LEFT_ENV] = "200"
        goalloop._BEGUN[0], goalloop._BEGUN[1] = 200, 0.0
        said = []
        self.assertTrue(goalloop.build_may_start(said.append))
        goalloop._RUNS[:] = []
        self.assertFalse(goalloop.build_may_start(said.append))
        self.assertEqual(said, ["Loop: no new build starts, 200 s left, a build needs at least 420 s"])


if __name__ == "__main__":
    unittest.main()
