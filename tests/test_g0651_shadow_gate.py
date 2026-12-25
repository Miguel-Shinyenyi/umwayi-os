"""G-0651: in shadow mode the track record gate does not hand work to the owner. Fakes only."""
import unittest

from deploy import panelstep, shadow
from tests.test_panel_approves import Case
from umwayi import goalstate as gs
from umwayi import panel

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"


class HelperTests(unittest.TestCase):
    def test_gate_open_in_shadow_closed_outside_with_no_rows(self):
        self.assertFalse(panel.shadow_gate_open([], "plan", 20, False))
        self.assertTrue(panel.shadow_gate_open([], "plan", 20, True))

    def test_the_words_say_how_many_and_when(self):
        rows = [panel.vote_row("plan", "G-1", None, "merge", True)]
        self.assertEqual(panel.gate_words(rows, "plan", 20),
                         "the panel has 1 of 20 agreeing plan rows, it acts alone after 20")


class PlanGateTests(Case):
    def vote(self, goal, **kw):
        return panelstep.plan(self.root, goal, "claude-guide", ["claude-guide", "muse-code", "opencode"], run=self.judge,
                              when=self.when, out=self.out.append, seed=__import__("tests.test_panel", fromlist=["SEED"]).SEED,
                              shadow_file=self.shadow, auto=True, **kw)

    def ready(self):
        self.g_approved()
        goal = self.g_start()
        self.terminal = False
        self.allow("panel_approve")
        return goal

    def test_outside_shadow_mode_the_owner_waits_with_plain_words(self):
        goal = self.ready()
        self.assertEqual(self.vote(goal), "approve")
        self.assertFalse(gs.read_goal(self.root, goal)["approved"])
        text = "\n".join(self.out)
        self.assertIn("shadow_not_enough", text)
        self.assertIn("the panel has 0 of 20 agreeing plan rows, it acts alone after 20", text)

    def test_in_shadow_mode_the_panel_approves_with_no_rows(self):
        goal = self.ready()
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        self.assertEqual(self.vote(goal), "approved", self.out + self.err)
        self.assertTrue(gs.read_goal(self.root, goal)["approved"])

    def test_the_outcome_settles_the_row_in_shadow_mode(self):
        goal = self.ready()
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        self.vote(goal)
        self.assertEqual(shadow.settle(self.root, self.shadow), 0)  # the task has not merged: pending
        for t in gs.list_tasks(self.root, goal):
            gs.change_state(self.root, goal, t, "needs owner", "busy", when=self.when, now=self.clock())
            gs.change_state(self.root, goal, t, "stopped", "owner", when=self.when, now=self.clock())
        self.assertEqual(shadow.settle(self.root, self.shadow), 1)
        got = panel.settled(shadow.read_rows(self.shadow))
        self.assertEqual([r["match"] for r in got], [False])


if __name__ == "__main__":
    unittest.main()
