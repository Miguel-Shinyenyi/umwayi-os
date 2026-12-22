"""G-0484 (guide review G-0365 of merged PR 543): the task budget in capped and open mode, the overrun line, the cost
line of a slice and the Muse public line. Fake goal files only."""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import goal as goalcmd, goalcost, goallog, goalpr, goalrun as gr, goalstate as gs  # noqa: E402
from tests.goal import goalsupport  # noqa: E402

UNITS = "version: 1\nlimits:\n  per_run: 100\n  per_day: 500\n"


class _Case(goalsupport.GoalCase):
    def units(self, mode):
        text = UNITS + (f"  mode: {mode}\n" if mode else "")
        (self.root / "units.yaml").write_text(text, encoding="utf-8")

    def run_of(self, goal, task="T-01"):
        lines = []
        env = gr.Env(self.root, clock=self.clock, out=lines.append)
        return gr._Run(env, goal, task), lines

    def edit_task(self, goal, task, **kw):
        path = gs.goal_dir(self.root, goal) / f"{task}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.update(kw)
        path.write_text(json.dumps(data, sort_keys=True, indent=1) + "\n", encoding="utf-8")

    def report(self, goal):
        ctx = goalcmd.make_ctx(str(self.root), out=lambda text: None, err=lambda text: None)
        return goalcmd.report_lines(ctx, goal)


class TaskBudgetModeTests(_Case):
    """Point 1: capped mode (the default, the word `capped` in units.yaml) stops a task at its UU. Open mode runs past it
    by the owner's setting and says so in one fixed line at the end of the task's part of the report."""

    def test_capped_mode_stops_a_task_at_its_uu(self):
        goal = self.approved(n=1)
        self.units("capped")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        run, _lines = self.run_of(goal)
        with self.assertRaises(gr._Done) as got:
            run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual((got.exception.outcome.state, got.exception.outcome.word), ("failed", "task_budget_spent"))
        self.assertEqual(gr.budget_block(self.root, goal, "T-01"), "task")

    def test_capped_mode_is_also_the_default_without_the_key(self):
        goal = self.approved(n=1)
        self.units(None)
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        run, _lines = self.run_of(goal)
        with self.assertRaises(gr._Done):
            run.step_budget("builder", "claude-build", "claude-code")

    def test_open_mode_runs_past_the_task_budget_with_the_per_run_cap(self):
        goal = self.approved(n=1)
        self.units("open")
        self.move(goal, "T-01", "running", "start", role="builder", agent="claude-build", spent_uu=30)
        run, lines = self.run_of(goal)
        cap, _ = run.step_budget("builder", "claude-build", "claude-code")
        self.assertEqual(cap, 100)  # the per-run cap, not the 0 UU left
        self.assertTrue(any("task budget is spent (0 UU left of 30 UU)" in x and "mode is open" in x for x in lines), lines)

    def test_open_mode_logs_the_overrun_as_the_last_line_of_the_task_report(self):
        goal = self.approved(n=2)
        self.units("open")
        self.edit_task(goal, "T-01", spent_uu=47)
        self.edit_task(goal, "T-02", spent_uu=10)
        lines = self.report(goal)
        want = f"Budget: task T-01 of {goal} spent 47 UU of 30 UU (over by 17)"
        self.assertEqual(lines.count(want), 1)
        i = lines.index(want)
        self.assertEqual(lines[i + 1], "")  # the end of the T-01 part
        self.assertTrue(lines[i + 2].startswith("## T-02"))
        self.assertFalse(any(x.startswith("Budget: task T-02") for x in lines))

    def test_capped_mode_report_has_no_overrun_line(self):
        goal = self.approved(n=1)
        self.units("capped")
        self.edit_task(goal, "T-01", spent_uu=47)
        self.assertFalse(any(x.startswith("Budget: task") for x in self.report(goal)))

    def test_a_task_within_its_budget_has_no_line_in_open_mode(self):
        goal = self.approved(n=1)
        self.units("open")
        self.edit_task(goal, "T-01", spent_uu=30)
        self.assertFalse(any(x.startswith("Budget: task") for x in self.report(goal)))

    def test_the_fixed_text(self):
        self.assertEqual(goalcmd.overrun_text("G-M0033", "T-01", 137, 120),
                         "Budget: task T-01 of G-M0033 spent 137 UU of 120 UU (over by 17)")


class CostLineTests(_Case):
    """Point 2: one line at the end of a slice for the tasks that reached review or merged today."""

    def day(self):
        return datetime.fromtimestamp(self.clock(), timezone.utc).strftime("%Y-%m-%d")

    def event(self, goal, task):
        w = goallog.Writer(gs.events_path(self.root, goal, task), self.clock).open()
        w.append("check_result", {"n": 1, "verdict": "pass"})

    def test_two_tasks_and_the_day_total(self):
        a = self.approved(n=1)
        b = self.approved(n=1)
        for goal, spent in ((a, 624), (b, 137)):
            self.edit_task(goal, "T-01", state="merged", spent_uu=spent)
            self.event(goal, "T-01")
        self.edit_task(a, "T-01", packet=dict(gs.read_task(self.root, a, "T-01")["packet"], budget_uu=772))
        self.edit_task(b, "T-01", packet=dict(gs.read_task(self.root, b, "T-01")["packet"], budget_uu=120))
        line = goalcost.cost_line(self.root, self.day())
        self.assertEqual(line, f"Goal PR cost: {a} T-01 624 of 772 UU, {b} T-01 137 of 120 UU; day total 761 UU")

    def test_a_task_not_in_review_or_another_day_or_without_events_is_left_out(self):
        a = self.approved(n=3)
        self.edit_task(a, "T-01", state="running", spent_uu=5)
        self.edit_task(a, "T-02", state="merged", spent_uu=7)  # no event log: no day
        self.edit_task(a, "T-03", state="merged", spent_uu=9)
        self.event(a, "T-03")
        self.assertEqual(goalcost.cost_line(self.root, "2000-01-01"), None)
        line = goalcost.cost_line(self.root, self.day())
        self.assertEqual(line, f"Goal PR cost: {a} T-03 9 of 30 UU; day total 9 UU")

    def test_no_goals_gives_none(self):
        self.assertIsNone(goalcost.cost_line(self.root, self.day()))


class MuseLineTests(_Case):
    """Point 3: the PR body never claims that no private file reached Muse, because the code cannot prove it."""

    def test_the_body_has_no_claim_about_private_files_for_a_muse_task(self):
        goal = self.approved(n=1)
        t, g = gs.read_task(self.root, goal, "T-01"), gs.read_goal(self.root, goal)
        _title, body = goalpr.pr_text(goal, "T-01", t, g, (), 1, builder="muse-build", tester="muse-test")
        self.assertNotIn("Muse ran on public umwayi-os files only", body)
        self.assertNotIn("no private file was given", body)


if __name__ == "__main__":
    unittest.main()
