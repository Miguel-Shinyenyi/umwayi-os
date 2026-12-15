"""G-0219-T-03: a skipped required check is not green.

The design note `docs/merge-ready-design.md` must say so in plain words, and the two code paths that give a green verdict
(`tools.pr_green.verdict` and `deploy.shadow.checks_green`) must agree with it.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from deploy import shadow
from tools import pr_green

DOC = (Path(__file__).resolve().parent.parent / "docs" / "merge-ready-design.md").read_text(encoding="utf-8")
SHA = "b" * 40


def run(name: str, conclusion: str, run_id: int) -> dict:
    return {"id": run_id, "name": name, "status": "completed", "conclusion": conclusion, "head_sha": SHA}


class DesignNoteTests(unittest.TestCase):
    def rule_one_row(self) -> str:
        rows = [line for line in DOC.splitlines() if line.startswith("| 1 | the `result` check is green")]
        self.assertEqual(1, len(rows))
        return rows[0]

    def test_rule_one_says_skipped_is_not_success(self):
        self.assertIn("skipped is not success", self.rule_one_row())

    def test_rule_one_exit_two_names_skipped(self):
        exit_cell = self.rule_one_row().split("|")[5]
        self.assertRegex(exit_cell, r"2 [^;]*skipped")

    def test_the_note_states_the_verdict_in_one_sentence(self):
        self.assertIn("**A skipped check is not green.**", DOC)

    def test_the_note_says_only_the_newest_run_counts(self):
        self.assertRegex(DOC, r"only the newest run[^.]*counts")

    def test_the_test_table_lists_the_skipped_cases(self):
        for name in ("test_a_skipped_result_is_2", "test_only_the_newest_result_run_counts"):
            self.assertRegex(DOC, re.escape(name))


class CodeAgreesWithNoteTests(unittest.TestCase):
    def test_a_skipped_result_is_not_green_in_pr_green(self):
        green, _ = pr_green.verdict(SHA, [run("plan", "success", 1), run("result", "skipped", 2)])
        self.assertFalse(green)

    def test_a_neutral_result_is_not_green_in_pr_green(self):
        green, _ = pr_green.verdict(SHA, [run("result", "neutral", 2)])
        self.assertFalse(green)

    def test_a_later_skip_replaces_an_earlier_success(self):
        green, _ = pr_green.verdict(SHA, [run("result", "success", 1), run("result", "skipped", 2)])
        self.assertFalse(green)

    def test_a_later_success_replaces_an_earlier_skip(self):
        green, _ = pr_green.verdict(SHA, [run("result", "skipped", 1), run("result", "success", 2)])
        self.assertTrue(green)

    def test_a_skipped_result_is_not_green_in_the_panel(self):
        job = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SKIPPED"}
        self.assertFalse(shadow.checks_green([job]))


if __name__ == "__main__":
    unittest.main()
