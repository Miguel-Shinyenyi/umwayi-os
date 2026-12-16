"""Muse try 7, step 15 (2026-12-15): the dated part added to main-goal.md on agree.

On agree one dated part is added at the end of main-goal.md. The owner
text is never rewritten: the file before the part stays byte equal. The
same day with the same hash twice is refused with again. A failing write
leaves the file as it was and logs nothing. One logbook line goes out
with the hash before and after. These tests run on the planted web
project of tests/planted.py with a real map from codemap.build, and on
this repository own map for one talk, never on Python files of this
repository except through the map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from deploy import maingoal  # noqa: E402
from umwayi import codemap, goalagree, goaltree, goaltalk  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
GIT_WORDS = ("checkout", "rebase", "branch", "merge")
NONCE_RE = re.compile(r"Nonce: (\S+)")


def make_tree():
    return goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                             ["src/", "db/"], TODAY)


def with_leaf(tree, title="Count badge", aim="Show the cart count on the page."):
    return goaltree.add_child(tree, "1", title, aim, ["src/cart.ts"],
                              checks=["src/cart.test.ts"])


def answer_text(nonce, nodes=(("Count badge", "Show the cart count on the page.",
                               "src/cart.ts", "src/cart.test.ts", "yes"),)):
    lines = ["%s %s built|partly|Add a cart count behind a helper" % (goaltalk.TAG, nonce),
             "%s %s resembles|Cart page|both show a count from one source file" % (goaltalk.TAG, nonce),
             "%s %s rebuilds|src/cart.ts" % (goaltalk.TAG, nonce),
             "%s %s keeps|src/cart.test.ts" % (goaltalk.TAG, nonce)]
    for title, aim, area, checks, clear in nodes:
        lines.append("%s %s node|%s|%s|%s|%s|%s" % (goaltalk.TAG, nonce, title, aim,
                                                  area, checks, clear))
    return "\n".join(lines) + "\n"


class FakePanel:
    def __init__(self, nodes="default"):
        self.nodes = nodes

    def __call__(self, prompt):
        nonce = NONCE_RE.search(prompt).group(1)
        if self.nodes == "default":
            return answer_text(nonce)
        return answer_text(nonce, nodes=self.nodes)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


def write_main_goal(root, text="# Idea\n\n## Where this ends\n\nDone.\n"):
    (Path(root) / maingoal.FILE).write_text(text, encoding="utf-8")
    return (Path(root) / maingoal.FILE).read_bytes()


class Step15DatedPartTests(unittest.TestCase):
    def test_the_part_holds_the_heading_the_module_and_the_leaves(self):
        tree = with_leaf(make_tree())
        record = {"outcome": "agreed", "rounds": 1, "open_questions": []}
        part = goalagree.dated_part(TODAY, tree, record)
        self.assertIn("## Agreed %s" % TODAY, part.splitlines()[0])
        self.assertIn("shop", part)
        self.assertIn("- 1.1 Count badge (src/cart.ts)", part)

    def test_open_questions_are_question_lines_only(self):
        tree = with_leaf(make_tree())
        record = {"outcome": "agreed", "rounds": 1,
                  "open_questions": ["Late idea: Something vague for later."]}
        part = goalagree.dated_part(TODAY, tree, record)
        self.assertIn("? Late idea: Something vague for later.", part)

    def test_no_helper_text_beyond_the_tree_and_the_questions(self):
        tree = with_leaf(make_tree())
        record = {"outcome": "agreed", "rounds": 1,
                  "open_questions": ["Late idea: Something vague for later."]}
        part = goalagree.dated_part(TODAY, tree, record)
        for line in part.splitlines():
            if not line.strip():
                continue
            self.assertTrue(line.startswith("## Agreed ") or line.startswith("Module:")
                            or line.startswith("- ") or line.startswith("? "),
                            line)

    def test_long_lines_and_many_questions_are_bounded(self):
        tree = make_tree()
        many = ["src/cart.ts"] + ["src/file%03d.ts" % n for n in range(39)]
        tree = goaltree.add_child(tree, "1", "T" * 120, "A" * 500, many,
                                  checks=["src/cart.test.ts"])
        record = {"outcome": "agreed", "rounds": 1,
                  "open_questions": ["Q%d: %s" % (n, "x" * 900) for n in range(60)]}
        part = goalagree.dated_part(TODAY, tree, record)
        for line in part.splitlines():
            self.assertLessEqual(len(line), goalagree.MAX_LINE)
        self.assertLessEqual(part.count("\n? "), goalagree.MAX_QUESTIONS)


class Step15WithPartTests(unittest.TestCase):
    def test_the_old_text_stays_byte_equal_with_one_blank_line(self):
        tree = with_leaf(make_tree())
        record = {"outcome": "agreed", "rounds": 1, "open_questions": []}
        part = goalagree.dated_part(TODAY, tree, record)
        old = "# Idea\n\n## Where this ends\n\nDone.\n"
        new = goalagree.with_part(old, part)
        self.assertEqual(new.encode("utf-8")[:len(old.encode("utf-8"))],
                         old.encode("utf-8"))
        self.assertTrue(new.startswith(old))
        self.assertEqual(new[len(old)], "\n")
        self.assertIn("## Agreed", new[len(old):])
        self.assertIn(part.rstrip("\n"), new)
        old2 = old.rstrip("\n")
        new2 = goalagree.with_part(old2, part)
        self.assertTrue(new2.startswith(old2))
        self.assertIn("\n\n", new2[len(old2):len(old2) + 2])

    def test_the_same_day_twice_is_again(self):
        tree = with_leaf(make_tree())
        record = {"outcome": "agreed", "rounds": 1, "open_questions": []}
        part = goalagree.dated_part(TODAY, tree, record)
        old = "# Idea\n\n## Where this ends\n\nDone.\n"
        new = goalagree.with_part(old, part)
        with self.assertRaises(Exception) as cm:
            goalagree.with_part(new, part)
        self.assertEqual(getattr(cm.exception, "word", "again"), "again")

    def test_big_over_the_file_limit(self):
        self.assertEqual(inspect.signature(goalagree.with_part).parameters["limit"].default,
                         60000)
        with self.assertRaises(Exception) as cm:
            goalagree.with_part("x" * 100, "## Agreed 2026-12-15\n\nModule: m\n", limit=10)
        self.assertEqual(getattr(cm.exception, "word", "big"), "big")

    def test_hashes_are_first_16_of_sha256_and_log_line_holds_both(self):
        before_hash, after_hash = goalagree.hashes("a", "b")
        self.assertEqual(len(before_hash), 16)
        self.assertEqual(len(after_hash), 16)
        line = goalagree.log_line(TODAY, before_hash, after_hash, 1)
        self.assertIn(TODAY, line)
        self.assertIn(before_hash, line)
        self.assertIn(after_hash, line)


class Step15AgreeWriteTests(unittest.TestCase):
    def test_agree_writes_the_part_and_logs_one_line_with_two_hashes(self):
        tmp, root = planted_root()
        try:
            old_bytes = write_main_goal(root)
            tree = with_leaf(make_tree())
            record = {"outcome": "agreed", "rounds": 1, "open_questions": []}
            seen = []
            new_text = goalagree.agree_write(root, tree, record, TODAY, seen.append)
            after_bytes = (Path(root) / maingoal.FILE).read_bytes()
            self.assertEqual(after_bytes[:len(old_bytes)], old_bytes)
            self.assertEqual(after_bytes.decode("utf-8"), new_text)
            self.assertIn(("## Agreed %s" % TODAY).encode("utf-8"), after_bytes)
            self.assertEqual(len(seen), 1)
            before_hash, after_hash = goalagree.hashes(old_bytes.decode("utf-8"), new_text)
            self.assertIn(before_hash, seen[0])
            self.assertIn(after_hash, seen[0])
        finally:
            tmp.cleanup()

    def test_the_same_day_twice_is_again_and_logs_nothing_more(self):
        tmp, root = planted_root()
        try:
            write_main_goal(root)
            tree = with_leaf(make_tree())
            record = {"outcome": "agreed", "rounds": 1, "open_questions": []}
            seen = []
            goalagree.agree_write(root, tree, record, TODAY, seen.append)
            first = (Path(root) / maingoal.FILE).read_bytes()
            self.assertEqual(len(seen), 1)
            with self.assertRaises(Exception) as cm:
                goalagree.agree_write(root, tree, record, TODAY, seen.append)
            self.assertEqual(getattr(cm.exception, "word", "again"), "again")
            self.assertEqual((Path(root) / maingoal.FILE).read_bytes(), first)
            self.assertEqual(len(seen), 1)
        finally:
            tmp.cleanup()

    def test_a_failing_write_leaves_the_file_as_it_was_and_logs_nothing(self):
        tmp, root = planted_root()
        try:
            target = Path(root) / maingoal.FILE
            target.mkdir()
            seen = []
            tree = with_leaf(make_tree())
            record = {"outcome": "agreed", "rounds": 1, "open_questions": []}
            with self.assertRaises(Exception):
                goalagree.agree_write(root, tree, record, TODAY, seen.append)
            self.assertEqual(seen, [])
            self.assertTrue(target.is_dir())
        finally:
            tmp.cleanup()


class Step15TalkOptionTests(unittest.TestCase):
    def write_draft_and_tree(self, root):
        (Path(root) / "draft.md").write_text("# Idea\n\n## Where this ends\n\nDone.\n",
                                              encoding="utf-8")
        goaltree.write(root, make_tree())

    def run_talk(self, root, owner_lines, nodes="default"):
        def run(_root, _name, prompt):
            return FakePanel(nodes)(prompt)
        shown = []
        done = maingoal.talk(root, Path(root) / "draft.md", ["a", "b", "c"], TODAY,
                             run=run, read_line=lambda prompt="": owner_lines.pop(0),
                             out=shown.append, tty=lambda: True, tree=True)
        return done, shown

    def test_tree_true_writes_the_dated_part_on_agree(self):
        tmp, root = planted_root()
        try:
            self.write_draft_and_tree(root)
            old_bytes = write_main_goal(root)
            done, _shown = self.run_talk(root, ["agree"])
            self.assertTrue(done)
            after_bytes = (Path(root) / maingoal.FILE).read_bytes()
            self.assertEqual(after_bytes[:len(old_bytes)], old_bytes)
            self.assertIn(("## Agreed %s" % TODAY).encode("utf-8"), after_bytes)
            self.assertIn(b"Count badge", after_bytes)
        finally:
            tmp.cleanup()

    def test_tree_true_writes_nothing_without_agree(self):
        tmp, root = planted_root()
        try:
            self.write_draft_and_tree(root)
            old_bytes = write_main_goal(root)
            done, _shown = self.run_talk(root, ["stop"])
            self.assertFalse(done)
            self.assertEqual((Path(root) / maingoal.FILE).read_bytes(), old_bytes)
        finally:
            tmp.cleanup()

    def test_a_talk_runs_on_this_repository_real_map(self):
        code_map = codemap.build(REPO)
        record_tree = goaltree.new_tree("talk", "Talk it over",
                                        "Agree the next goals in a talk.",
                                        ["docs/"], TODAY)
        made, record = goaltalk.run_talk(
            "show a count badge", record_tree, code_map, FakePanel(), lambda prompt="": "agree",
            lambda line: None, nonce="T")
        self.assertEqual(record["outcome"], "agreed")
        part = goalagree.dated_part(TODAY, made, record)
        self.assertIn("## Agreed %s" % TODAY, part)


class Step15SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalagree.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_names_no_git_command_word_as_a_string(self):
        source = (REPO / "umwayi" / "goalagree.py").read_text(encoding="utf-8")
        for word in GIT_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalagree.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalagree.py").read_text(encoding="utf-8")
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

    def test_the_module_starts_no_helper(self):
        source = (REPO / "umwayi" / "goalagree.py").read_text(encoding="utf-8")
        for word in ("subprocess", "os.system"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
