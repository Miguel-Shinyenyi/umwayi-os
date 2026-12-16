"""Open mode full cap (G-0305-T-01): every goal run starts with the per-run cap.

In open mode a budget or side share that would cap a run below per_run is
lifted to per_run, with one logbook line under the open source. In capped
mode the caps behave as before.
"""

import unittest
from pathlib import Path

from tests.goal import goalsupport
from tests.goal.goalsupport import GoalCase
from umwayi import budget as _budget
from umwayi import goalrun as _gr
from umwayi import goalstate as _gs
from umwayi import logbook as _logbook

UNITS_HEAD = """\
version: 1
limits:
  per_run: 100
  per_day: 10000
"""


def _units(mode):
    return UNITS_HEAD + f"  mode: {mode}\n"


class FullCapTests(GoalCase):
    def _write_units(self, mode):
        (self.root / "units.yaml").write_text(_units(mode), encoding="utf-8")

    def _approve(self, task_budget, goal_budget, n=1):
        goal = self.planned(n)
        _gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide",
                         model="sonnet", effort="high", task_budget_uu=task_budget,
                         goal_budget_uu=goal_budget, per_day=10000,
                         when=self.when, now=self.clock())
        return goal

    def _run_of(self, goal, task="T-01"):
        lines = []
        env = _gr.Env(self.root, clock=self.clock, out=lines.append)
        return _gr._Run(env, goal, task), lines

    def _open_entries(self):
        return [e for e in self.entries() if e.source == _budget.OPEN_SOURCE]

    def test_task_left_91_check_on_muse_gets_full_cap(self):
        goal = self._approve(task_budget=100, goal_budget=1000)
        self._write_units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=9)
        run, _lines = self._run_of(goal)
        cap, _before = run.step_budget("check", "claude-guide", "muse")
        self.assertEqual(cap, 100)

    def test_goal_left_91_tester_gets_full_cap_with_one_entry(self):
        goal = self._approve(task_budget=100, goal_budget=120)
        self._write_units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=9)
        run, _lines = self._run_of(goal)
        before = len(self._open_entries())
        cap, _before = run.step_budget("tester", "kiro-test", "claude-code")
        self.assertEqual(cap, 100)
        self.assertEqual(len(self._open_entries()) - before, 1)

    def test_side_share_below_per_run_gets_full_cap(self):
        goal = self._approve(task_budget=500, goal_budget=1000)
        self._write_units("open")
        run, _lines = self._run_of(goal)
        run._side_caps = {"tester": 50, "check": 25}
        cap_t, _b = run.step_budget("tester", "kiro-test", "claude-code")
        run2, _l2 = self._run_of(goal)
        run2._side_caps = {"tester": 50, "check": 25}
        cap_c, _b2 = run2.step_budget("check", "claude-guide", "claude-code")
        self.assertEqual(cap_t, 100)
        self.assertEqual(cap_c, 100)

    def test_fix_try_with_small_try_left_gets_full_cap(self):
        goal = self._approve(task_budget=100, goal_budget=1000)
        self._write_units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        from umwayi import goallog as _goallog
        w = _goallog.Writer(_gs.events_path(self.root, goal, "T-01"), self.clock).open()
        w.append("check_result", {"n": 1, "verdict": "fail"})
        self.move(goal, "T-01", "failed", "tester", spent_uu=30)
        env = _gr.Env(self.root, clock=self.clock, out=lambda text: None)
        fix = _gr._FixRun(env, goal, "T-01", 50)
        cap, _before = fix.step_budget("check", "claude-guide", "claude-code")
        self.assertEqual(cap, 100)

    def test_small_plan_left_gets_full_cap_from_plan_and_replan(self):
        goal = self._approve(task_budget=30, goal_budget=100)
        self._write_units("open")
        lines = []
        env = _gr.Env(self.root, clock=self.clock, out=lines.append)
        plan = _gr._PlanRun(env, goal)
        cap, _before = plan.step_budget("guide", "claude-guide", "claude-code")
        self.assertEqual(cap, 100)
        lines2 = []
        env2 = _gr.Env(self.root, clock=self.clock, out=lines2.append)
        plan2 = _gr._PlanRun(env2, goal)
        cap2, before2 = plan2.replan_cap("claude-guide", "claude-code", 5)
        self.assertEqual(cap2, 100)
        self.assertIsNotNone(before2)

    def test_capped_task_left_91_check_keeps_cap_and_share_lowers(self):
        goal = self._approve(task_budget=100, goal_budget=1000)
        self._write_units("capped")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=9)
        run, _lines = self._run_of(goal)
        cap, _before = run.step_budget("check", "claude-guide", "claude-code")
        self.assertEqual(cap, 91)
        run2, _l2 = self._run_of(goal)
        run2._side_caps = {"check": 40}
        cap2, _b2 = run2.step_budget("check", "claude-guide", "claude-code")
        self.assertEqual(cap2, 40)

    def test_open_full_budgets_write_no_entry(self):
        goal = self._approve(task_budget=500, goal_budget=1000)
        self._write_units("open")
        run, _lines = self._run_of(goal)
        before = len(self._open_entries())
        cap, _before = run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)
        self.assertEqual(len(self._open_entries()) - before, 0)


if __name__ == "__main__":
    unittest.main()
