"""The logbook and the shadow report name each judge (G-0169-T-02): a vote entry keeps both agents with
verdict codes and the round, and the newest votes of the report keep each agent with verdict, codes and line."""
import tempfile
import unittest
from pathlib import Path

from deploy import shadow
from tests.test_panel import NAMES, SEED
from umwayi import panel


FIRST = panel.Verdict("accept", ("ok",), "looks good")
SECOND = panel.Verdict("reject", ("scope",), "outside files")


class VoteEntryTests(unittest.TestCase):
    def test_a_vote_entry_names_both_judges_with_verdict_codes_and_round(self):
        roles = panel.draw(SEED, NAMES, "k")
        entry = panel.vote_entry("2026-12-13", "pull request #7", roles, FIRST, SECOND, 2, panel.OWNER)
        text = entry.added
        for agent in roles.judges:
            self.assertIn(agent, text)
        self.assertIn("accept (ok)", text)
        self.assertIn("reject (scope)", text)
        self.assertIn("round 2", text)
        self.assertIn("result owner", text)

    def test_a_vote_entry_names_both_judges_on_round_one_and_on_a_missing_verdict(self):
        roles = panel.draw(SEED, NAMES, "k")
        entry = panel.vote_entry("2026-12-13", "pull request #7", roles, FIRST, None, 1, panel.OWNER)
        text = entry.added
        for agent in roles.judges:
            self.assertIn(agent, text)
        self.assertIn("accept (ok)", text)
        self.assertIn("none", text)
        self.assertIn("round 1", text)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / shadow.RESULTS

    def test_newest_votes_show_each_judge_agent_verdict_codes_line_and_round(self):
        roles = panel.draw(SEED, NAMES, "k")
        shadow.append_row(self.file, panel.shadow_row(7, "docs", "owner", False, roles=roles, first=FIRST,
                                                     second=SECOND, round_n=2))
        text = "\n".join(shadow.report(self.file))
        self.assertIn("Newest votes:", text)
        for agent in roles.judges:
            self.assertIn(agent, text)
        self.assertIn("accept (ok): looks good", text)
        self.assertIn("reject (scope): outside files", text)
        self.assertIn("round 2", text)

    def test_plan_and_answer_rows_keep_judges_so_the_report_names_them(self):
        roles = panel.draw(SEED, NAMES, "plan G-0001")
        shadow.append_row(self.file, panel.vote_row("plan", "G-0001", None, "owner", None, roles=roles, first=FIRST,
                                                   second=SECOND, round_n=1))
        text = "\n".join(shadow.report(self.file))
        for agent in roles.judges:
            self.assertIn(agent, text)
        self.assertIn("ok", text)
        self.assertIn("scope", text)
        self.assertIn("round 1", text)

    def test_a_row_from_before_votes_were_kept_still_reports_a_placeholder(self):
        shadow.append_row(self.file, panel.shadow_row(9, "docs", "merge", True))
        text = "\n".join(shadow.report(self.file))
        self.assertIn("[what each judge said was not kept]", text)

    def test_plan_vote_report_prints_reason_word_and_judge_lines(self):
        roles = panel.draw(SEED, NAMES, "plan G-0001")
        row = dict(panel.vote_row("plan", "G-0001", None, "owner", None, roles=roles, first=FIRST,
                                  second=SECOND, round_n=1), word="judges_split", seed=SEED)
        shadow.append_row(self.file, row)
        text = "\n".join(shadow.report(self.file))
        self.assertIn("judges_split", text)
        self.assertIn("looks good", text)
        self.assertIn("outside files", text)
        for agent in roles.judges:
            self.assertIn(agent, text)

    def test_row_without_reason_word_prints_without_error(self):
        roles = panel.draw(SEED, NAMES, "plan G-0002")
        shadow.append_row(self.file, panel.vote_row("plan", "G-0002", None, "owner", None, roles=roles, first=FIRST,
                                                    second=SECOND, round_n=1))
        text = "\n".join(shadow.report(self.file))
        self.assertIn("plan:G-0002", text)


if __name__ == "__main__":
    unittest.main()
