"""G-0604: the `ruled` record of plan_word holds the task, the file and the rule; goalwhy redacts every line of the helper tail."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.goal.test_rules_refuse import Case
from umwayi import goalrun, goalstate as gs, goalwhy, refusalnote


class RuledRecordTests(Case):
    def test_plan_word_ruled_branch_keeps_task_file_and_rule(self):
        self.refuse("no-cc", "no-kiro", "no-oc")
        seen = []
        real = goalrun._PlanRun.note_refusal

        def spy(run, res, agent, platform, word):
            seen.append((word, getattr(run, "refused_ruled", None)))
            return real(run, res, agent, platform, word)

        with mock.patch.object(goalrun._PlanRun, "note_refusal", spy):
            self.assertEqual(self.start(), 2)
        self.assertEqual(seen, [(goalrun.RULED, {"task": 1, "file": "umwayi/piece1.py", "rule": "no-cc"})])
        goal = gs.list_goals(self.root)[-1]
        cause = refusalnote.cause_of(self.root, goal)
        self.assertIn("ruled: task 1, file umwayi/piece1.py, rule no-cc", cause)


class Fake:
    def __init__(self, root, reader):
        self.root, self.goal, self.task = root, "G-0001", "T-01"
        self._last_run = {"builder": (3, SimpleNamespace(code=0, reader=reader))}
        self.env = SimpleNamespace(when=lambda: "2026-12-24T00:00:00Z")
        self.said = []

    def builder_now(self):
        return "fakehelper"

    def say(self, text):
        self.said.append(text)

    def keep_why(self, lines):
        return goalrun._Run.keep_why(self, lines)


class Git:
    def status(self, root, path):
        return ["x"]


class TailRedactionTests(unittest.TestCase):
    SECRETS = ("sk-ant-api03-" + "A" * 27, "AKIAABCDEFGHIJKLMNOP", "Bearer abcdef1234567890XYZ", "dev.person@example.com")

    def test_every_line_of_forty_is_redacted_and_kept(self):
        lines = [f"row {i} {self.SECRETS[i % 4]} end" for i in range(40)]
        reader = SimpleNamespace(tail=lines[-8:], out=lines)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            gs.goal_dir(root, "G-0001", create=True)
            fake = Fake(root, reader)
            goalrun._Run.note_fast_no_commit(fake, Git(), root, root)
            text = goalwhy.path(root, "G-0001", "T-01").read_text()
        for secret in self.SECRETS:
            self.assertNotIn(secret, text)
        for frag in ("sk-ant-api03", "AKIAABCDEF", "abcdef1234567890", "example.com"):
            self.assertNotIn(frag, text)
        self.assertEqual(text.count("helper output: row "), 40)
        self.assertLessEqual(len(text.encode()), goalwhy.MAX_BYTES)


if __name__ == "__main__":
    unittest.main()
