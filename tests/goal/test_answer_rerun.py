"""B2 of the self-build blockers (G-0149): `goal answer G T yes` says what yes means before anything runs: the builder starts the task
over from its packet, and the UU left of the task budget, which a rerun does not reset. G-0011 was answered without that being said."""
import unittest

from tests.goal import cmdsupport as cs
from umwayi import goal as gl
from umwayi import goalstate as gs


class RerunLinesTests(unittest.TestCase):
    def task(self, budget, spent):
        return {"packet": {"budget_uu": budget}, "spent_uu": spent}

    def test_the_lines_say_it_rebuilds_and_the_budget_left(self):
        lines = gl.rerun_lines(self.task(300, 118))
        self.assertIn("the builder starts the task over", lines[0])
        self.assertEqual(lines[1], "Budget of the rerun: 182 of 300 UU left (118 UU already spent on this task; a rerun does not reset it).")
        self.assertEqual(len(lines), 2)

    def test_a_spent_budget_says_the_next_start_stops(self):
        lines = gl.rerun_lines(self.task(100, 130))
        self.assertIn("0 of 100 UU left", lines[1])
        self.assertIn("stops at once for budget", lines[2])

    def test_no_budget_in_the_packet_says_only_what_yes_means(self):
        self.assertEqual(len(gl.rerun_lines({"packet": {}, "spent_uu": 5})), 1)


class AnswerYesTests(cs.CmdCase):
    def test_answer_yes_prints_the_rerun_lines(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "unclear", when=self.when, now=self.clock())
        self.assertEqual(self.call("answer", goal, "T-01", "yes"), 0, self.err)
        out = "\n".join(self.out)
        self.assertIn("Yes means run it again", out)
        self.assertIn("Budget of the rerun:", out)
        self.assertIn("Answering starts nothing", out)

    def test_answer_no_prints_no_rerun_lines(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "unclear", when=self.when, now=self.clock())
        self.assertEqual(self.call("answer", goal, "T-01", "no"), 0, self.err)
        self.assertNotIn("Budget of the rerun", "\n".join(self.out))


if __name__ == "__main__":
    unittest.main()
