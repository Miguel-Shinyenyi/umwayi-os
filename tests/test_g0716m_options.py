"""G-0716m (owner order 2026-12-27): options before cannot. Real functions, scratch roots, a fake builder, no network, no helper.
A the options principle in every prompt block; B a cannot report needs Tried and Need, one re-ask; E the self_limit gap cause and the planted
case (a forbidden folder with one needed file); C a restriction carries an exit path; D the panel answers a NEED narrowest first."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from tests.test_g0689b_partials import TODAY, Stop, fake_run
from umwayi import diligence, gapfeed, giveup, goalbrief, goalrun, needsyou, orient, taskqueue

GOOD = "I cannot read src/F/x.\nTried: git show main:src/F/x; read the file in the worktree\nNeed: a read of the one file src/F/x for this run"


class Scratch(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="g716m"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "main-goal.md").write_text("# Goal\n\n## Current module\n`Shadow mode`\n", encoding="utf-8")
        (self.root / "rules.yaml").write_text("rules: []\n", encoding="utf-8")
        (self.root / "F").mkdir()
        (self.root / "F" / "x").write_text("the needed line\nkey = abcdefghijklmnopqrstuvwxyz0123456789ABCD\n", encoding="utf-8")


def runner(root, replies):
    """A fake run with the real check and a start_role_again that answers from `replies`."""
    fake, said, events = fake_run(root, today=TODAY)
    asked = []

    def again(role, prompt):
        asked.append(prompt)
        return NS(reader=NS(tail=replies.pop(0) if replies else []))

    fake.start_role_again = again
    fake.after_stop = fake.after_block = fake.after_exit = lambda *a, **k: None
    fake.builder_now = lambda: "agentx"
    fake.options_reask = lambda prompt: goalrun._Run.options_reask(fake, prompt)
    fake._options_gap = lambda *a, **k: goalrun._Run._options_gap(fake, *a, **k)
    return fake, said, asked


def check(fake, text):
    goalrun._Run.check_builder_options(fake, NS(reader=NS(tail=text.splitlines())))


class A_Principle(unittest.TestCase):
    def test_every_block_carries_the_options_words(self):
        for role in ("builder", "tester", "judge", "talk"):
            text = diligence.block(role)
            self.assertIn("NEED:", text, role)
            self.assertIn("Tried:", text, role)
        self.assertIn("NEED:", diligence.block("guide"))

    def test_lengths_are_pinned(self):
        self.assertEqual((diligence.MAX_CHARS, diligence.JUDGE_MAX_CHARS), (1500, 900))
        for role in ("builder", "tester", "guide", "talk"):
            self.assertLess(len(diligence.block(role)), diligence.MAX_CHARS)
        self.assertLess(len(diligence.JUDGE_BLOCK), diligence.JUDGE_MAX_CHARS)

    def test_the_orientation_header_carries_it(self):
        text = "\n".join(orient._header("/tmp/none", "agentx", "m", {}))
        self.assertIn("NEED: read PATH", text)

    def test_the_task_card_carries_the_exit(self):
        for role in ("builder", "tester"):
            self.assertIn("NEED: read PATH", "\n".join(goalrun.task_card(role, (), "", [])))
        self.assertIn("Tried: OPTION", goalrun.tester_prompt(NS(goal="g", context=[], checks=["c"], files=["f"]), "b", "t" * 12, "n"))


class B_Cannot(Scratch):
    def test_pure_check(self):
        self.assertEqual(giveup.check("all done, tests pass"), (True, ""))
        self.assertFalse(giveup.check("I cannot verify rules.yaml")[0])
        self.assertTrue(giveup.check(GOOD)[0])
        self.assertFalse(giveup.check("cannot do it\nTried: one thing only that I did\nNeed: a read of one file for this run")[0])
        self.assertTrue(giveup.check("cannot do it\nTried: none exists because the file is gone\nNeed: a read of one file for this run")[0])

    def test_a_cannot_report_is_asked_once_more_and_a_good_answer_is_noted(self):
        fake, said, asked = runner(self.root, [GOOD.splitlines()])
        check(fake, "I cannot verify rules.yaml")
        self.assertEqual(len(asked), 1)
        self.assertIn("Tried:", asked[0])
        self.assertTrue(any("Tried and Need found" in str(x) for x in said))
        check(fake, "I cannot verify rules.yaml")  # once per try
        self.assertEqual(len(asked), 1)

    def test_a_report_with_the_lines_or_without_the_words_costs_no_call(self):
        fake, said, asked = runner(self.root, [])
        check(fake, "done, all checks pass")
        fake2, _s, asked2 = runner(self.root, [])
        check(fake2, GOOD)
        self.assertEqual(asked + asked2, [])

    def test_a_second_miss_is_a_note_and_a_gap_never_a_failed_try(self):
        fake, said, asked = runner(self.root, [["still cannot"]])
        check(fake, "I cannot verify rules.yaml")  # no Stop raised: the try is not failed
        self.assertTrue(any("self_limit_unshown" in str(x) for x in said))
        self.assertTrue(any("self_limit" in r.title for r in taskqueue.list_rows(self.root)))


class E_Gap(Scratch):
    def test_cause_tables(self):
        self.assertIn("self_limit", gapfeed.FIX)
        self.assertIn("self_limit", gapfeed.SHADOW_CAUSES)
        self.assertLessEqual(set(gapfeed.SHADOW_CAUSES), set(needsyou.SHADOW_ROUTED))

    def test_feed_in_shadow_mode_only(self):
        row = gapfeed.feed_self_limit(self.root, "G-0001", "T-01", TODAY, "a; b", "read F/x", True)
        self.assertIsNotNone(row)
        self.assertIsNone(gapfeed.feed_self_limit(self.root, "G-0001", "T-01", TODAY, "a; b", "read F/x", True))  # one row per task
        plain = Path(tempfile.mkdtemp(prefix="g716n"))
        self.addCleanup(shutil.rmtree, plain, True)
        self.assertIsNone(gapfeed.feed_self_limit(plain, "G-0001", "T-01", TODAY, "a", "b", True))

    def test_planted_forbidden_folder_one_needed_file_is_granted_narrowly(self):
        fake, said, asked = runner(self.root, [["done, checks pass"]])
        check(fake, "The folder F is never touch for me.\nNEED: read F/x")
        self.assertEqual(len(asked), 1)
        self.assertIn("one file, read only", asked[0])
        self.assertIn("the needed line", asked[0])
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", asked[0])  # a key shaped line is scrubbed
        self.assertTrue(any("panel granted read only for this run" in str(x) for x in said))
        self.assertTrue(any("self_limit" in r.title for r in taskqueue.list_rows(self.root)))

    def test_planted_secret_path_is_refused_and_filed(self):
        (self.root / ".env").write_text("A=1\n", encoding="utf-8")
        fake, said, asked = runner(self.root, [])
        check(fake, "NEED: read .env")
        self.assertEqual(asked, [])
        self.assertTrue(any("filed question" in str(x) for x in said))
        self.assertTrue(any(r.kind == "decision" and ".env" in r.title for r in taskqueue.list_rows(self.root)))

    def test_planted_rules_yaml_write_is_filed_never_granted(self):
        fake, said, asked = runner(self.root, [])
        check(fake, "NEED: write rules.yaml")
        self.assertEqual(asked, [])
        self.assertEqual((self.root / "rules.yaml").read_text(encoding="utf-8"), "rules: []\n")
        self.assertTrue(any("rules.yaml" in r.title for r in taskqueue.list_rows(self.root)))  # a Yes row of the owner decides it
        self.assertTrue(any("filed question" in str(x) for x in said))


class D_Ladder(Scratch):
    def test_each_rung(self):
        self.assertEqual(giveup.classify(self.root, ("read", "F/x")), "grant")
        for bad in ("../x", "/etc/passwd", "F/*", "F", "nope", ".git/config", "F/../F/x"):
            self.assertEqual(giveup.classify(self.root, ("read", bad)), "question", bad)
        self.assertEqual(giveup.classify(self.root, ("write", "rules.yaml")), "question")
        self.assertEqual(giveup.classify(self.root, ("other", "push to main")), "question")
        self.assertEqual(giveup.classify(self.root, ("other", "pay for a plan")), "question")
        self.assertEqual(giveup.classify(self.root, ("write", "docs/a.md")), "route")

    def test_a_route_when_an_agent_is_named_and_a_repeat_is_dropped(self):
        got = giveup.answer(self.root, "G-0001", "T-01", "agentx", ("write", "docs/a.md"), TODAY, route_to="reviewer")
        self.assertEqual(got[0], "route")
        self.assertEqual(giveup.answer(self.root, "G-0001", "T-01", "agentx", ("write", "docs/a.md"), TODAY, route_to="reviewer")[0], "dropped")

    def test_a_symlink_is_not_granted(self):
        os.symlink(self.root / "F" / "x", self.root / "F" / "link")
        self.assertEqual(giveup.classify(self.root, ("read", "F/link")), "question")


class C_Exit(Scratch):
    BRIEF = ("# End date\n2030-01-01\n# Must build\na thing\n# Judged on\nworks\n# Not allowed\nnetwork\n# Never touch\nF/\n")

    def test_a_brief_with_no_exit_still_parses_and_the_prompt_lines_carry_it(self):
        rec = goalbrief.parse_text(self.BRIEF)
        self.assertEqual(rec["never"], ("F/",))
        self.assertEqual(rec["ask_for"], goalbrief.DEFAULT_ASK_FOR)
        text = "\n".join(goalbrief.extra_lines(rec, "n1", "2029-12-01"))
        self.assertIn("NEED: read PATH", text)
        rec2 = goalbrief.parse_text(self.BRIEF + "# Ask for\nread one file; the guide answers\n")
        self.assertIn("the guide answers", "\n".join(goalbrief.extra_lines(rec2, "n1", "2029-12-01")))

    def test_brief_ok_refuses_a_restriction_with_no_exit(self):
        self.assertFalse(giveup.brief_ok("You must not touch the F folder.")[0])
        self.assertTrue(giveup.brief_ok("You must not touch the F folder. NEED: read PATH")[0])
        self.assertTrue(giveup.brief_ok("Do the work.")[0])
        self.assertIn("NEED:", giveup.ensure_exit("You must not touch the F folder."))
        self.assertEqual(giveup.ensure_exit("Do the work."), "Do the work.")


if __name__ == "__main__":
    unittest.main()
