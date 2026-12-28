"""The guide's check answer: the prompt states the 5 to 300 character limit of the reason, and an answer that cannot be read
leaves the parser's fixed word in the logbook (G-0013 and G-0014 ended as needs owner, cause result_unparsed, and nobody could
tell why). Never the answer's text."""

import unittest

from tests.goal import runsupport as rs
from tests.goal.test_guide_why import CHECKS, GuideCase, plan_with_checks
from tests.goal import cmdsupport as cs
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi import logbook

LONG = "L" * 400


class PromptLimitTests(unittest.TestCase):
    def test_the_check_prompt_states_the_reason_limit(self):
        packet = gp.Packet("T-01", "Do the numbered piece of work now.", (), ("Check one can be answered.",), {}, 30,
                           "sonnet", "high", ("umwayi/piece1.py",), 10)
        text = gr.check_prompt(packet, "umwayi/g-0001-t-01", "a" * 40, 1, ((1, "pass", "Looked at it."),), "0123456789abcdef")
        self.assertIn(f"{gp.EVIDENCE_MIN} to {gp.EVIDENCE_MAX} characters", text)


class UnparsedFactTests(unittest.TestCase):
    def test_each_parser_word_gives_one_fact(self):
        for role in ("tester", "check"):
            for word in gp.RESULT_WORDS:
                self.assertEqual(gr.unparsed_facts(role, word), [("unparsed", {"role": role, "word": word})])
                gs._checked(gr.unparsed_facts(role, word))  # the logbook template accepts it

    def test_any_other_word_or_role_gives_none(self):
        for role, word in (("builder", "shape"), ("check", ""), ("check", "SECRET text"), ("tester", None)):
            self.assertEqual(gr.unparsed_facts(role, word), [])


class LongReasonTests(GuideCase):
    def run_long(self):
        start = self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [plan_with_checks(CHECKS)], "spend": 5}])
        self.assertEqual(start, 0, self.err)
        goal = gs.list_goals(self.root)[-1]
        self.assertEqual(self.g_approve(goal), 0, self.err)
        steps = [{"result": "UMWAYI-CHECK", "body": {"verdict": "accept", "reason": LONG}}]
        got = self.call("run", goal, scripts=[{"steps": rs.builder_steps("G-0001", "T-01"), "spend": 3},
                                              {"steps": rs.tester_steps(("pass",) * CHECKS), "spend": 2},
                                              {"steps": steps, "spend": 1},
                                              {"steps": steps, "spend": 1}])  # Q-1833: the guide is asked once more, and answers the same
        self.assertEqual(got, 3, self.err)
        return goal

    def test_a_reason_over_300_characters_is_unparsed_and_the_logbook_says_shape(self):
        goal = self.run_long()
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        texts = [e.checked for e in logbook.read_checked(self.root)]
        self.assertTrue(any("Unparsed answer of the check: shape." in t for t in texts), texts[-3:])
        self.assertTrue(any("Cause: result_unparsed." in t for t in texts))
        self.assertFalse(any(LONG in t for t in texts))


if __name__ == "__main__":
    unittest.main()
