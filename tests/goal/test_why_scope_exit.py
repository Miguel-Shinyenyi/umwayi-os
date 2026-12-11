"""G-0256 (queue row Q-0189): a scope failure names its files and a failed helper its exit code, in the owner's why file
only (0600), never in the logbook or the queue."""
import unittest

from tests.goal import runsupport as rs
from umwayi import goalwhy


class WhyTests(rs.RunCase):
    def why(self, goal):
        p = goalwhy.path(self.root, goal, "T-01")
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def everything_else(self):
        text = self.logbook_text()
        q = self.root / "queue.md"
        return text + (q.read_text(encoding="utf-8") if q.exists() else "") + "\n".join(self.out)

    def test_a_file_outside_the_packet_is_named_for_the_owner_only(self):
        goal = self.approved(1)
        steps = rs.builder_steps(files={"umwayi/piece1.py": "x = 1\n", "umwayi/stray_thing.py": "y = 2\n"})
        out = self.run_task(goal, "T-01", [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "file_outside_packet"))
        self.assertIn("scope: a changed file is outside the packet or protected: umwayi/stray_thing.py", self.why(goal))
        self.assertEqual(goalwhy.path(self.root, goal, "T-01").stat().st_mode & 0o777, 0o600)
        self.assertNotIn("stray_thing", self.everything_else())

    def test_a_failed_helper_leaves_its_exit_code(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", [{"steps": [{"exit": 7}], "spend": 1}])
        self.assertEqual((out.state, out.word), ("failed", "agent_exit_nonzero"))
        self.assertIn("builder helper ended with exit code 7 (agent_exit_nonzero)", self.why(goal))

    def test_a_task_that_passes_writes_no_why_file(self):
        goal = self.approved(1)
        self.assertEqual(self.run_task(goal, "T-01", self.good_scripts()).exit, 0)
        self.assertEqual(self.why(goal), "")


if __name__ == "__main__":
    unittest.main()
