"""G-0567, Q-1270 (Modal run e2e20): a builder run that ends with exit code 2 names its cause in the fixed form of a refused plan: the
agent, its platform, the fixed words of the exit code and the last printed line, scrubbed, once per try. The same cause word on two
fix tries in a row is said once as a repeat."""
import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase
from umwayi import refusalnote

T1 = "T-01"
SECRET = "sk-" + "a1B2c3D4e5F6g7H8i9J0k1L2"


def refused(last="Agent stopped by the guard " + SECRET):
    return [{"steps": [{"print": last}, {"exit": 2}], "spend": 1}]


class ExitCause(FixCase):
    def lines(self, key):
        return [x for x in self.out if key in x]

    def test_one_line_per_try_with_agent_platform_exit_words_and_last_line(self):
        goal = self.failed_task()
        del self.out[:]
        self.fix(goal, refused())
        got = self.lines("run refused: agent ")
        self.assertEqual(len(got), 1, self.out)
        self.assertIn(f"Goal {goal} task {T1}: the builder run refused: agent ", got[0])
        self.assertIn(", platform ", got[0])
        self.assertIn("cause: agent_exit_2, exit code 2 (" + refusalnote.WHY_WORDS["unknown_exit_2"] + "), exit cause: unknown_exit_2, last line: Agent stopped by the guard", got[0])  # G-0574: the fixed cause word comes before the last line; Q-1879: no list of guesses
        self.assertNotIn("a budget or guard stop, a lost broker", got[0])
        self.assertNotIn(SECRET, got[0])
        self.assertEqual(self.lines("repeat cause"), [])

    def test_the_same_cause_twice_is_said_once(self):
        goal = self.failed_task()
        del self.out[:]
        for _ in range(3):
            self.fix(goal, refused())
        self.assertEqual(len(self.lines("run refused: agent ")), 3, self.out)
        rep = self.lines("repeat cause")
        self.assertEqual(rep, [f"Fix tries of task {T1} repeat cause agent_exit_2: the same refusal each time"])

    def test_a_different_cause_is_no_repeat(self):
        goal = self.failed_task()
        del self.out[:]
        self.fix(goal, refused())
        self.fix(goal, [{"steps": [{"exit": 1}], "spend": 1}])
        self.assertEqual(self.lines("repeat cause"), [])


if __name__ == "__main__":
    unittest.main()
