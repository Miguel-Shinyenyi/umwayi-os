"""G-0675: the day cap judges measured spend plus work in flight (declared estimates do not close the day), and umwayi
commits the work of an Aider Bedrock builder. Fakes only: a temp root, no network, no subprocess."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from deploy import driver
from tests import test_deploy_driver as base
from umwayi import budget, goalrun, logbook, units

DAY = "2026-12-11"
CAP = base.PROJECT.daily_cap_uu


class CapTests(base.Case):
    def put(self, text):
        root = self.home / "root"
        root.mkdir(parents=True, exist_ok=True)
        logbook.append(root, budget.entry(DAY, text, "x", "x"))

    def run_settled(self, n, tag, uu):
        run = f"{n:016x}"
        self.put(budget.reserve_text(run, "a", "claude-code", uu * units.MICROS_PER_UU))
        self.put(budget.settle_text(run, "a", "claude-code", uu * units.MICROS_PER_UU, units.Reading(tag, uu * units.MICROS_PER_UU, "t"), None))

    def over(self):
        d = self.driver()
        d.sleep = lambda s: None
        return d.over_cap()

    def test_declared_spend_over_the_cap_does_not_close(self):
        self.run_settled(1, "declared", CAP + 100)
        self.assertFalse(self.over())

    def test_measured_spend_over_the_cap_closes(self):
        self.run_settled(2, "measured", CAP + 5)
        self.assertTrue(self.over())

    def test_work_in_flight_counts(self):
        self.put(budget.reserve_text(f"{3:016x}", "a", "claude-code", (CAP + 5) * units.MICROS_PER_UU))
        self.assertTrue(self.over())

    def test_declared_plus_a_little_measured_stays_open(self):
        self.run_settled(4, "declared", CAP + 100)
        self.run_settled(5, "measured", 3)
        self.assertFalse(self.over())


class CommitTests(unittest.TestCase):
    def test_aider_builder_is_committed_by_umwayi(self):
        self.assertTrue(goalrun.cannot_commit_itself(NS(platform="bedrock-aider", writes=True)))
        self.assertTrue(goalrun.cannot_commit_itself(NS(platform="codex", writes=True)))
        self.assertFalse(goalrun.cannot_commit_itself(NS(platform="bedrock-aider", writes=False)))
        self.assertFalse(goalrun.cannot_commit_itself(NS(platform="claude-code", writes=True)))


if __name__ == "__main__":
    unittest.main()
