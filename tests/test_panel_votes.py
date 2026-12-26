"""Shadow rows keep both judges (G-0169-T-01): split and plan rows name each agent with verdict codes, line and round."""
import tempfile
import unittest
from pathlib import Path

from deploy import shadow
from tests.test_panel import NAMES, SEED, fake_platforms, line
from umwayi import panel

OK = panel.Verdict("accept", ("ok",), "fine")
NO = panel.Verdict("reject", ("tests_missing",), "no test")


class SplitRowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / shadow.RESULTS
        self.asked = []
        self.said = []
        self.answers = {}
        self.facts = {"paths": ["tests/test_a.py"], "merged": False, "mergeable": True, "ci_green": True,
                      "diff": "+ one added line\n"}
        from unittest import mock
        p = mock.patch.object(shadow, "platforms_of", fake_platforms)
        p.start()
        self.addCleanup(p.stop)

    def run_judge(self, root, agent, prompt):
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        self.asked.append(agent)
        verdict = self.answers.get(agent, "accept")
        if isinstance(verdict, list):
            seen = len([a for a in self.asked if a == agent])
            verdict = verdict[min(seen - 1, len(verdict) - 1)]
        if verdict is None:
            return "I could not decide."
        codes = ["ok"] if verdict == "accept" else ["tests_missing"]
        return line(nonce, verdict, codes, "x")

    def judge(self, number=7, builder="claude-code"):
        return shadow.judge(self.tmp.name, number, builder, NAMES, self.file, SEED, run=self.run_judge,
                            gh=lambda root, n: self.facts, out=self.said.append, environ={},
                            post=lambda u, d, h: 200)

    def test_split_vote_row_names_both_judges_with_verdict_codes(self):
        self.answers = {"muse-code": ["reject"], "opencode": ["accept"]}
        row = self.judge()
        self.assertEqual(row["panel"], "owner")
        self.assertEqual(row["round"], 2)
        self.assertEqual(len(row["votes"]), 2)
        by_agent = {v["agent"]: v for v in row["votes"]}
        self.assertEqual(sorted(by_agent), ["muse-code", "opencode"])
        for agent, v in by_agent.items():
            self.assertIn(v["verdict"], ("accept", "reject"))
            self.assertTrue(v["codes"])
            self.assertIn("tests_missing" if v["verdict"] == "reject" else "ok", v["codes"])
            self.assertEqual(v["line"], "x")
        text = "\n".join(shadow.report(self.file))
        for agent in ("muse-code", "opencode"):
            self.assertIn(agent, text)
        self.assertIn("tests_missing", text)
        self.assertIn("ok", text)

    def test_shadow_row_keeps_line_and_round_for_both_judges(self):
        roles = panel.draw(SEED, NAMES, "k")
        first = panel.Verdict("accept", ("ok",), "looks good")
        second = panel.Verdict("reject", ("scope",), "outside files")
        row = panel.shadow_row(7, "docs", "owner", False, roles=roles, first=first, second=second, round_n=2)
        self.assertEqual(row["round"], 2)
        self.assertEqual(len(row["votes"]), 2)
        self.assertEqual([v["agent"] for v in row["votes"]], list(roles.judges))
        self.assertEqual((row["votes"][0]["verdict"], row["votes"][0]["codes"], row["votes"][0]["line"]),
                         ("accept", ["ok"], "looks good"))
        self.assertEqual((row["votes"][1]["verdict"], row["votes"][1]["codes"], row["votes"][1]["line"]),
                         ("reject", ["scope"], "outside files"))


class PlanRowTests(unittest.TestCase):
    def test_plan_vote_row_keeps_both_judges_with_round_and_codes(self):
        roles = panel.draw(SEED, NAMES, "plan G-0001")
        row = panel.vote_row("plan", "G-0001", None, "owner", None, roles=roles, first=OK, second=NO, round_n=2)
        self.assertEqual(row["round"], 2)
        self.assertEqual(len(row["votes"]), 2)
        by_agent = {v["agent"]: v for v in row["votes"]}
        self.assertEqual(sorted(by_agent), sorted(roles.judges))
        self.assertEqual(by_agent[roles.judges[0]]["codes"], ["ok"])
        self.assertEqual(by_agent[roles.judges[1]]["codes"], ["tests_missing"])
        self.assertEqual(by_agent[roles.judges[0]]["line"], "fine")
        self.assertIn("round", row)
        text = "; ".join(f"{v['agent']} {v['verdict']} ({', '.join(v['codes'])}): {v['line']}" for v in row["votes"])
        for agent in roles.judges:
            self.assertIn(agent, text)

    def test_settled_plan_row_keeps_votes_and_round(self):
        roles = panel.draw(SEED, NAMES, "plan G-0001")
        pending = panel.vote_row("plan", "G-0001", None, "owner", None, roles=roles, first=OK, second=NO, round_n=1)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        file = Path(tmp.name) / shadow.RESULTS
        shadow.append_row(file, pending)
        settled = panel.vote_row("plan", "G-0001", None, pending["panel"], True)
        for name in ("round", "votes", "judges", "builder", "same_helper"):
            if name in pending:
                settled[name] = pending[name]
        self.assertEqual(settled["round"], 1)
        self.assertEqual(len(settled["votes"]), 2)
        self.assertEqual([v["agent"] for v in settled["votes"]], list(roles.judges))


if __name__ == "__main__":
    unittest.main()
