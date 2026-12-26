"""Q-1439 (G-0703d): in shadow mode a task whose gate said no (`agent_cannot_be_gated`) is a gap row that names the helper and the one set up
step, not a wait for the owner. The gate itself stays closed. Real code in a planted root."""
from tests.goal.goalsupport import GoalCase
from umwayi import failurectx, gapfeed, goal as gl, needsyou, taskqueue

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
CAUSE = (("cause", {"word": "agent_cannot_be_gated"}),)


class GateGapTests(GoalCase):
    def parked(self, shadow=True):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved()
        self.move(goal, "T-01", "needs owner", "config", facts=CAUSE)
        return goal

    def rows(self):
        return [r for r in taskqueue.open_tasks(self.root) if r.kind == "task"]

    def test_the_cause_is_a_shadow_route(self):
        self.assertIn("agent_cannot_be_gated", needsyou.SHADOW_ROUTED)
        self.assertEqual(gapfeed.SHADOW_CAUSES["agent_cannot_be_gated"], "config")

    def test_shadow_mode_files_one_gap_row_naming_the_helper_and_the_step(self):
        failurectx.note(self.root, "gate", goal="G-0001", agent="kiro-build", cls="gate_refused")
        goal = self.parked()
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertIn(f"{goal} T-01 parked as config", rows[0].title)
        self.assertIn("helper kiro-build", rows[0].recommendation)
        self.assertIn("umwayi agent check kiro-build", rows[0].recommendation)
        self.assertIn("Do not edit agents.yaml", rows[0].recommendation)
        self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "config"))  # not on the owner list

    def test_without_a_gate_note_the_helper_is_the_tasks_builder(self):
        self.parked()
        self.assertIn("helper claude-build", self.rows()[0].recommendation)

    def test_outside_shadow_mode_it_waits_for_the_owner(self):
        goal = self.parked(shadow=False)
        self.assertEqual(self.rows(), [])
        self.assertIsNone(gl.handled_gap(self.root, goal, "T-01", "config"))
        self.assertEqual(needsyou.owner_cause(self.root, goal, "T-01", "config", shadow=False), "agent_cannot_be_gated")

    def test_shadow_mode_does_not_list_it_for_the_owner(self):
        goal = self.parked()
        self.assertIsNone(needsyou.owner_cause(self.root, goal, "T-01", "config", shadow=True))
