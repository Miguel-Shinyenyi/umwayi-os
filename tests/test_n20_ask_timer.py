"""N20 (Q-1625, Q-1437, Q-1623, Q-1492): real goal state, scratch roots, no network, no helper.
A1 an ask that ends on deadline_passed files exactly one open question for the owner and never an approval;
A2 a second pass over the same ended ask files no second question;
C1 the hook's own deny text, which the OpenCode plugin throws to the model, is scrubbed (umwayi.scribe.scrub_message) in `umwayi check --json`."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.goal.goalsupport import GoalCase
from umwayi import goalstate as gs, openq, taskqueue

REPO = Path(__file__).resolve().parents[1]
H = 3600


class AskEnds(GoalCase):
    def needs_owner_task(self):
        goal = self.approved(wait_hours=24)
        self.move(goal, "T-01", "needs owner", "unclear")
        return goal

    def ended(self):
        goal = self.needs_owner_task()
        self.clock.advance(24 * H)
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock()), [(goal, "T-01")])
        return goal

    def owner_rows(self):
        return [r for r in taskqueue.list_rows(self.root) if r.status == "open" and r.recommendation.startswith("owner-file-change")]

    def test_a1_an_ask_that_ends_files_one_question_and_approves_nothing(self):
        before = (self.root / "rules.yaml").read_bytes() if (self.root / "rules.yaml").exists() else b""
        goal = self.ended()
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "unanswered"))
        self.assertEqual(len(self.owner_rows()), 1)
        self.assertIn("Keep the denial", self.owner_rows()[0].recommendation)
        self.assertEqual(openq.approved_files(self.root), (), "no approval row")
        self.assertEqual([r.answer for r in taskqueue.list_rows(self.root) if "T-01" in r.title and r.status == "closed"], ["No: timed out"])
        after = (self.root / "rules.yaml").read_bytes() if (self.root / "rules.yaml").exists() else b""
        self.assertEqual(before, after, "an owner file is never written")

    def test_a2_a_second_pass_files_no_second_question(self):
        self.ended()
        self.assertEqual(gs.deny_expired(self.root, when=self.when, now=self.clock() + 99999), [])
        self.assertEqual(openq.file_ask_ended(self.root, "G-0001", "T-01", "deadline_passed", "2026-11-07").id, self.owner_rows()[0].id)
        self.assertEqual(len(self.owner_rows()), 1)
        self.assertEqual(openq.approved_files(self.root), ())


class HookTextScrub(unittest.TestCase):
    def test_c1_the_reason_the_plugin_throws_is_scrubbed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "rules.yaml").write_text(
                "rules:\n  - id: no-read\n    title: t\n"
                "    text: Not allowed, see /Users/someone/private/notes.txt and the key sk-abcdefghijklmnopqrstuvwxyz1234. Use the read tool.\n"
                "    verdict: no\n    matchers:\n      type: tool_read\n", encoding="utf-8")
            r = subprocess.run([sys.executable, "-m", "umwayi", "--root", str(root), "check", '{"type": "tool_read"}', "--json", "--no-log"],
                               capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(REPO)), cwd=str(REPO))
            data = json.loads(r.stdout)
        self.assertEqual(data["answer"], "No")
        self.assertNotIn("/Users/someone", data["reason"])
        self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz1234", data["reason"])
        self.assertIn("Use the read tool.", data["reason"], "the allowed form text stays")


if __name__ == "__main__":
    unittest.main()
