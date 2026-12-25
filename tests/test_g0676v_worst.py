"""G-0676v (guide G-0393 asks 1 and 2): the worst case of panel renewals is printed, the Bedrock credit stop and the proxy caps end work
whatever the renewals, and an unknown run is charged in the day cap meter. Real functions, fakes for the ledger."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from deploy import bedrockproxy as bp
from umwayi import bedrockgate, budget, gapfeed, needsyou, units

M = units.MICROS_PER_UU
DAY = "2026-12-25"


def run_id(n):
    return f"{n:016x}"


class WorstCaseTests(unittest.TestCase):
    def test_the_worst_case_is_renewals_times_the_per_run_cap_from_the_real_constants(self):
        self.assertEqual(needsyou.MAX_RECHECKS, 5)
        self.assertEqual(budget.renewal_worst_case_uu(600, needsyou.MAX_RECHECKS), 3000)
        self.assertEqual(budget.renewal_worst_case_uu(600, needsyou.MAX_RECHECKS) * gapfeed.MAX_OPEN, 15000)
        self.assertEqual(budget.renewal_worst_case_uu(-1, 5), 0)


class CreditStopHoldsWhateverTheRenewals(unittest.TestCase):
    def ledger(self, renewals, per_run_uu):
        led = budget.Ledger()
        for n in range(renewals):
            led.reserves[run_id(n)] = budget.Reserve(run_id(n), "u-bedrock-x", "bedrock", per_run_uu * M, DAY)
        return led

    def test_the_five_percent_stop_ends_the_work_at_any_number_of_renewals(self):
        readings = {"bedrock": SimpleNamespace(total_uu=12000, left_uu=12000, read=DAY)}
        stops = []
        for renewals in range(0, 40):
            stops.append(bedrockgate.check(readings, self.ledger(renewals, 600), DAY) is not None)
        self.assertFalse(stops[0])
        self.assertTrue(stops[-1])
        self.assertEqual(stops, sorted(stops))  # once stopped, more renewals never reopen it
        self.assertEqual(bedrockgate.STOP_PERCENT, 5)
        first = stops.index(True)
        self.assertEqual(first, 19)  # 19 runs of 600 UU leave 600 of 12000, which is 5 percent

    def test_the_proxy_caps_refuse_calls_whatever_the_renewals(self):
        proxy = bp.Proxy("k", "s", "token", models=("m",), max_calls=7, run_calls=3)
        codes = []
        for renewal in range(10):  # each renewal is a new run word
            codes.append(proxy.reserve_call(run=f"run{renewal}"))
        self.assertEqual([c for c in codes if c is None].__len__(), 7)
        self.assertTrue(all(c[0] == 429 for c in codes if c is not None))
        one = bp.Proxy("k", "s", "token", models=("m",), max_calls=100, run_calls=3)
        got = [one.reserve_call(run="same") for _ in range(5)]
        self.assertEqual([g is None for g in got], [True, True, True, False, False])


class UnknownIsChargedTests(unittest.TestCase):
    def test_an_unknown_run_counts_at_its_declared_worst_case_in_the_meter(self):
        led = budget.Ledger()
        led.reserves = {run_id(1): budget.Reserve(run_id(1), "x", "p", 100 * M, DAY),
                        run_id(2): budget.Reserve(run_id(2), "x", "p", 100 * M, DAY),
                        run_id(3): budget.Reserve(run_id(3), "x", "p", 100 * M, DAY),
                        run_id(4): budget.Reserve(run_id(4), "x", "p", 40 * M, DAY)}
        led.settles = {run_id(1): budget.Settle(run_id(1), "x", "p", "measured", 20 * M, (), (0, 0, 0, 0), 1, 0),
                       run_id(2): budget.Settle(run_id(2), "x", "p", "declared", 900 * M, (), (0, 0, 0, 0), 1, 0),
                       run_id(3): budget.Settle(run_id(3), "x", "p", "unknown", 100 * M, (), (0, 0, 0, 0), 1, 0)}
        got = budget.metered(led, DAY)
        self.assertEqual((got["measured"], got["declared"], got["unknown"], got["in_flight"]), (20, 900, 100, 40))
        self.assertEqual(got["metered"], 160)  # measured 20 + unknown 100 + in flight 40; the declared 900 stays out
        self.assertIn("counts measured, unknown and in flight work, 160 UU", budget.cap_split_words(got, 150))

    def test_unmetered_runs_reach_the_cap_after_a_bounded_number_of_runs(self):
        led = budget.Ledger()
        cap, worst, over_at = 300, 100, None
        for n in range(1, 20):
            led.reserves[run_id(n)] = budget.Reserve(run_id(n), "x", "p", worst * M, DAY)
            led.settles[run_id(n)] = budget.Settle(run_id(n), "x", "p", "unknown", worst * M, (), (0, 0, 0, 0), 1, 0)
            if over_at is None and budget.metered(led, DAY)["metered"] >= cap:
                over_at = n
        self.assertEqual(over_at, 3)


if __name__ == "__main__":
    unittest.main()
