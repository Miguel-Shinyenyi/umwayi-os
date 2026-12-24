"""G-0552: Bedrock spend counts cache tokens. Fake Converse replies, real reader, real report and pricing, real stop gate."""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from umwayi import agents, bedrockgate, budget, clisession, credits, logbook, routeplatform, units

MODEL = "qwen.rate-one"
RATES = "".join(f"    {t}:\n      value: {v}\n      date: 2026-12-23\n      source: https://aws.amazon.com/bedrock/pricing/\n"
                for t, v in (("input", 1_000_000), ("output", 2_000_000)))
UNITS = ("version: 1\npublic: true\nplatforms:\n  bedrock:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n    region: us-east-1\n"
         f"    limit:\n      cap_uu: 11400\nmodels:\n  {MODEL}:\n{RATES}")
TODAY = "2026-12-24"


def reply(**usage):
    return json.dumps({"output": {"message": {"role": "assistant", "content": [{"text": "x"}]}}, "stopReason": "end_turn", "usage": usage})


def report_of(text):
    run = agents._Run.__new__(agents._Run)
    run.agent = agents.Agent(name="u-bedrock-x", platform="bedrock", command="aws", transport="cli", workdir="/tmp", model=MODEL)
    run.route_usage = routeplatform.bedrock_usage(text)
    return run._bedrock_report()


class ReaderTests(unittest.TestCase):
    def test_no_cache_fields_and_a_matching_total(self):
        u = routeplatform.bedrock_usage(reply(inputTokens=100, outputTokens=20, totalTokens=120))
        self.assertEqual(u, {"input": 100, "output": 20})
        self.assertEqual(routeplatform.bedrock_input_total(u), 100)

    def test_cache_fields_count_as_input(self):
        u = routeplatform.bedrock_usage(reply(inputTokens=7, outputTokens=20, totalTokens=1027, cacheReadInputTokens=800, cacheWriteInputTokens=200))
        self.assertEqual(u, {"input": 7, "output": 20, "cache_read": 800, "cache_creation": 200})
        self.assertEqual(routeplatform.bedrock_input_total(u), 1007)

    def test_a_total_larger_than_input_plus_output_gives_the_unsplit_rest(self):
        u = routeplatform.bedrock_usage(reply(inputTokens=7, outputTokens=20, totalTokens=1027))
        self.assertEqual(u, {"input": 7, "output": 20, "unsplit": 1000})
        self.assertEqual(routeplatform.bedrock_input_total(u), 1007)
        self.assertEqual(clisession.converse_usage(reply(inputTokens=7, outputTokens=20, totalTokens=5)), {"input": 7, "output": 20})
        self.assertEqual(routeplatform.bedrock_input_total(None), 0)

    def test_the_report_prices_every_input_token_and_shows_the_split(self):
        r = report_of(reply(inputTokens=7, outputTokens=20, totalTokens=1027, cacheReadInputTokens=800, cacheWriteInputTokens=200))
        self.assertEqual(r["tokens"], {(MODEL, "input"): 1007, (MODEL, "output"): 20})
        self.assertEqual(r["by_type"], {"input": 7, "output": 20, "cache_read": 800, "cache_creation": 200})
        r = report_of(reply(inputTokens=7, outputTokens=20, totalTokens=1027))
        self.assertEqual(r["tokens"][(MODEL, "input")], 1007)
        self.assertEqual(r["by_type"]["input"], 1007)
        line = budget.settle_text("0" * 16, "u-bedrock-x", "bedrock", 0, units.Reading(units.DECLARED, 1, "x"), report_of(reply(
            inputTokens=7, outputTokens=20, totalTokens=1027, cacheReadInputTokens=800, cacheWriteInputTokens=200)))
        self.assertIn("tokens input 7, output 20, cache_read 800, cache_creation 200", line)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "units.yaml").write_text(UNITS, encoding="utf-8")
        (self.root / "credits.yaml").write_text("version: 1\ncredits:\n  bedrock:\n    total_uu: 12000\n    read: 2026-12-24\n", encoding="utf-8")

    def settled_uu(self, text, run):
        micros = 20_000_000_000  # a reservation far above the spend
        logbook.append(self.root, budget.entry(TODAY, budget.reserve_text(run, "u-bedrock-x", "bedrock", micros), "x", "x"))
        rep = report_of(text)
        reading = units.reading(units.load(self.root, TODAY), "bedrock", rep, True, micros)
        self.assertEqual(reading.tag, "measured", reading)  # Q-1259: a route reply with token counts is measured
        logbook.append(self.root, budget.entry(TODAY, budget.settle_text(run, "u-bedrock-x", "bedrock", micros, reading, rep), "x", "x"))
        return bedrockgate.spent_uu_since(budget.read_ledger(self.root), "2026-12-24")

    def test_the_gate_sees_the_larger_spend_of_cache_tokens(self):
        # 1M input at 1 dollar per million and 20k output at 2: US$1.04 with the cache, US$0.04 without
        plain = self.settled_uu(reply(inputTokens=1000, outputTokens=20000, totalTokens=21000), "0000000000000001")
        cached = self.settled_uu(reply(inputTokens=1000, outputTokens=20000, totalTokens=1021000, cacheReadInputTokens=1_000_000 - 1000), "0000000000000002")
        self.assertEqual(plain, 5)
        self.assertGreater(cached - plain, 90)
        cut = bedrockgate.status(credits.read(self.root), budget.read_ledger(self.root), TODAY)
        self.assertEqual(cut[0], 12000 - cached)

    def test_the_total_only_reply_is_priced_too(self):
        plain = self.settled_uu(reply(inputTokens=7, outputTokens=20, totalTokens=27), "0000000000000003")
        more = self.settled_uu(reply(inputTokens=7, outputTokens=20, totalTokens=2_000_027), "0000000000000004")
        self.assertGreater(more - plain, 150)


if __name__ == "__main__":
    unittest.main()
