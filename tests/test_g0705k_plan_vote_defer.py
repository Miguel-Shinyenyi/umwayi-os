"""G-0705k (E37-18, e2e37 10:59:33): a plan vote raised PanelWait when no seat was free, the pass said `ended with a fault (PanelWait)` and the plan
waited with nothing retrying it. In shadow mode the plan and answer votes now use the same fallback as the queue votes (two seats of the same roster)
and, with fewer than two free, are kept (`shadow.deferred`) and answered `deferred`. Outside shadow mode the PanelWait rises as before. Fakes only."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep, shadow
from tests.test_g0705k_quorum_fallback import BUILDER, GUIDE, SPARE, VIBE, Base
from umwayi import panel


class SeatOrDeferTests(Base):
    def wait(self, *a, **k):
        raise panel.PanelWait("a panel of one helper judges nothing", ["x"])

    def setUp(self):
        super().setUp()
        self.said = []
        p = mock.patch.object(shadow, "judges_for", self.wait)
        p.start()
        self.addCleanup(p.stop)

    def seat(self, names, ref="plan-G-1"):
        return panelstep.seat_or_defer(self.root, ref, BUILDER, names, "ab" * 8, "plan G-1", self.said.append)

    def test_two_free_seats_of_the_roster_judge_the_plan(self):
        got = self.seat([BUILDER, GUIDE, SPARE])
        self.assertEqual(got.judges, (GUIDE, SPARE))
        self.assertEqual(shadow.deferred(self.root), {})

    def test_with_too_few_seats_the_vote_is_kept_and_one_line_says_so(self):
        self.assertIsNone(self.seat([BUILDER, GUIDE]))
        self.assertEqual(shadow.deferred(self.root), {"plan-G-1": "no_seat"})
        self.assertEqual(self.said, [panelstep.LINE_VOTE_DEFERRED % ("plan G-1", shadow.no_seat_text(self.root, BUILDER, [BUILDER, GUIDE]))])  # G-0710c: the line counts agents and helpers

    def test_a_seat_that_returns_clears_the_kept_vote(self):
        self.assertIsNone(self.seat([BUILDER, GUIDE]))
        self.assertIsNotNone(self.seat([BUILDER, GUIDE, SPARE]))
        self.assertEqual(shadow.deferred(self.root), {})

    def test_outside_shadow_mode_the_panel_wait_rises_as_before(self):
        Path(self.root, "main-goal.md").write_text("# Main goal\n\n## Current module\n\nOther\n", encoding="utf-8")
        with self.assertRaises(panel.PanelWait):
            self.seat([BUILDER, GUIDE, SPARE])
        self.assertEqual(shadow.deferred(self.root), {})

    def test_the_plan_step_answers_deferred_not_a_fault(self):
        got = panelstep.plan(self.root, "G-1", BUILDER, [BUILDER, GUIDE], run=lambda *a: "", out=self.said.append, seed="ab" * 8)
        self.assertEqual(got, panelstep.DEFERRED)

    def test_the_answer_step_answers_deferred_not_a_fault(self):
        got = panelstep.answer(self.root, "G-1", "T-01", BUILDER, [BUILDER, GUIDE], run=lambda *a: "", out=self.said.append, seed="ab" * 8)
        self.assertEqual(got, panelstep.DEFERRED)
        self.assertIn("answer-G-1-T-01", shadow.deferred(self.root))


if __name__ == "__main__":
    unittest.main()
