"""M0030: `goal merged` may carry an owner chat yes: who gave the authority (`--by`) and the owner's words (`--words`).

Both are kept in the state entry of the logbook and in the state event of the task. Without them nothing changes.
"""
from __future__ import annotations

import json
import os
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalstate as gs

WORDS = "Yes, merge it, I read the pull request."


class MergedChatYesTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)  # the driver sets UMWAYI_CLAIM=1, and a claim needs a remote
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("UMWAYI_CLAIM", None)

    def waiting(self):
        goal = self.g_approved()
        scripts = [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}]
        self.assertEqual(self.call("run", goal, scripts=scripts), 0, self.err)
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock(), fix_try=True)
        return goal

    def squash(self):
        rs.git(self.root, "merge", "-q", "--squash", f"umwayi/{gs.list_goals(self.root)[-1].lower()}-t-01")
        rs.git(self.root, "commit", "-q", "-m", "squash")
        return rs.git(self.root, "rev-parse", "HEAD")

    def merged(self, goal, sha, by=None, words=None):
        args = cs.ns(goal_command="merged", goal=goal, task="T-01", commit=sha, by=by, words=words)
        return gl.dispatch(self.ctx(), args)

    def state_events(self, goal):
        path = gs.events_path(self.root, goal, "T-01")
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        return [r for r in rows if "merged" == (r.get("data") or {}).get("to")]

    def unchanged(self, goal):
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "fix_cap"))
        self.assertEqual(self.state_events(goal), [])

    def test_the_logbook_and_the_event_hold_who_and_the_words(self):
        goal = self.waiting()
        self.assertEqual(self.merged(goal, self.squash(), "owner", WORDS), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "merged")
        lines = [e.added for e in self.entries() if e.source == gs.SOURCE and "needs owner to merged" in e.added]
        self.assertEqual(len(lines), 1)
        self.assertIn(f'chat yes by owner, words "{WORDS}"', lines[0])
        rec = gs.parse_entry([e for e in self.entries() if e.added == lines[0]][0])
        self.assertEqual((rec.fields["by"], rec.fields["words"]), ("owner", WORDS))
        (ev,) = self.state_events(goal)
        self.assertEqual((ev["data"]["by"], ev["data"]["words"]), ("owner", WORDS))

    def test_without_the_options_the_record_is_what_it_was(self):
        goal = self.waiting()
        self.assertEqual(self.call("merged", goal, "T-01", self.squash()), 0, self.err)
        lines = [e.added for e in self.entries() if e.source == gs.SOURCE and "needs owner to merged" in e.added]
        self.assertNotIn("chat yes", lines[0])
        (ev,) = self.state_events(goal)
        self.assertEqual(set(ev["data"]), {"from", "to", "reason", "recovered"})

    def test_words_that_do_not_fit_are_refused_and_nothing_changes(self):
        goal = self.waiting()
        sha = self.squash()
        for words in ("x" * 201, "", "two\nlines", "tab\there", "bell\x07", "nul\x00"):
            with self.subTest(words=words):
                self.assertEqual(self.merged(goal, sha, "owner", words), 64)
                self.unchanged(goal)
        self.assertEqual(self.merged(goal, sha, "owner", "x" * 200), 0, self.err)

    def test_by_takes_only_a_fixed_word(self):
        goal = self.waiting()
        sha = self.squash()
        for by in ("someone", "Owner", "owner ", "", "o" * 300):
            with self.subTest(by=by):
                self.assertEqual(self.merged(goal, sha, by, WORDS), 64)
                self.unchanged(goal)

    def test_one_without_the_other_is_refused(self):
        goal = self.waiting()
        sha = self.squash()
        self.assertEqual(self.merged(goal, sha, "owner", None), 64)
        self.assertEqual(self.merged(goal, sha, None, WORDS), 64)
        self.unchanged(goal)


if __name__ == "__main__":
    unittest.main()
