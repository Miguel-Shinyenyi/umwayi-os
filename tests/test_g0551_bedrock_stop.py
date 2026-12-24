"""G-0551: the automatic stop of the Bedrock route at 5 percent of the credits (umwayi/bedrockgate.py), with real code in a temp root."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from umwayi import agents, bedrockgate, budget, credits, logbook, muse, units
from umwayi.errors import ConfigError

TODAY = "2026-12-23"
UNITS = ("version: 1\npublic: true\nplatforms:\n  bedrock:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n    region: us-east-1\n"
         "    limit:\n      cap_uu: 11400\n")
RUN = "0123456789abcdef"


def agent_of():
    return agents.Agent(name="u-bedrock-x", platform="bedrock", command="aws", transport="cli", workdir="/tmp", models=("m.no-rate",))


class GateBase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        (self.root / "units.yaml").write_text(UNITS, encoding="utf-8")
        self.n = 0

    def credits(self, body="    total_uu: 12000\n    read: 2026-12-23\n"):
        (self.root / "credits.yaml").write_text(f"version: 1\ncredits:\n  bedrock:\n{body}", encoding="utf-8")

    def spend(self, day, uu, platform="bedrock", settled=None):
        self.n += 1
        run = f"{self.n:016x}"
        logbook.append(self.root, budget.entry(day, budget.reserve_text(run, "u-bedrock-x", platform, uu * units.MICROS_PER_UU), "x", "x"))
        return run

    def verdict(self):
        return bedrockgate.check(credits.read(self.root), budget.read_ledger(self.root), TODAY)


class GateTests(GateBase):
    def test_above_five_percent_runs_and_at_or_below_refuses(self):
        self.credits("    total_uu: 12000\n    left_uu: 601\n    read: 2026-12-23\n")
        self.assertIsNone(self.verdict())
        self.credits("    total_uu: 12000\n    left_uu: 600\n    read: 2026-12-23\n")
        self.assertEqual(self.verdict(), "Bedrock: stop, 5 percent of the credits is left (left 600 UU of 12000)")
        self.credits("    total_uu: 12000\n    left_uu: 0\n    read: 2026-12-23\n")
        self.assertIn("left 0 UU of 12000", self.verdict())

    def test_total_alone_is_the_credits_left(self):
        self.credits()
        self.assertIsNone(self.verdict())
        self.assertEqual(credits.read(self.root)["bedrock"].left_uu, 12000)

    def test_spend_after_the_read_reduces_the_credits_left_and_before_does_not(self):
        self.credits()
        self.spend("2026-12-22", 5000)  # before the read
        self.spend("2026-12-22", 5000, platform="muse")  # another platform
        self.assertEqual(bedrockgate.status(credits.read(self.root), budget.read_ledger(self.root), TODAY), (12000, 12000))
        self.spend("2026-12-24", 1000)
        led = budget.read_ledger(self.root)
        self.assertEqual(bedrockgate.status(credits.read(self.root), led, "2026-12-24"), (11000, 12000))
        self.spend("2026-12-24", 10500)
        self.assertEqual(bedrockgate.check(credits.read(self.root), budget.read_ledger(self.root), "2026-12-24"),
                         "Bedrock: stop, 5 percent of the credits is left (left 500 UU of 12000)")

    def test_a_settled_run_counts_at_its_settle_and_a_model_with_no_rate_at_the_worst_case(self):
        self.credits()
        run = self.spend("2026-12-24", 300)
        u = units.load(self.root, TODAY)
        fake = agents._Run.__new__(agents._Run)
        fake.agent, fake.route_usage = agents.Agent(name="u-bedrock-x", platform="bedrock", command="aws", transport="cli", workdir="/tmp", model="m.no-rate"), {"input": 10, "output": 10}
        reading = units.reading(u, "bedrock", fake._bedrock_report(), True, 300 * units.MICROS_PER_UU)
        self.assertEqual(reading.tag, "unknown")
        logbook.append(self.root, budget.entry("2026-12-24", budget.settle_text(run, "u-bedrock-x", "bedrock", 300 * units.MICROS_PER_UU, reading, None), "x", "x"))
        led = budget.read_ledger(self.root)
        self.assertGreater(led.settles[run].micros, 0)
        want = 12000 - units.uu(led.settles[run].micros)
        self.assertEqual(bedrockgate.status(credits.read(self.root), led, "2026-12-24")[0], want)

    def test_a_missing_or_bad_reading_refuses_with_the_no_reading_line(self):
        line = "Bedrock: no credit reading in credits.yaml, route off"
        self.assertEqual(bedrockgate.check({}, budget.read_ledger(self.root), TODAY), line)  # no file
        (self.root / "credits.yaml").write_text("version: 1\ncredits:\n  muse:\n    left_uu: 100\n    read: 2026-12-23\n", encoding="utf-8")
        self.assertEqual(self.verdict(), line)  # no bedrock entry
        for body in ("    left_uu: 5\n    read: 2026-12-23\n", "    total_uu: x\n    read: 2026-12-23\n", "    total_uu: 12000\n    left_uu: 13000\n    read: 2026-12-23\n",
                     "    total_uu: 12000\n    read: 2026-02-31\n", "    total_uu: 12000\n    read: 2026-12-23\n    more: 1\n"):
            self.credits(body)
            with self.assertRaises(ConfigError):
                credits.read(self.root)
        self.assertEqual(bedrockgate.check(None, budget.read_ledger(self.root), TODAY), line)  # an unreadable file
        self.credits("    total_uu: 12000\n    read: 2027-01-05\n")
        self.assertEqual(self.verdict(), line)  # dated in the future

    def test_the_muse_entry_and_gate_are_unchanged(self):
        (self.root / "credits.yaml").write_text("version: 1\ncredits:\n  muse:\n    left_uu: 14000\n    read: 2026-12-12\n", encoding="utf-8")
        r = credits.read(self.root)["muse"]
        self.assertEqual((r.left_uu, r.total_uu), (14000, None))
        (self.root / "credits.yaml").write_text("version: 1\ncredits:\n  muse:\n    total_uu: 5\n    read: 2026-12-12\n", encoding="utf-8")
        with self.assertRaises(ConfigError):
            credits.read(self.root)
        self.assertIn("muse", muse.gates.__doc__.lower())

    def test_budget_status_shows_the_credits_and_the_stop(self):
        self.credits("    total_uu: 12000\n    left_uu: 600\n    read: 2026-12-23\n")
        code, lines = budget.status(self.root, TODAY, TODAY)
        text = "\n".join(lines)
        self.assertEqual(code, 0, text)
        self.assertIn("credits bedrock: 600 UU left of 12000", text)
        self.assertIn("Bedrock: stop, 5 percent of the credits is left (left 600 UU of 12000)", text)
        (self.root / "credits.yaml").unlink()
        self.assertIn("Bedrock: no credit reading in credits.yaml, route off", "\n".join(budget.status(self.root, TODAY, TODAY)[1]))


class ReserveTests(GateBase):
    def reserve(self):
        run = agents._Run.__new__(agents._Run)
        run.agent, run.root, run.options = agent_of(), self.root, agents.RunOptions()
        run.clock = lambda: TODAY
        run.log = lambda *a, **k: None
        run.result = lambda c, lines, why=None: agents.Result(c, lines)
        return run._reserve()

    def test_the_run_is_refused_before_anything_is_reserved(self):
        refused = self.reserve()  # no credits.yaml
        self.assertEqual(refused.code, 3)
        self.assertIn("Bedrock: no credit reading in credits.yaml, route off", " ".join(refused.lines))
        self.credits("    total_uu: 12000\n    left_uu: 600\n    read: 2026-12-23\n")
        refused = self.reserve()
        self.assertEqual(refused.code, 2)
        self.assertIn("Bedrock: stop, 5 percent of the credits is left (left 600 UU of 12000)", " ".join(refused.lines))
        self.assertIn("was not started", " ".join(refused.lines))
        self.credits("    total_uu: 12000\n    read: 2026-12-23\n")
        passed = self.reserve()  # the gate lets it on to the budget steps
        self.assertFalse(passed is not None and any("Bedrock:" in line for line in passed.lines))


if __name__ == "__main__":
    unittest.main()
