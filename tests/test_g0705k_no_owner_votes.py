"""G-0705k (E37-15, e2e37 10:54:16): six queue decisions went to the owner with `no panel could be seated` in shadow mode, where there is no
owner. Now `judges_for` failing falls back to two seats of the same roster, and with fewer than two free the row is kept for the head of the
next slice. Outside shadow mode the owner line stays. Fakes only."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgeslice, panelstep, shadow
from tests.test_g0705k_quorum_fallback import BUILDER, GUIDE, SPARE, VIBE, Base, line
from umwayi import panel, queuedecide, taskqueue

WHEN = "2026-12-26"


class NoOwnerTests(Base):
    def setUp(self):
        super().setUp()
        self.out = []
        self.limit = set()
        for p in (mock.patch.object(shadow, "judges_for", self.no_panel), mock.patch.object(shadow, "log_vote", lambda *a, **k: True),
                  mock.patch.object(shadow, "log_today", lambda root, when=None: WHEN)):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def no_panel(*a, **k):
        raise panel.PanelError("a panel of one helper judges nothing")

    def judge(self, root, agent, prompt):
        return line(prompt.rsplit("Nonce: ", 1)[1].strip())

    def run_rows(self, names):
        return panelstep.queue_decisions(self.root, BUILDER, names, run=self.judge, when=WHEN, out=self.out.append, seed="ab" * 8,
                                         auto=True, allowed=lambda rid: True)

    def test_two_free_seats_of_the_roster_judge_the_row(self):
        row = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", WHEN)
        self.assertEqual(self.run_rows([BUILDER, GUIDE, SPARE]), ["answered"], self.out)
        self.assertFalse(any("no panel could be seated" in x for x in self.out), self.out)
        self.assertEqual([r.status for r in taskqueue.list_rows(self.root) if r.id == row.id], ["answered"])

    def test_with_fewer_than_two_seats_the_row_waits_and_never_goes_to_the_owner(self):
        row = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", WHEN)
        self.assertEqual(self.run_rows([BUILDER, GUIDE]), ["waits"], self.out)
        self.assertFalse(any("goes to the owner" in x for x in self.out), self.out)
        self.assertEqual(shadow.deferred(self.root), {row.id: "no_seat"})

    def test_outside_shadow_mode_the_owner_line_stays(self):
        Path(self.root, "main-goal.md").write_text("# Main goal\n\n## Current module\n\nOther\n", encoding="utf-8")
        row = taskqueue.add(self.root, "decision", "Rename the helper file", "Do it.", WHEN)
        self.assertEqual(self.run_rows([BUILDER, GUIDE, SPARE]), ["owner"])
        self.assertIn(queuedecide.LINE_OWNER % (row.id, "no panel could be seated"), self.out)

    def test_judges_fallback_prefers_two_platforms_and_skips_closed_seats(self):
        names = [BUILDER, GUIDE, SPARE, VIBE, "u-codex"]
        self.limit = {VIBE}
        got = shadow.judges_fallback(self.root, BUILDER, names)
        self.assertEqual(got.judges, (GUIDE, "u-codex"))
        with self.assertRaises(panel.PanelError):
            shadow.judges_fallback(self.root, BUILDER, [BUILDER, GUIDE, VIBE])


if __name__ == "__main__":
    unittest.main()
