"""G-0680f: a 27 s run measured at 1 UU is not a double charge. The goal budget falls by the settle, and the 100 UU was a later run."""
import unittest

from umwayi import budget, goalbudget, units


def ledger_with(rows):
    """A Ledger built from fixed reserve and settle rows, no file."""
    led = budget.Ledger()
    for run, agent, reserved, settled in rows:
        led.reserves[run] = budget.Reserve(run, agent, "bedrock", reserved, "2026-12-25")
        if settled is not None:
            tag, micros = settled
            led.settles[run] = budget.Settle(run, agent, "bedrock", tag, micros, (), (0, 0, 0, 0), 1, max(0, reserved - micros))
    return led


class Close(unittest.TestCase):
    def test_measured_run_costs_its_measure_not_the_reservation(self):
        led = ledger_with([("r1", "a", 1000000, (units.MEASURED, 1462))])
        self.assertEqual(goalbudget.spent_micros(frozenset(), led, "a", "r1"), 1462)
        self.assertEqual(goalbudget.spent_uu(frozenset(), led, "a", "r1"), 1)

    def test_goal_left_drops_one_uu_then_a_declared_run_drops_100(self):
        acct = goalbudget.Account(169, 0, {"T-01": 149})
        acct.record("T-01", "builder", 1)  # the 27 s run
        self.assertEqual(acct.goal_left(), 168)
        acct.record("T-01", "tester", 100)  # a later declared run: the legitimate per run figure
        self.assertEqual(acct.goal_left(), 68)

    def test_unsettled_run_counts_in_full_until_settled(self):
        led = ledger_with([("r1", "a", 1000000, None)])
        self.assertEqual(goalbudget.spent_uu(frozenset(), led, "a", "r1"), 100)

    def test_note_says_reserved_measured_released(self):
        r = units.Reading(units.MEASURED, 1462, "x")
        self.assertEqual(budget.settle_note("r1", 1000000, r),
                         "Budget: run r1 reserved 100 UU, measured 1 UU (1462 micros), released 100 UU (998538 micros).")

    def test_note_released_is_never_negative(self):
        r = units.Reading(units.UNKNOWN, 2000000, "x")
        self.assertIn("released 0 UU (0 micros)", budget.settle_note("r1", 1000000, r))


if __name__ == "__main__":
    unittest.main()
