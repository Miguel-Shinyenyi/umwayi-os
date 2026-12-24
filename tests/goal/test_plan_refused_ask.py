"""G-0095: a plan refused as `builder` names the action type and the command word of the last Ask me first of the guide
run, in the refusal line of `goal start` and in the goal record (goal.json and the `plan refused` entry).

The fake guide asks the real Kiro hook, which asks the real `umwayi check` in the root, and then exits with a failure.
"""

import unittest

from tests.goal import cmdsupport as cs
from tests.goal.test_blocked import DELETE, RULES, SECRET, SHELL, UNMATCHED
from umwayi import goalstate as gs
from umwayi import logbook, refusalnote

ASK = {"type": "tool_execute_bash", "command": "curl"}
WORDS = ("builder: last Ask me first: action type tool_execute_bash, command word curl, exit code 2, "
         "0 requests")


def line(goal, words):
    return f"No: the plan of goal {goal} was refused ({words}). The goal stays without packets; start a new goal."


def second_line(goal, word, exit_code=None):
    """The second stderr line of a refused plan (G-0558, Q-1256): `Refused plan of goal G: agent X, platform P, cause: ...`, composed here from the
    agent and platform of the test with `refusalnote.describe`, so the tests compare the WHOLE list again (G-0567, Q-1264: a slice of the first
    line only hid a changed or a missing second line)."""
    return f"Refused plan of goal {goal}: " + refusalnote.describe("claude-guide", "claude-code", word, exit_code)


class PlanRefusedAskTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        (self.root / "rules.yaml").write_text(RULES, encoding="utf-8")

    def refused_start(self, *steps):
        del self.err[:]
        code = self.call("start", cs.GOAL_TEXT, "claude-guide", 20,
                         scripts=[{"steps": [*steps, {"exit": 2}], "spend": 5}])
        self.assertEqual(code, 2, self.err)
        return gs.list_goals(self.root)[-1]

    def entry(self, goal):
        return [e for e in logbook.read_checked(self.root)
                if e.source == gs.SOURCE and e.added.startswith(f"Goal {goal} plan refused")][-1]

    def records(self, goal):
        """The text of every record of the root and every line the owner was shown."""
        parts = [(self.root / "LOGBOOK.md").read_text(encoding="utf-8")]
        if (self.root / "queue.md").exists():
            parts.append((self.root / "queue.md").read_text(encoding="utf-8"))
        parts += [p.read_text(encoding="utf-8") for p in gs.goal_dir(self.root, goal).iterdir() if p.is_file()]
        return "\n".join(parts + self.out + self.err)

    def test_the_refusal_line_and_the_goal_record_name_the_last_ask(self):
        goal = self.refused_start({"hook": UNMATCHED}, {"hook": SHELL})
        self.assertEqual(self.err, [line(goal, WORDS), second_line(goal, "builder", 2)])
        g = gs.read_goal(self.root, goal)
        self.assertEqual((g["refused"], g[gs.REFUSED_ASK_KEY]), ("builder", ASK))
        self.assertIn("Last Ask me first of the guide run: action type tool_execute_bash, command word curl.",
                      self.entry(goal).checked)
        self.assertEqual(gs.view(self.root)[goal].refused, "builder")  # the new sentence parses strictly
        del self.out[:]
        self.assertEqual(self.call("status", goal), 0)
        self.assertIn(f"  The plan was refused ({WORDS}).", self.out)

    def test_an_ask_that_is_not_a_shell_call_has_no_command_word(self):
        goal = self.refused_start({"hook": UNMATCHED})
        self.assertEqual(self.err, [line(goal, "builder: last Ask me first: action type tool_other, "
                                                 "exit code 2, 0 requests"), second_line(goal, "builder", 2)])
        self.assertEqual(gs.read_goal(self.root, goal)[gs.REFUSED_ASK_KEY], {"type": "tool_other"})

    def test_with_no_ask_in_this_run_the_line_is_as_before_even_after_an_older_ask(self):
        older = self.refused_start({"hook": SHELL})
        self.assertIn(gs.REFUSED_ASK_KEY, gs.read_goal(self.root, older))
        for steps in ((), ({"hook": DELETE},)):  # no block at all, and a No only
            with self.subTest(steps=steps):
                goal = self.refused_start(*steps)
                self.assertEqual(self.err, [line(goal, "builder: exit code 2, 0 requests"), second_line(goal, "builder", 2)])
                self.assertNotIn(gs.REFUSED_ASK_KEY, gs.read_goal(self.root, goal))
                self.assertNotIn("Last Ask me first", self.entry(goal).checked)

    def test_a_later_no_does_not_replace_the_ask_and_only_the_first_word_is_kept(self):
        goal = self.refused_start({"hook": SHELL}, {"hook": DELETE})
        self.assertEqual(self.err, [line(goal, WORDS), second_line(goal, "builder", 2)])
        self.assertEqual(gs.read_goal(self.root, goal)[gs.REFUSED_ASK_KEY], ASK)
        text = self.records(goal)
        for rest in (SECRET, "example.invalid", "token="):
            self.assertNotIn(rest, text)

    def test_a_goal_record_with_other_words_does_not_read(self):
        good = {"type": "tool_bash", "command": "git"}
        self.assertEqual(gs._check_refused_ask(good), good)
        for bad in (dict(good, command="git push"), dict(good, type="tool_curl"), dict(good, rule="r"),
                    {"type": "tool_read", "command": "git"}):
            with self.subTest(bad=bad), self.assertRaises(gs.GoalError):
                gs._check_refused_ask(bad)


if __name__ == "__main__":
    unittest.main()
