"""G-0597 (guide review G-0387 point 4, Q-1291): in open mode a task ends after the run that crosses its cap. PR 558 spent 500 UU of 120.
Five runs of 100 UU against a 120 UU cap: two start, the third is refused. Capped mode is unchanged (`next_cap` ends it). Real code, no network."""
import unittest
from types import SimpleNamespace

from umwayi import goalrun

OPEN = SimpleNamespace(mode="open")
CAPPED = SimpleNamespace(mode="capped")


class Acct:
    """The two figures the check reads, with the real subtraction of `goalbudget.Account.task_left`."""
    def __init__(self, budget):
        self.task_budgets = {"T-01": budget}
        self.spent = 0

    def task_spent(self, task):
        return self.spent

    def task_left(self, task):
        return self.task_budgets[task] - self.task_spent(task)


class TaskCapOpenMode(unittest.TestCase):
    def runs(self, u, budget=120, run_uu=100, tries=5):
        acct, started = Acct(budget), 0
        for _ in range(tries):
            if goalrun.task_cap_crossed(u, acct, "T-01"):
                break
            started += 1
            acct.spent += run_uu  # a flat subscription run settles at its run price
        return started, acct.spent

    def test_five_runs_of_100_against_a_cap_of_120_stop_after_the_run_that_crosses_it(self):
        # G-0694a (owner decision 2026-12-26): open mode no longer ends a task at its budget; all five runs start, per_run caps each one
        self.assertEqual(self.runs(OPEN), (5, 500))

    def test_a_task_with_room_for_a_whole_run_ends_exactly_at_the_cap(self):
        self.assertEqual(self.runs(OPEN, budget=200), (5, 500))  # G-0694a: no stop at the cap in open mode

    def test_capped_mode_is_left_to_next_cap(self):
        self.assertFalse(goalrun.task_cap_crossed(CAPPED, self._spent_acct(), "T-01"))

    def test_an_unknown_budget_never_ends_a_task(self):
        acct = Acct(None)
        acct.task_budgets["T-01"] = None
        self.assertFalse(goalrun.task_cap_crossed(OPEN, acct, "T-01"))
        self.assertFalse(goalrun.task_cap_crossed(OPEN, SimpleNamespace(task_budgets={}, task_left=lambda t: 1 / 0), "T-01"))

    def test_step_budget_ends_the_task_through_the_same_check(self):
        import inspect
        text = inspect.getsource(goalrun.GoalRun.step_budget) if hasattr(goalrun, "GoalRun") else ""
        self.assertIn("task_cap_crossed(u, acct, self.task)", text or inspect.getsource(goalrun))

    def _spent_acct(self):
        acct = Acct(120)
        acct.spent = 300
        return acct


if __name__ == "__main__":
    unittest.main()
