"""B3 of the self-build blockers (G-0149): goal status shows when a plan must be approved, and an expired plan as expired.

G-0010 was planned on 2026-11-26 and its 7 days ran out on 2026-12-03 while `goal status` still listed it as waiting ("denied now") with an
approve line; the owner's approve on 2026-12-07 was then refused. Now a waiting plan names its deadline, an expired one says it can no longer
be approved and gives no approve line, and a goal stopped for that reason says why."""
from tests.goal import cmdsupport as cs
from umwayi import goal as gl
from umwayi import goalstate as gs


class PlanExpiryTests(cs.CmdCase):
    def status(self, goal):
        return "\n".join(gl.status_lines(self.ctx(), goal))

    def test_a_waiting_plan_names_its_deadline(self):
        goal = self.g_start()
        text = self.status(goal)
        self.assertIn("has a plan that waits for you", text)
        self.assertRegex(text, r"Approve before \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC\.")
        self.assertIn(f"Approve with: umwayi goal approve {goal}", text)

    def test_an_expired_plan_is_shown_as_expired_with_no_approve_line(self):
        goal = self.g_start()
        self.clock.advance(8 * 24 * 3600)
        text = self.status(goal)
        self.assertIn("EXPIRED unanswered", text)
        self.assertIn("plan the goal again with umwayi goal start", text)
        self.assertNotIn("waits for you", text)
        self.assertNotIn("Approve with:", text)

    def test_a_goal_stopped_because_its_plan_expired_says_why(self):
        goal = self.g_start()
        self.clock.advance(8 * 24 * 3600)
        self.assertEqual(self.g_approve(goal), 2)  # the approve runs the housekeeping that stops it
        self.assertEqual(gs.read_goal(self.root, goal)["stopped"], "unanswered")
        self.assertIn("The plan expired unanswered (7 days).", self.status(goal))
