"""G-0700a (owner order 2026-12-26: umwayi-os must not be limited to do its work; shadow mode, the panel stands in for the owner).

Each LIFT row of docs/limits-audit.md that G-0700a built has a fixture here that reaches the limit and shows the hand off line:
(1) fix cap: after the shadow retries of a `fix_cap` task the old code said `Needs you: ... it goes to the owner`; now the panel ends the chain
    with one named answer (no), outside shadow mode nothing changes;
(2) gap row cap: the auditor's findings beyond the cap were `held back by the cap` and re-found each slice; now in shadow mode they wait in a file
    and are fed first when a slot frees.
No network, no Modal: judges and helpers are fakes."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep
from tests.test_g0437_panel_answers_needs_you import Base, LIST
from umwayi import auditor, gapfeed, goalstate as gs, needsyou, taskqueue

SHADOW_GOAL = "# Goal\n\n## Current module\n`Shadow mode`\n"


class ChainEndTests(Base):
    def used_up(self):
        goal = self.cap_goal("no_model", "no_model")
        for _i in range(needsyou.SHADOW_FIX_CAP_RETRIES):
            self.assertIsNotNone(needsyou.bump(self.root, goal, "T-01", "fix_cap"))
        self.classes(goal, "no_model", "no_model")
        return goal

    def test_shadow_mode_ends_the_chain_with_a_named_answer_not_the_owner(self):
        (Path(self.root) / "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        goal = self.used_up()
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), ("answered_no", ["no"]), self.out)
        self.assertTrue(any(l.startswith("Chain end: goal %s task T-01 cause fix_cap" % goal) for l in self.out), self.out)
        self.assertFalse(any("goes to the owner" in l for l in self.out), self.out)

    def test_outside_shadow_mode_the_owner_still_gets_it(self):
        goal = self.cap_goal("no_model", "no_model")
        for _i in range(needsyou.MAX_RECHECKS):
            needsyou.bump(self.root, goal, "T-01", "fix_cap")
        self.classes(goal, "no_model", "no_model")
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), ("owner", []))
        self.assertIn("Needs you: goal %s task T-01 cause fix_cap went through 5 rechecks, it goes to the owner." % goal, self.out)


class AuditorBacklogTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.root = Path(self.d.name)
        self.addCleanup(self.d.cleanup)
        self.said = []

    def views(self, n):
        import types
        t = types.SimpleNamespace(state="failed", reason="fix_cap", cause="fix_cap")
        return {"G-%04d" % i: types.SimpleNamespace(approved=True, stopped=None, tasks={"T-01": t}) for i in range(1, n + 1)}

    def go(self, views):
        return auditor.audit(self.root, "2026-12-26", say=self.said.append, views=views, limit=lambda r, g: 2, planned=set())

    def test_shadow_mode_keeps_held_findings_in_a_file_and_never_says_held_back(self):
        (self.root / "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        with mock.patch.object(gapfeed.needsyou, "enabled", lambda *a, **k: True):
            for _i in range(5):
                self.go(self.views(11))
            self.assertNotIn("held back by the cap", self.said[-1])
            self.assertIn("waiting in .umwayi/auditor.json", self.said[-1])
            waiting = json.loads((self.root / auditor.FILE).read_text(encoding="utf-8"))["waiting"]
            self.assertEqual(len(waiting), 11 - gapfeed.MAX_OPEN)
            first = waiting[0]
            row = [r for r in taskqueue.open_tasks(self.root) if r.title.startswith(auditor.PREFIX)][0]
            taskqueue.close(self.root, row.id, "2026-12-26", reason="done")  # a slot frees
            self.go(self.views(11))
            fresh = json.loads((self.root / auditor.FILE).read_text(encoding="utf-8"))
            self.assertNotIn(first, fresh["waiting"], "the oldest waiting finding took the free slot")

    def test_outside_shadow_mode_the_old_line_stays(self):
        for _i in range(5):
            self.go(self.views(11))
        self.assertIn("held back by the cap", self.said[-1])


if __name__ == "__main__":
    unittest.main()
