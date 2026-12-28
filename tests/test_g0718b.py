"""G-0718b: the guide's G-0411 review notes and the e2e44 judge and halt gaps. Fixtures only: no Modal run, no helper CLI.

Q-1743 a short secret in a plain named file (`db=abc`) is dropped from the granted text; Q-1769 the Nearby line ends `in S s`;
E44-34 a recheck that cannot differ stops with one line; E44-36 the halt line of a task `failed (empty)` names what was empty."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import judgecache, panelstep
from tests.test_g0640_panel_waste import Base
from umwayi import giveup, goalloop, needsyou, scribe, siblings


class ShortSecretGap(unittest.TestCase):
    """Q-1743: the grant goes into a prompt, so an assignment line with a value that is no path and no number is dropped."""

    def grant(self, text):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "notes.txt").write_text(text, encoding="utf-8")
            return giveup.read_grant(d, "notes.txt").splitlines()

    def test_assignment_lines_with_a_word_value_are_dropped(self):
        for line in ("db=abc", "password=x", "token: y", "API_KEY=abc", "key = v", "export DB=abc", "db_pass: 'abc'"):
            self.assertEqual(self.grant(f"before\n{line}\nafter\n"), ["before", "after"], line)

    def test_path_and_number_values_and_plain_text_stay(self):
        keep = ["the plain line", "src=umwayi/giveup.py", "log: logs/run.txt", "port=8080", "ratio: 0.5", "mode = ./bin/x", "empty=", "see the notes"]
        self.assertEqual(self.grant("\n".join(keep) + "\n"), keep)


class NearbySeconds(unittest.TestCase):
    def test_the_line_ends_with_the_seconds_the_batches_took(self):
        self.assertEqual(siblings.line(21, 12, 1, 187.4), "Nearby tests: pinned 21, ran 12, left out 9, batches 1 in 187 s")
        self.assertEqual(siblings.line(21, 12, 1), "Nearby tests: pinned 21, ran 12, left out 9, batches 1")


class RecheckThatCannotDiffer(Base):
    def run_judge(self, root, agent, prompt):
        if agent == "a" and getattr(self, "silent", False):
            return ""
        return super().run_judge(root, agent, prompt)

    def test_a_recheck_whose_only_ask_was_silent_stops_at_once_with_one_line(self):
        self.answers = {"a": ("reject", ("scope",)), "b": ("accept", ("ok",))}
        self.vote()
        self.silent = True
        bumps, out = iter(range(1, 10)), []
        first, second = self.vote()[:2]
        roles = SimpleNamespace(judges=("a", "b"))
        with mock.patch.object(needsyou, "enabled", lambda e: True), mock.patch.object(needsyou, "split_bump", lambda r, g, t: next(bumps)), \
                mock.patch("deploy.autocount.allowed", lambda *a, **k: True), mock.patch("deploy.autocount.count_one", lambda *a, **k: None):
            res = panelstep._split_rechecks(self.root, "G-M0134", "T-01", "builder", ["a", "b"], roles, first, second, 1, "owner", out.append,
                                            lambda r, note="": self.vote(note=note)[:3], None, True)
        rechecks = [x for x in out if " split (reason" in x]
        self.assertEqual(len(rechecks), 1, rechecks)  # old code: it asked again until the cap of asks on one input
        self.assertTrue(any("cannot differ: same prompt, same judges, no new facts" in x for x in out), out)
        self.assertEqual(res[4], "owner")


class EmptyHaltLine(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.ctx = SimpleNamespace(root=self._d.name)

    def keep(self, cause):
        scribe.note_failed_try(self.ctx.root, "G-M0143-T-01", {"try": 0, "cause": cause})

    def test_the_cause_of_each_empty_is_named(self):
        task = {"id": "T-01", "state": "failed", "reason": "empty"}
        self.keep("nothing_built")
        self.assertIn("a file the task has to make is not there", goalloop.empty_cause(self.ctx, "G-M0143", task))
        self.keep("already_done")
        self.assertIn("every file it lists was already there", goalloop.empty_cause(self.ctx, "G-M0143", task))

    def test_an_unknown_cause_still_says_more_than_the_word_empty(self):
        got = goalloop.empty_cause(self.ctx, "G-M0143", {"id": "T-01", "state": "failed", "reason": "empty"})
        self.assertIn("no output, no change or no file", got)

    def test_another_reason_adds_nothing(self):
        self.assertEqual(goalloop.empty_cause(self.ctx, "G-M0143", {"id": "T-01", "state": "failed", "reason": "scope"}), "")


if __name__ == "__main__":
    unittest.main()
