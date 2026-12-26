"""G-0648: open mode ends a fix try after the run that crossed its fix budget (e2e29: G-M0110 T-01 spent 440 of 120 UU, 140 on the build, 300 in fix try 1). Fakes only."""
import inspect
import unittest
from types import SimpleNamespace

from umwayi import goalrun

OPEN = SimpleNamespace(mode="open")
CAPPED = SimpleNamespace(mode="capped")


class FixCapOpenMode(unittest.TestCase):
    def runs(self, u, budget=120, run_uu=100, tries=5):
        spent, started = 0, 0
        for _ in range(tries):
            if goalrun.fix_cap_crossed(u, budget, budget - spent):
                break
            started += 1
            spent += run_uu
        return started, spent

    def test_runs_of_100_against_a_fix_budget_of_120_stop_after_the_crossing_run(self):
        self.assertEqual(self.runs(OPEN), (5, 500))  # G-0694a (owner decision 2026-12-26): open mode ends no try at its fix budget

    def test_capped_mode_is_left_to_next_cap(self):
        self.assertFalse(goalrun.fix_cap_crossed(CAPPED, 120, -180))

    def test_room_left_or_unknown_figures_never_end_a_try(self):
        self.assertFalse(goalrun.fix_cap_crossed(OPEN, 120, 20))
        self.assertFalse(goalrun.fix_cap_crossed(OPEN, None, 0))
        self.assertFalse(goalrun.fix_cap_crossed(OPEN, 120, None))

    def test_the_fix_step_budget_reads_the_check(self):
        self.assertIn("fix_cap_crossed(u, self.fix_budget, try_left)", inspect.getsource(goalrun._FixRun.step_budget))


if __name__ == "__main__":
    unittest.main()
