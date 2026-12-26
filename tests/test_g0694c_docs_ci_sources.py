"""G-0694c (e2e35 S1-14, S2-12, S3-18, S1-04, S3-10, S1-05). Fakes only: no network, no subprocess, no helper.

A docs only pull request is never rejected `tests_missing`, a judge reading a pull request while its checks run never gives `tests_fail`,
the builder prompt says where the `Sources:` line goes (the check reads only the last lines), and the short repair prompt of a judge keeps
the `Sources:` instruction."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import judgelog, shadow
from umwayi import goalrun, panel, research

DOCS = ["docs/research-g0694c.md", "docs/panel.md"]
CODE = ["umwayi/panel.py", "docs/panel.md"]


def reject(code):
    def run(root, agent, prompt):
        run.prompts.append(prompt)
        nonce = prompt.rsplit("Nonce: ", 1)[1].strip()
        return f'{panel.TAG} {nonce} {{"verdict": "reject", "codes": ["{code}"], "line": "no test"}}'
    run.prompts = []
    return run


def one_judge():
    return panel.Roles("b", ("j1", "j2"))


class DocsOnly(unittest.TestCase):
    def test_docs_only_paths(self):
        self.assertTrue(shadow.docs_only(DOCS + ["README.md"]))
        self.assertFalse(shadow.docs_only(CODE))
        self.assertFalse(shadow.docs_only([]))
        self.assertFalse(shadow.docs_only(None))

    def test_both_judges_reject_tests_missing_on_a_docs_change_counts_as_unclear(self):
        run = reject("tests_missing")
        first, second, _n = shadow.vote(None, 571, one_judge(), run, diff="+docs", diff_paths=DOCS, plan_files=None)
        for v in (first, second):
            self.assertNotIn("tests_missing", v.codes)
            self.assertIn("unclear", v.codes)
        self.assertTrue(all(shadow.DOCS_NOTE in p for p in run.prompts))

    def test_a_code_change_keeps_tests_missing_and_has_no_docs_note(self):
        run = reject("tests_missing")
        first, _second, _n = shadow.vote(None, 571, one_judge(), run, diff="+code", diff_paths=CODE, plan_files=None)
        self.assertIn("tests_missing", first.codes)
        self.assertTrue(all(shadow.DOCS_NOTE not in p for p in run.prompts))


class CiPending(unittest.TestCase):
    def test_tests_fail_while_the_checks_run_counts_as_unclear(self):
        run = reject("tests_fail")
        first, _second, _n = shadow.vote(None, 571, one_judge(), run, diff="+x", diff_paths=CODE, plan_files=None, ci_pending=True)
        self.assertNotIn("tests_fail", first.codes)
        self.assertTrue(all(shadow.CI_PENDING_NOTE in p for p in run.prompts))

    def test_tests_fail_stands_when_the_checks_ended(self):
        run = reject("tests_fail")
        first, _second, _n = shadow.vote(None, 571, one_judge(), run, diff="+x", diff_paths=CODE, plan_files=None)
        self.assertIn("tests_fail", first.codes)

    def test_judge_early_reads_with_the_pending_note_and_a_docs_change_is_not_rejected_for_tests(self):
        run = reject("tests_missing")
        facts = {"head": "abc", "merged": False, "diff": "+docs text", "paths": DOCS}
        with tempfile.TemporaryDirectory() as d:
            lines = []
            with mock.patch.object(shadow, "judges_for", return_value=one_judge()):
                got = shadow.judge_early(d, 571, "b", ["b", "j1", "j2"], Path(d) / "votes.jsonl", run=run, gh=lambda r, n: facts,
                                         out=lines.append)
        self.assertEqual(got, panel.FIX)  # still a reject (unclear), but never the code tests_missing
        self.assertNotIn("tests_missing", "\n".join(lines))
        self.assertTrue(all(shadow.CI_PENDING_NOTE in p for p in run.prompts))


class SourcesLast(unittest.TestCase):
    def fake(self, root):
        class Fake:
            env = mock.Mock(when=lambda: "2026-12-26T00:00:00")
            research_topic = lambda self: "widget runner for goals"  # noqa: E731
        Fake.root = str(root)
        return Fake()

    def test_the_builder_prompt_says_the_sources_line_goes_last(self):
        with tempfile.TemporaryDirectory() as d:
            research.append(d, "widget runner for goals", "https://docs.example.org/widget", "a widget runner copies queues", "x", "2026-12-26")
            with mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "1"}):
                builder = goalrun._Run.with_research(self.fake(d), "Brief.\nNonce: abc\n", last=True)
                tester = goalrun._Run.with_research(self.fake(d), "Brief.\nNonce: abc\n")
        self.assertIn(goalrun.SOURCES_LAST_NOTE, builder)
        self.assertIn("R-0001", builder)
        self.assertNotIn(goalrun.SOURCES_LAST_NOTE, tester)
        self.assertTrue(builder.rstrip().endswith("Nonce: abc"))


class JudgeRepair(unittest.TestCase):
    def test_the_repair_prompt_names_the_research_ids_of_the_vote(self):
        full = "Vote.\nStored research (data). Add one line `Sources: R-0001, R-0003`:\nR-0001 (d, s): e\nR-0003 (d, s): e\nNonce: abc"
        text = judgelog.sources_reminder(full)
        self.assertIn("Sources: R-0001, R-0003", text)

    def test_no_research_in_the_vote_no_reminder(self):
        self.assertEqual(judgelog.sources_reminder("Vote.\nNonce: abc"), "")
        self.assertEqual(judgelog.sources_reminder(None), "")


if __name__ == "__main__":
    unittest.main()
