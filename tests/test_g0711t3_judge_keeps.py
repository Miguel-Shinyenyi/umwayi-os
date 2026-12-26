"""G-0711c T3 (E38-24, e2e38 14:29 to 14:31: u-opencode answered Q-0993 four times, accept, reject, accept, accept): inside one vote a judge keeps
its first valid verdict. Round 2 asks only a judge with none."""
import re
import tempfile
import unittest
from unittest import mock

from deploy import panelstep
from umwayi import panel

NONCE = "abcdef0123456789"


def vote(answers, events):
    def run(r, agent, prompt):
        events.append(agent)
        n = re.search(r"Nonce: ([0-9a-f]+)", prompt).group(1)
        word, codes = answers[agent].pop(0)
        return f'{panel.TAG} {n} {{"verdict": "{word}", "codes": {codes}, "line": "x"}}'
    roles = panel.Roles("x", ("a", "b"))
    with tempfile.TemporaryDirectory() as d, mock.patch("umwayi.datarule.reads_user_text", lambda r, a: True):
        return panelstep._vote_text(d, "queue decision Q-9", "Accept?", roles, run, nonce=lambda: NONCE, data="same plan", out=lambda line: None)


class FirstValidVerdictStands(unittest.TestCase):
    def test_a_judge_that_rejected_is_not_asked_again_to_flip_to_accept(self):
        events = []
        first, second, rounds = vote({"a": [("accept", '["ok"]')], "b": [("reject", '["unsafe"]'), ("accept", '["ok"]')]}, events)
        self.assertEqual(events, ["a", "b"], events)  # one ask each
        self.assertEqual((first.verdict, second.verdict, rounds), ("accept", "reject", 2))
        self.assertEqual(panel.decide(first, second, rounds)[0], panel.OWNER)  # the split goes to the tie break, not to a third answer

    def test_a_judge_with_no_valid_verdict_is_asked_again(self):
        events = []
        first, second, rounds = vote({"a": [("accept", '["ok"]')], "b": [("reject", '["unclear"]'), ("reject", '["unsafe"]')]}, events)
        self.assertEqual(events, ["a", "b", "b"], events)
        self.assertEqual(second.codes, ("unsafe",))


if __name__ == "__main__":
    unittest.main()
