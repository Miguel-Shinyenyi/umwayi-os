"""G-0711c T3 (E38-21, e2e38 line 546): the goal report header printed the DRAWN builder and tester, not the agents that ran after a swap or a
redraw. It now adds `(ran: AGENT)` when the newest started run of a role is by another agent."""
import unittest
from unittest import mock

from tests.goal import test_blocked as tb
from umwayi import goal


def started(role, agent):
    return {"kind": "started", "at": "2026-12-26T14:00:00Z", "data": {"role": role, "agent": agent, "cap_uu": 100}}


class RanWord(unittest.TestCase):
    def test_the_words(self):
        self.assertEqual(goal._ran_word("u-hermes-build", "u-vibe-build"), "u-hermes-build (ran: u-vibe-build)")
        self.assertEqual(goal._ran_word("u-a", "u-a"), "u-a")
        self.assertEqual(goal._ran_word("u-a", None), "u-a")
        self.assertEqual(goal._ran_word("", None), "(none)")


class Header(unittest.TestCase):
    def setUp(self):
        # The fixture of the blocked builder tests is used, its own tests are not inherited: its setUp is called by hand, so its cleanups run here.
        self.fx = tb.BlockedBuilderTests("run_builder")
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def header(self, events):
        goal_id = self.fx.approved(1)
        with mock.patch.object(goal, "_events", lambda ctx, g, t: (events, [])):
            return next(l for l in goal.report_lines(self.fx.ctx(), goal_id) if l.startswith("State: "))

    def test_a_swapped_builder_and_a_redrawn_tester_are_named(self):
        text = self.header([started("builder", "u-vibe-build"), started("tester", "u-codex")])
        self.assertIn("builder ", text)
        self.assertIn("(ran: u-vibe-build)", text)
        self.assertIn("(ran: u-codex)", text)

    def test_no_run_leaves_the_header_as_it_was(self):
        self.assertNotIn("(ran:", self.header([]))


if __name__ == "__main__":
    unittest.main()
