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
LONG = " ".join(["ab"] * 67)[:200]  # 200 characters of short words: no word is key like


class MergedChatYesTests(cs.CmdCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ)  # the driver sets UMWAYI_CLAIM=1, and a claim needs a remote
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("UMWAYI_CLAIM", None)

    def waiting(self):
        goal = self.g_approved()
        # each goal of one test root builds umwayi/piece1.py again: new content each time, else a later build changes no
        # listed file and ends as already_done (G-M0110), which is right for the product and wrong for this fixture
        self.builds = getattr(self, "builds", 0) + 1
        files = {"umwayi/piece1.py": f"x = {self.builds}\n"}
        scripts = [{"steps": rs.builder_steps(goal, "T-01", files=files), "spend": 3}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}]
        self.assertEqual(self.call("run", goal, scripts=scripts), 0, self.err)
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock(), fix_try=True)
        return goal

    def squash(self):
        rs.git(self.root, "merge", "-q", "--squash", f"umwayi/{gs.list_goals(self.root)[-1].lower()}-t-01")
        rs.git(self.root, "commit", "-q", "-m", "squash")
        return rs.git(self.root, "rev-parse", "HEAD")

    def merged(self, goal, sha, by=None, words=None, ctx=None):
        args = cs.ns(goal_command="merged", goal=goal, task="T-01", commit=sha, by=by, words=words)
        return gl.dispatch(ctx or self.ctx(), args)

    def panel_ctx(self):
        """The panel path: no terminal, `panel_merged`, and the owner's Yes rule for it."""
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write("  - id: panel-merged\n    title: the panel may\n    text: Allowed.\n    verdict: yes\n    matchers:\n"
                    "      type: panel_merged\n")
        self.make_env([])
        return gl.Ctx(self.root, int(self.clock()), self.out.append, self.err.append, tty=lambda: False, gate=self.gate,
                      panel="panel_merged")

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
        self.assertIn(f'claimed by owner: "{WORDS}"', lines[0])
        rec = gs.parse_entry([e for e in self.entries() if e.added == lines[0]][0])
        self.assertEqual((rec.fields["by"], rec.fields["words"]), ("owner", WORDS))
        (ev,) = self.state_events(goal)
        self.assertEqual((ev["data"]["by"], ev["data"]["words"]), ("owner", WORDS))
        self.assertEqual(ev["data"]["claimed"], f'claimed by owner: "{WORDS}"')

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
        for words in (LONG + " ab", "", "two\nlines", "tab\there", "bell\x07", "nul\x00"):
            with self.subTest(words=words):
                self.assertEqual(self.merged(goal, sha, "owner", words), 64)
                self.unchanged(goal)
        self.assertEqual(self.merged(goal, sha, "owner", LONG), 0, self.err)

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

    def test_by_panel_is_refused_at_a_terminal_and_by_owner_on_the_panel_path(self):
        # G-0489 (guide G-0367 point 1): every goal pull request says Owner stop: yes and the task record does not keep that
        # line, so the claim is tied to the caller. The panel never claims to be the owner, and a terminal never claims to be the panel.
        goal = self.waiting()
        sha = self.squash()
        self.assertEqual(self.merged(goal, sha, "panel", WORDS), 2)  # at a terminal
        self.assertIn("--by panel is only for the panel path", " ".join(self.err))
        self.unchanged(goal)
        self.assertEqual(self.merged(goal, sha, "owner", WORDS, ctx=self.panel_ctx()), 2)  # on the panel path
        self.unchanged(goal)
        self.terminal = False  # no terminal and no panel path: refused before the claim
        self.assertEqual(self.merged(goal, sha, "panel", WORDS), 2)
        self.unchanged(goal)

    def test_by_panel_on_the_panel_path_is_kept_as_claimed(self):
        goal = self.waiting()
        sha = self.squash()
        self.assertEqual(self.merged(goal, sha, "panel", WORDS, ctx=self.panel_ctx()), 0, self.err)
        line = [e.added for e in self.entries() if e.source == gs.SOURCE and "needs owner to merged" in e.added][0]
        self.assertIn(f'claimed by panel: "{WORDS}"', line)
        (ev,) = self.state_events(goal)
        self.assertEqual(ev["data"]["claimed"], f'claimed by panel: "{WORDS}"')

    def test_an_old_logbook_line_is_still_read(self):
        entry = [e for e in (self.waiting_entries())][0]
        old = entry.added.replace(f', claimed by owner: "{WORDS}"', f', chat yes by owner, words "{WORDS}"')
        self.assertNotEqual(old, entry.added)
        rec = gs.parse_entry(type(entry)(**{**entry.__dict__, "added": old}) if hasattr(entry, "__dict__") else entry)
        self.assertEqual((rec.fields["by"], rec.fields["words"]), ("owner", WORDS))

    def waiting_entries(self):
        goal = self.waiting()
        self.assertEqual(self.merged(goal, self.squash(), "owner", WORDS), 0, self.err)
        return [e for e in self.entries() if e.source == gs.SOURCE and "needs owner to merged" in e.added]

    def test_a_key_typed_in_the_words_never_reaches_the_logbook_or_the_event(self):
        # G-0489 (guide G-0367 point 4): the same scrub as the judge reasons, before the write
        fakes = ("ghp_" + "A" * 36, "sk-FAKEFAKEFAKEFAKE1234", "Bearer FAKETOKEN12345", "password=hunter2FAKE")
        for i, fake in enumerate(fakes):
            with self.subTest(fake=fake):
                goal = self.waiting()
                sha = self.squash()
                self.assertEqual(self.merged(goal, sha, "owner", f"Yes, merge it. {fake} thanks"), 0, self.err)
                secret = fake.split("=")[-1] if "=" in fake else fake.split()[-1]
                log = (self.root / "LOGBOOK.md").read_text(encoding="utf-8")
                events = gs.events_path(self.root, goal, "T-01").read_text(encoding="utf-8")
                self.assertNotIn(secret, log)
                self.assertNotIn(secret, events)
                (ev,) = self.state_events(goal)
                self.assertIn("Yes, merge it.", ev["data"]["words"])
                self.assertIn("thanks", ev["data"]["words"])
                self.assertIn("scrubbed", " ".join(self.out))
                self.out.clear()
                os.environ.pop("UMWAYI_CLAIM", None)

    def test_clean_words_print_no_scrub_line_and_the_length_counts_after_the_scrub(self):
        goal = self.waiting()
        sha = self.squash()
        self.assertEqual(self.merged(goal, sha, "owner", WORDS), 0, self.err)
        self.assertNotIn("scrubbed", " ".join(self.out))
        goal = self.waiting()
        sha = self.squash()
        long = "ghp_" + "B" * 36 + " " + LONG[:180]  # 221 before the scrub, short enough after it
        self.assertEqual(self.merged(goal, sha, "owner", long), 0, self.err)
        self.assertEqual(self.merged(self.waiting(), sha, "owner", LONG + " ab"), 64)
        self.assertEqual(self.merged(self.waiting(), sha, "owner", "\n"), 64)


if __name__ == "__main__":
    unittest.main()
