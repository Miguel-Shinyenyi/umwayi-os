"""Muse try 7, treeflag (2026-12-16): the --tree flag of the talk command.

`python3 -m deploy.maingoal ROOT --talk IDEA_FILE --panel A,B,C --tree`
starts the goal tree talk (`talk(..., tree=True)`); without the flag the
plain talk about main-goal.md runs unchanged. `--tree` is the only word
allowed after `--panel A,B,C`; any other extra word is the usage error
(exit 64). The tree talk still needs a terminal, and the no tree refusal
names the grow command. The owner idea rides whole in the prompt up to the
draft bound of 60,000 characters, far above an idea of 8,000.

Standard library, umwayi and deploy only. No helper runs here: every run
argument is a fake that records its calls.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from deploy import maingoal  # noqa: E402
from umwayi import goaltree, goaltalk  # noqa: E402

WHEN = "2026-12-16"
NAMES = ["a", "b", "c"]
GROW_COMMAND = "python3 -m deploy.maingoal grow --guide NAME --judges A,B"

IDEA = ("# Shop idea\n\nA small web shop with a front and a store base.\n\n"
        "## Where this ends\n\nThe front lists goods and the till counts them.\n")


def big_idea(size) -> str:
    """An idea of about `size` characters that is still in shape."""
    filler = "A row of the queue. " * ((size // 20) + 1)
    return ("# Shop idea\n\n" + filler[:size] + "\n\n## Where this ends\n\n"
            "The front lists goods and the till counts them.\n")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-treeflag-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "root"
        self.root.mkdir()
        self.draft = Path(tmp.name) / "idea.md"
        self.draft.write_text(IDEA, encoding="utf-8")
        self.out = []
        self.calls = []

    def fake_run(self, root, agent, prompt):
        self.calls.append((root, agent))
        return "no tagged line"


class FlagRoutingTests(Case):
    def routed_tree(self, argv):
        seen = {}

        def rec(root, draft, names, when, **kw):
            seen.update(kw)
            seen["names"] = names
            return True

        with mock.patch.object(maingoal, "talk", rec):
            code = maingoal.main(argv, out=self.out.append, run=self.fake_run,
                                 tty=lambda: True, today=WHEN)
        return code, seen

    def test_tree_flag_calls_talk_with_tree_true(self):
        code, seen = self.routed_tree(
            [str(self.root), "--talk", str(self.draft), "--panel", "a,b,c", "--tree"])
        self.assertEqual(code, 0)
        self.assertTrue(seen.get("tree"))
        self.assertEqual(seen.get("names"), NAMES)
        self.assertEqual(self.calls, [])  # the flag routes before any helper runs

    def test_no_flag_calls_talk_with_tree_false(self):
        code, seen = self.routed_tree(
            [str(self.root), "--talk", str(self.draft), "--panel", "a,b,c"])
        self.assertEqual(code, 0)
        self.assertFalse(seen.get("tree"))

    def test_an_unknown_extra_word_is_the_usage_error(self):
        code = maingoal.main(
            [str(self.root), "--talk", str(self.draft), "--panel", "a,b,c", "--bogus"],
            out=self.out.append, run=self.fake_run, tty=lambda: True, today=WHEN)
        self.assertEqual(code, 64)
        self.assertTrue(any("usage: python3 -m deploy.maingoal" in line for line in self.out))
        self.assertEqual(self.calls, [])

    def test_tree_plus_another_word_is_the_usage_error(self):
        code = maingoal.main(
            [str(self.root), "--talk", str(self.draft), "--panel", "a,b,c",
             "--tree", "--bogus"],
            out=self.out.append, run=self.fake_run, tty=lambda: True, today=WHEN)
        self.assertEqual(code, 64)
        self.assertEqual(self.calls, [])

    def test_the_usage_line_names_the_tree_flag(self):
        code = maingoal.main(
            [str(self.root), "--talk", str(self.draft), "--panel", "a,b,c", "--bogus"],
            out=self.out.append)
        self.assertEqual(code, 64)
        self.assertTrue(any("[--tree]" in line for line in self.out))


class TreeTerminalTests(Case):
    def test_tree_with_no_terminal_refuses_and_starts_no_helper(self):
        code = maingoal.main(
            [str(self.root), "--talk", str(self.draft), "--panel", "a,b,c", "--tree"],
            out=self.out.append, run=self.fake_run, tty=lambda: False, today=WHEN)
        self.assertEqual(code, 2)
        self.assertEqual(self.calls, [])
        self.assertTrue(any("terminal" in line for line in self.out))

    def test_no_tree_line_names_the_grow_command(self):
        code = maingoal.main(
            [str(self.root), "--talk", str(self.draft), "--panel", "a,b,c", "--tree"],
            out=self.out.append, run=self.fake_run, tty=lambda: True, today=WHEN)
        self.assertEqual(code, 2)
        self.assertEqual(self.calls, [])  # refused before any member is asked
        naming = [line for line in self.out if GROW_COMMAND in line]
        self.assertEqual(len(naming), 1, self.out)
        self.assertNotIn("\n", naming[0])  # the refusal is one line


class IdeaBoundTests(Case):
    def test_the_draft_bound_is_60000_characters(self):
        self.assertEqual(maingoal.MAX_FILE, 60_000)
        self.assertGreaterEqual(maingoal.MAX_FILE, 12_000)

    def test_an_idea_of_8000_characters_is_read_whole(self):
        idea = big_idea(8_000)
        self.assertGreaterEqual(len(idea), 8_000)
        path = self.draft.parent / "big-idea.md"
        path.write_text(idea, encoding="utf-8")
        self.assertEqual(maingoal._draft(path), idea)

    def test_an_idea_over_the_bound_is_refused(self):
        path = self.draft.parent / "huge-idea.md"
        path.write_text(big_idea(maingoal.MAX_FILE + 1), encoding="utf-8")
        with self.assertRaises(maingoal.MainGoalError):
            maingoal._draft(path)

    def test_an_8000_character_idea_rides_whole_in_the_prompt(self):
        idea = big_idea(8_000)
        tree = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                 ["src/"], WHEN)
        prompt = goaltalk.talk_prompt(idea, tree, None, [], "N1")
        self.assertIn(idea, prompt)


if __name__ == "__main__":
    unittest.main()
