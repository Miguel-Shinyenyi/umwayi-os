"""G-0690h (guide G-0396 asks 1 and 4, G-0397 ask 1): the 900 of 420 UU overrun in numbers, the capped worst case line, the measured shard time.
Real budget code, real ci_shards code, no network. Numbers come from the e2e34 log (docs/research-g0690h.md)."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tests.test_deploy_driver import Case
from tools import ci_shards
from umwayi import bedrockgate, budget, credits, goalbudget, goalfix, goalrun, logbook, needsyou, taskuu, units

OPEN = SimpleNamespace(mode="open")
CAPPED = SimpleNamespace(mode="capped")
REPO = Path(__file__).resolve().parent.parent
PER_RUN, TASK, SPENT = 600, 420, 600  # e2e34: G-M0090 T-01 had 600 UU spent when the panel's yes raised its budget to 420


def planted(goal_budget):
    acct = goalbudget.Account(goal_budget, 0, {"T-01": TASK})
    acct._spent["T-01"]["builder"] = SPENT
    return acct


class Overrun(unittest.TestCase):
    def test_a_capped_run_of_the_planted_task_stops_and_an_open_run_goes_on(self):
        for goal_budget, word in ((140, "goal"), (2000, "task")):  # the log had a goal budget of 140; with a roomy goal the task limit binds
            acct = planted(goal_budget)
            self.assertEqual(acct.task_left("T-01"), -180)
            self.assertEqual(acct.next_cap("T-01", PER_RUN, 5000), (0, word))  # capped mode: no run starts
            self.assertFalse(goalrun.task_cap_crossed(CAPPED, acct, "T-01"))  # capped mode is left to next_cap
            self.assertFalse(goalrun.task_cap_crossed(OPEN, acct, "T-01"))  # G-0697a: open mode never stops for a task budget (G-0694a owner rule); it was True

    def test_a_capped_build_stops_at_the_budget_and_an_open_build_crosses_it_by_one_run(self):
        capped = goalbudget.Account(9999, 0, {"T-01": TASK})
        while capped.next_cap("T-01", PER_RUN, 5000)[0] >= 1:
            cap = capped.next_cap("T-01", PER_RUN, 5000)[0]
            capped._spent["T-01"]["builder"] = capped.task_spent("T-01") + min(100, cap)  # a run settles at 100 UU, never above its cap
        self.assertEqual(capped.task_spent("T-01"), TASK)  # 4 runs of 100, a fifth capped at 20: stops at 420
        opened = goalbudget.Account(9999, 0, {"T-01": TASK})
        for _ in range(10):  # G-0697a: bounded; the old loop waited for a True that G-0694a made impossible and hung
            self.assertFalse(goalrun.task_cap_crossed(OPEN, opened, "T-01"))  # open mode never ends the build for the budget
            opened._spent["T-01"]["builder"] = opened.task_spent("T-01") + 100  # open mode starts it with the per run cap, the run settles at 100
        self.assertEqual(opened.task_spent("T-01"), 1000)  # ten runs, far past 420: only per_run and the day cap stop a run in open mode

    def test_a_fix_try_has_its_own_budget_of_the_task_budget_whatever_the_task_spent(self):
        # the e2e34 path: 600 spent, then fix try 2 of 420 spent 300 more: 900 of 420. Open mode lets the try start (the goal budget of 140 is spent) ...
        try_left = TASK - 0
        self.assertEqual(goalbudget.next_cap(try_left, 140 - 600, PER_RUN, 5000), (0, "goal"))  # ... capped mode stops it here, at its start, on the goal budget
        self.assertFalse(goalrun.fix_cap_crossed(OPEN, TASK, try_left))
        spent = 0
        for _ in range(9):  # G-0697a: open mode never ends a try for its fix budget (G-0694a); capped mode ends it through next_cap
            self.assertFalse(goalrun.fix_cap_crossed(OPEN, TASK, TASK - spent))
            spent += 100
        self.assertEqual(spent, 900)
        self.assertEqual(goalbudget.next_cap(TASK - 500, 9999, PER_RUN, 5000)[0], 0)  # capped: a spent try budget stops the next run
        self.assertEqual(SPENT + 300, 900)

    def test_the_worst_case_figures_of_the_log(self):
        big = min(taskuu.SIZE_FALLBACK_UU["9+"], taskuu.CEILING_UU)
        r, k = needsyou.MAX_RECHECKS, goalfix.MAX_TRIES
        self.assertEqual((big, r, k), (500, 5, 3))
        self.assertEqual(budget.task_worst_case_uu(big, 600, r, True), 6594)  # 6 allowances of 499 + 600
        self.assertEqual(budget.task_worst_case_uu(big, 600, r, True, None, k), 26376)  # a yes starts the 3 fix tries again: x 4
        self.assertEqual(budget.task_worst_case_uu(big, 600, r, False, 500), 500)  # capped: the day cap of 500 ends it


class CappedLine(Case):
    def budget_line(self, mode):
        d = self.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        (d.root / "units.yaml").write_text(f"version: 1\nlimits:\n  per_run: 600\n  mode: {mode}\n", encoding="utf-8")
        d.print_budget_mode()
        return [l for l in self.out if l.startswith("Budget mode:")]

    def test_the_capped_line_states_the_worst_case_and_the_day_cap(self):
        line = self.budget_line("capped")[0]
        self.assertIn("worst case: ", line)
        self.assertIn("open mode would allow 6594 UU", line)
        self.assertIn("with 3 fix tries), never more than the day cap of ", line)
        self.assertIn(f"the Bedrock stop at {bedrockgate.STOP_PERCENT} percent of the credits ends Bedrock runs first", line)

    def test_the_open_line_also_states_the_fix_tries(self):
        self.assertIn("26376 UU", self.budget_line("open")[0])


class EndsFirst(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_the_day_cap_and_the_bedrock_stop_end_work_before_the_6594_figure(self):
        day = 500
        self.assertLess(budget.task_worst_case_uu(500, 600, 5, False, day), 6594)  # capped: the day cap, 500
        (self.root / "credits.yaml").write_text("version: 1\ncredits:\n  bedrock:\n    total_uu: 6000\n    read: 2026-12-23\n", encoding="utf-8")
        for n, uu in enumerate((2000, 2000, 1700), 1):  # 5700 UU spent: 300 left of 6000, exactly 5 percent
            logbook.append(self.root, budget.entry("2026-12-23", budget.reserve_text(f"{n:016x}", "u-x", "bedrock", uu * units.MICROS_PER_UU), "x", "x"))
        verdict = bedrockgate.check(credits.read(self.root), budget.read_ledger(self.root), "2026-12-23")
        self.assertEqual(verdict, bedrockgate.stop_line(300, 6000))  # the stop came at 5700 UU of Bedrock work, before 6594


class ShardSeconds(unittest.TestCase):
    def test_a_new_file_is_marked_estimated_and_apply_times_replaces_it_with_the_measured_seconds(self):
        assign = {"shards": 2, "files": {"tests/test_a.py": {"shard": 1, "seconds": 9.0}, "tests/test_b.py": {"shard": 2, "seconds": 3.0}}}
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "tests").mkdir()
        (tmp / "tests" / "__init__.py").write_text("")
        for n in ("test_a.py", "test_b.py", "test_new.py"):
            (tmp / "tests" / n).write_text("")
        new, _ = ci_shards.assign_missing(assign, tmp)
        self.assertEqual(new["files"]["tests/test_new.py"]["seconds"], 6.0)
        self.assertTrue(new["files"]["tests/test_new.py"]["estimated"])
        self.assertNotIn("estimated", new["files"]["tests/test_a.py"])
        measured, done = ci_shards.apply_times(new, {"tests/test_new.py": 0.2, "tests/test_gone.py": 5.0})
        self.assertEqual(measured["files"]["tests/test_new.py"], {"shard": 1, "seconds": 0.2} if new["files"]["tests/test_new.py"]["shard"] == 1 else {"shard": 2, "seconds": 0.2})
        self.assertEqual(measured["files"]["tests/test_a.py"], {"shard": 1, "seconds": 9.0})
        self.assertEqual(len(done), 1)

    def test_the_person_scenario_file_holds_the_ci_seconds_not_the_typed_average(self):
        entry = json.loads((REPO / "tools" / "ci_shards.json").read_text(encoding="utf-8"))["files"]["tests/test_shadow_person_scenario.py"]
        self.assertEqual(entry["seconds"], 0.2)  # mean of 14 shard reports of the CI run 51886078765 (3.10 and 3.13): 0.201 and 0.159 s per file
        self.assertNotIn("estimated", entry)


if __name__ == "__main__":
    unittest.main()
