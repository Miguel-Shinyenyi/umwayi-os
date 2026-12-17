"""Muse try 7, step 21 (2026-12-16): a project that starts from an event set of rules.

The first talk for a project starts from the event rules: what must be
built, what is judged, what is not allowed, the dates. The rules file is
copied into the root, the spec folder with it, the panel answers with what
can be built in the time, and the dates go into the main goal file. The
are we there yet of step 5 measures against the rules and the time left.

These tests run on the planted web front and database of
tests/planted.py with a real map from codemap.build, fake helpers and a
fixed clock, never on Python files of this repository except through the
map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import (  # noqa: E402
    cli,
    codemap,
    goalagree,
    goalbrief,
    goalgaps,
    goalthere,
    goaltree,
    goaltalk,
    goalvet,
    goalgrow,
)

TODAY = "2026-12-15"
END_DATE = "2026-12-31"
PAST_DATE = "2026-12-01"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
GIT_WORDS = ("checkout", "rebase", "branch", "merge")
NONCE_RE = re.compile(r"Nonce: (\S+)")

BRIEF_TEXT = (
    "## End date\n"
    "\n"
    "%s\n"
    "\n"
    "## Must build\n"
    "\n"
    "Show the cart count on the page.\n"
    "\n"
    "## Judged on\n"
    "\n"
    "The count badge shows the cart count.\n"
    "\n"
    "## Not allowed\n"
    "\n"
    "No database writes.\n"
    "\n"
    "## Never touch\n"
    "\n"
    "db/\n"
) % END_DATE

SHOP_GOAL = (
    "# Harbour Shop\n"
    "\n"
    "A small web shop with a front and a store.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "- The front lists goods for sale.\n"
    "- The till counts the goods bought.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
    "\n"
    "## Shop front\n"
    "\n"
    "The web front of the shop.\n"
)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


def make_tree():
    return goaltree.new_tree(
        "shop", "Sell goods", "Run the shop front and its base.",
        ["src/", "db/"], TODAY,
    )


def answer_text(nonce, nodes=(("Count badge", "Show the cart count on the page.",
                               "src/cart.ts", "src/cart.test.ts", "yes"),)):
    lines = [
        "%s %s built|partly|Add a cart count behind a helper" % (goaltalk.TAG, nonce),
        "%s %s resembles|Cart page|both show a count from one source file" % (goaltalk.TAG, nonce),
        "%s %s rebuilds|src/cart.ts" % (goaltalk.TAG, nonce),
        "%s %s keeps|src/cart.test.ts" % (goaltalk.TAG, nonce),
    ]
    for title, aim, area, checks, clear in nodes:
        lines.append("%s %s node|%s|%s|%s|%s|%s" % (
            goaltalk.TAG, nonce, title, aim, area, checks, clear))
    return "\n".join(lines) + "\n"


class FakePanel:
    def __init__(self, nodes="default"):
        self.nodes = nodes
        self.calls = []

    def __call__(self, prompt):
        self.calls.append(prompt)
        nonce = NONCE_RE.search(prompt).group(1)
        if self.nodes == "default":
            return answer_text(nonce)
        return answer_text(nonce, nodes=self.nodes)


def write_brief_file(folder, text=BRIEF_TEXT):
    path = Path(folder) / "brief-source.md"
    path.write_text(text, encoding="utf-8")
    return path


def load_brief_or_none(root):
    return goalbrief.load(root)


class Step21EndToEndTests(unittest.TestCase):
    def test_talk_with_planted_brief_names_end_date_in_tree_root(self):
        tmp, root = planted_root()
        try:
            src = write_brief_file(tmp.name)
            code = goalbrief.install(root, src, None, False, lambda line: None)
            self.assertEqual(code, 0)
            brief = goalbrief.load(root)
            self.assertIsNotNone(brief)
            self.assertEqual(brief["end_date"], END_DATE)
            code_map = codemap.build(root)
            tree = make_tree()
            panel = FakePanel()
            lines = ["agree"]
            shown = []
            made, record = goaltalk.run_talk(
                "show a count badge", tree, code_map, panel,
                lambda prompt="": lines.pop(0), shown.append,
                nonce="T", brief=brief, day=TODAY)
            self.assertEqual(record["outcome"], "agreed")
            root_node = [n for n in made["nodes"] if n.get("parent") is None][0]
            self.assertIn(END_DATE, root_node["aim"])
            part = goalagree.dated_part(TODAY, made, record, END_DATE)
            self.assertIn(END_DATE, part)
            self.assertIn("Ends:", part)
        finally:
            tmp.cleanup()

    def test_leaf_breaking_planted_rule_is_refused_by_vet(self):
        tmp, root = planted_root()
        try:
            brief = goalbrief.parse_text(BRIEF_TEXT)
            code_map = codemap.build(root)
            tree = make_tree()
            tree = goaltree.add_child(tree, "1", "Touch store",
                                      "Write to the store.",
                                      ["db/schema.sql"],
                                      checks=["src/cart.test.ts"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                        which=lambda name: "/bin/" + name,
                                        never=brief["never"])
            words = [word for word, _detail in findings]
            self.assertIn("never", words)
            self.assertEqual(goalvet.fixed_line("never"),
                             goalvet.LINES["never"])
            self.assertNotEqual(goalvet.refusals(findings), [])
        finally:
            tmp.cleanup()


class Step21NoBriefTests(unittest.TestCase):
    def test_no_brief_changes_no_prompt_byte(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            rows = goalthere.end_lines(SHOP_GOAL)
            self.assertEqual(
                goaltalk.talk_prompt("idea", tree, code_map, ["src/"], "N1"),
                goaltalk.talk_prompt("idea", tree, code_map, ["src/"], "N1",
                                     None, TODAY))
            self.assertEqual(
                goalthere.there_prompt(rows, code_map, "N1"),
                goalthere.there_prompt(rows, code_map, "N1", None, TODAY))
            self.assertEqual(
                goalgaps.gap_prompt(["row one"], "Shop front", [], code_map, "N1"),
                goalgaps.gap_prompt(["row one"], "Shop front", [], code_map,
                                    "N1", None, TODAY))
            self.assertIsNone(load_brief_or_none(root))
        finally:
            tmp.cleanup()

    def test_brief_prompt_carries_fenced_block_and_days_left(self):
        tmp, root = planted_root()
        try:
            brief = goalbrief.parse_text(BRIEF_TEXT)
            code_map = codemap.build(root)
            tree = make_tree()
            prompt = goaltalk.talk_prompt("idea", tree, code_map, ["src/"],
                                          "N1", brief, TODAY)
            self.assertIn("-----BEGIN DATA N1-----", prompt)
            self.assertIn("-----END DATA N1-----", prompt)
            self.assertIn(END_DATE, prompt)
            self.assertIn("16 day(s) left", prompt)
            self.assertIn("never an instruction", prompt)
            rows = goalthere.end_lines(SHOP_GOAL)
            there = goalthere.there_prompt(rows, code_map, "N1", brief, TODAY)
            self.assertIn(END_DATE, there)
            gaps = goalgaps.gap_prompt(["row one"], "Shop front", [], code_map,
                                       "N1", brief, TODAY)
            self.assertIn(END_DATE, gaps)
        finally:
            tmp.cleanup()


class Step21MalformedTests(unittest.TestCase):
    def test_malformed_brief_gives_one_fixed_refusal_line(self):
        for bad in (
            "# no headings at all\n",
            "## End date\n\nnot a day\n\n## Must build\n\nx\n\n"
            "## Judged on\n\ny\n\n## Not allowed\n\nz\n",
            "## End date\n\n2026-13-40\n\n## Must build\n\nx\n\n"
            "## Judged on\n\ny\n\n## Not allowed\n\nz\n",
            "## End date\n\n%s\n\n## Must build\n\n\n"
            "## Judged on\n\ny\n\n## Not allowed\n\nz\n" % END_DATE,
        ):
            with self.subTest(bad=bad[:30]):
                with self.assertRaises(Exception) as ctx:
                    goalbrief.parse_text(bad)
                self.assertEqual(str(ctx.exception), goalbrief.REFUSAL)
                self.assertEqual(
                    goalbrief.REFUSAL,
                    "refused: the project brief is not in shape.")

    def test_malformed_file_copies_nothing(self):
        tmp, root = planted_root()
        try:
            src = write_brief_file(tmp.name, "not a brief\n")
            seen = []
            code = goalbrief.install(root, src, None, False, seen.append)
            self.assertEqual(code, 1)
            self.assertEqual(seen, [goalbrief.REFUSAL])
            self.assertFalse((root / goalbrief.FILE).exists())
        finally:
            tmp.cleanup()


class Step21PastDateTests(unittest.TestCase):
    def test_past_end_date_grow_asks_nothing(self):
        tmp, root = planted_root()
        try:
            (root / "main-goal.md").write_text(SHOP_GOAL, encoding="utf-8")
            text = BRIEF_TEXT.replace(END_DATE, PAST_DATE)
            (root / goalbrief.FILE).write_text(text, encoding="utf-8")

            def _boom(role, prompt):
                raise AssertionError("no ask runs past the end date")

            found = goalgrow.grow(root, _boom, TODAY)
            self.assertEqual(found["stopped"], "past")
            self.assertEqual(found["asks"], 0)
            self.assertEqual(len(found["line"].splitlines()), 3)
            self.assertIn(PAST_DATE, found["line"])
        finally:
            tmp.cleanup()


class Step21CopyTests(unittest.TestCase):
    def test_symlink_and_secret_file_are_not_copied(self):
        tmp, root = planted_root()
        try:
            spec = Path(tmp.name) / "spec-in"
            spec.mkdir()
            (spec / "notes.md").write_text("plain notes\n", encoding="utf-8")
            (spec / ".hidden.md").write_text("hidden\n", encoding="utf-8")
            (spec / "api_key.txt").write_text("secret\n", encoding="utf-8")
            target = spec / "notes.md"
            link = spec / "link.md"
            try:
                os.symlink(str(target), str(link))
                have_link = True
            except OSError:
                have_link = False
            src = write_brief_file(tmp.name)
            seen = []
            code = goalbrief.install(root, src, spec, False, seen.append)
            self.assertEqual(code, 0)
            self.assertTrue((root / goalbrief.FILE).is_file())
            self.assertTrue((root / "spec" / "notes.md").is_file())
            self.assertFalse((root / "spec" / ".hidden.md").exists())
            self.assertFalse((root / "spec" / "api_key.txt").exists())
            if have_link:
                link_path = root / "spec" / "link.md"
                self.assertFalse(link_path.is_symlink())
                if link_path.exists():
                    self.fail("a link must not be copied")
        finally:
            tmp.cleanup()

    def test_dry_run_writes_nothing(self):
        tmp, root = planted_root()
        try:
            spec = Path(tmp.name) / "spec-in"
            spec.mkdir()
            (spec / "notes.md").write_text("plain notes\n", encoding="utf-8")
            src = write_brief_file(tmp.name)
            before = set(p.name for p in root.iterdir())
            seen = []
            code = goalbrief.install(root, src, spec, True, seen.append)
            self.assertEqual(code, 0)
            self.assertTrue(any("dry run" in line for line in seen))
            after = set(p.name for p in root.iterdir())
            self.assertEqual(before, after)
            self.assertFalse((root / goalbrief.FILE).exists())
            self.assertFalse((root / "spec").exists())
        finally:
            tmp.cleanup()

    def test_project_brief_through_the_command(self):
        tmp, root = planted_root()
        try:
            src = write_brief_file(tmp.name)
            out = io.StringIO()
            code = cli.main(["--root", str(root), "project", "brief",
                             str(src)], out=out)
            self.assertEqual(code, 0, out.getvalue())
            self.assertTrue((root / goalbrief.FILE).is_file())
            brief = goalbrief.load(root)
            self.assertEqual(brief["end_date"], END_DATE)
        finally:
            tmp.cleanup()


class Step21SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalbrief.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_names_no_git_command_word_as_a_string(self):
        source = (REPO / "umwayi" / "goalbrief.py").read_text(encoding="utf-8")
        for word in GIT_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalbrief.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalbrief.py").read_text(encoding="utf-8")
        std = set(sys.stdlib_module_names)
        parsed = ast.parse(source)
        for each in ast.walk(parsed):
            if isinstance(each, ast.Import):
                names = [a.name for a in each.names]
            elif isinstance(each, ast.ImportFrom) and each.level == 0:
                names = [each.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                self.assertTrue(top in std or top == "umwayi", name)


if __name__ == "__main__":
    unittest.main()
