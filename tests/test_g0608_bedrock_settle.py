"""Q-1297 (G-0608): a settled Bedrock run of a model with no units.yaml rate row counts its reported tokens at the list price, not at the flat unknown
worst case (100 UU). Real code, fakes only: no network, no AWS call."""
from __future__ import annotations

import unittest

from deploy import bedrock_bench
from tests.test_g0557_harness_gaps import GPTOSS, QWEN, TODAY, Base, RATES
from umwayi import agents, bedrockgate, units

UNITS = ("version: 1\npublic: true\nplatforms:\n  bedrock:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n    region: us-east-1\n"
         "    limit:\n      cap_uu: 11400\n")


class ListPriceTests(unittest.TestCase):
    def test_table_equals_the_bench_prices(self):
        self.assertEqual({m: (round(a * 1_000_000), round(b * 1_000_000)) for m, (a, b) in bedrock_bench.PRICES.items()}, bedrockgate.LIST_MICROS_PER_MTOK)

    def test_list_micros_prices_both_types(self):
        got = bedrockgate.list_micros({(GPTOSS, "input"): 1_000_000, (GPTOSS, "output"): 1_000_000})
        self.assertEqual(got, 150_000 + 600_000)

    def test_never_less_than_one_uu_and_none_when_unknown(self):
        self.assertEqual(bedrockgate.list_micros({(GPTOSS, "input"): 10}), units.MICROS_PER_UU)
        self.assertIsNone(bedrockgate.list_micros({("vendor.unlisted", "input"): 10}))
        self.assertIsNone(bedrockgate.list_micros({(GPTOSS, "input"): 0}))
        self.assertIsNone(bedrockgate.list_micros({(GPTOSS, "cache_read"): 5}))


class SettleTests(Base):
    def settle(self, model, usage, rates=""):
        (self.root / "units.yaml").write_text(UNITS + rates, encoding="utf-8")
        run = self.run_of("u-bedrock-opencode-qwen")
        run.agent = agents.replace(run.agent, model="amazon-bedrock/" + model)
        run.route_usage, run.proc = usage, object()
        seen = []
        run._budget_log = lambda *a, **k: seen.append(a[0]) or None
        run._broker_end = lambda: False
        run._c2 = lambda: False
        run.signalled = False
        run.budget = {"units": units.load(self.root, TODAY), "run": "0" * 16, "micros": 100 * units.MICROS_PER_UU, "receiver": None}
        return run._settle(agents.Result(0, [])), seen[0]

    def test_no_rate_row_settles_at_the_list_price_not_100_uu(self):
        result, text = self.settle(GPTOSS, {"input": 40_000, "output": 10_000})
        self.assertIn(f"declared {40_000 * 150_000 // 1_000_000 + 10_000 * 600_000 // 1_000_000} micros", text)  # 12000 micros
        self.assertNotIn("100 UU", result.lines[-1])
        self.assertIn("2 UU", result.lines[-1])

    def test_tiny_run_is_one_uu(self):
        _, text = self.settle(GPTOSS, {"input": 5, "output": 5})
        self.assertIn(f"declared {units.MICROS_PER_UU} micros", text)

    def test_no_token_report_stays_at_the_worst_case(self):
        result, _ = self.settle(GPTOSS, None)
        self.assertIn("unknown", result.lines[-1])
        self.assertIn("100 UU", result.lines[-1])

    def test_unlisted_model_stays_at_the_worst_case(self):
        result, _ = self.settle("vendor.unlisted-1", {"input": 100, "output": 100})
        self.assertIn("unknown", result.lines[-1])
        self.assertIn("100 UU", result.lines[-1])

    def test_a_units_rate_row_still_wins(self):
        result, text = self.settle(QWEN, {"input": 1_000_000, "output": 500_000}, rates=RATES)
        self.assertIn(f"{500000 + 600000} micros", result.lines[-1])
        self.assertIn("measured", text)


if __name__ == "__main__":
    unittest.main()
