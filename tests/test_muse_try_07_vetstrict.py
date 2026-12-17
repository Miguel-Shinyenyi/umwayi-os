"""Muse try 7, vetstrict (2026-12-16): a check is runnable only when it parses.

The vet counts a check as runnable only when its first word is a program
on PATH or a file of the project, the line splits with shlex, and it does
not read as prose. A sentence that starts with a program name is refused
with the phrase reads as a sentence. These tests run on the planted web
front and database of tests/planted.py with a real map from codemap.build,
and on this repository own real map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import anyproject, codemap, goaltree, goalvet  # noqa: E402

TODAY = "2026-12-16"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")

PROSE_THREE = (
    "test that the cart keeps its books",
    "make sure the page loads",
    "echo it works",
)

COMMANDS = (
    "npm test",
    "go test ./...",
    "python3 -m unittest tests.x",
    "sh check.sh",
    "make test",
    "pytest -q",
    "cargo test",
)


def FOUND(word):
    return "/bin/" + word


def MISSING_BIN(word):
    return None


def npm_only(name):
    return "/bin/" + name if name == "npm" else None


def words_of(findings):
    return [word for word, _detail in findings]


def make_tree(child_area, new=(), checks=("true",), depends=(),
              parent_area=("src/", "db/", "locked/", "secluded/")):
    record = goaltree.new_tree("shop", "Sell goods",
                               "Run the shop front and its base.",
                               list(parent_area), TODAY)
    return goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                              list(child_area), new=list(new),
                              checks=list(checks), depends=list(depends))


def make_repo_tree(child_area, checks):
    record = goaltree.new_tree("vet", "Vet the leaf",
                               "Vet one leaf of this tree.",
                               ["docs/", "umwayi/goalvet.py"], TODAY)
    return goaltree.add_child(record, "1", "Read the page",
                              "Read the page of limits.",
                              list(child_area), checks=list(checks))


def planted_root(extra=(), rules=None):
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    if not extra and rules is None:
        return tmp, root
    for rel, text in extra:
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if rules is not None:
        (root / "rules.yaml").write_text(rules, encoding="utf-8")
    commit_all(root, "add the vetstrict fixtures")
    return tmp, root


class VetstrictProseTests(unittest.TestCase):
    def test_the_three_program_sentences_are_refused_on_planted(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line in PROSE_THREE:
                tree = make_tree(["src/cart.ts"], checks=[line])
                findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                            which=FOUND)
                self.assertEqual(words_of(findings), ["nocheck"], line)
                self.assertEqual(findings[0][1],
                                 (1, "reads as a sentence"), line)
        finally:
            tmp.cleanup()

    def test_the_three_program_sentences_are_refused_on_this_repo(self):
        code_map = codemap.build(REPO)
        for line in PROSE_THREE:
            tree = make_repo_tree(["docs/"], [line])
            findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                        which=FOUND)
            self.assertEqual(words_of(findings), ["nocheck"], line)
            self.assertEqual(findings[0][1],
                             (1, "reads as a sentence"), line)

    def test_make_it_work_and_test_that_are_prose(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line in ("make it work",
                         "test that the thing works"):
                tree = make_tree(["src/cart.ts"], checks=[line])
                findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                            which=FOUND)
                self.assertEqual(words_of(findings), ["nocheck"], line)
                self.assertEqual(findings[0][1],
                                 (1, "reads as a sentence"), line)
        finally:
            tmp.cleanup()

    def test_plain_sentences_without_a_program_keep_the_old_detail(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(
                ["src/cart.ts"],
                checks=["A test adds two books and sees a count of 2",
                        "A test with an empty cart sees a count of 0"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                        which=npm_only)
            self.assertEqual(words_of(findings), ["nocheck"])
            self.assertEqual(findings[0][1], (2,))
        finally:
            tmp.cleanup()


class VetstrictCommandTests(unittest.TestCase):
    def test_each_command_example_passes_on_planted(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            for line in COMMANDS:
                tree = make_tree(["src/cart.ts"], checks=[line])
                findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                            which=FOUND)
                self.assertEqual(findings, [], line)
        finally:
            tmp.cleanup()

    def test_each_command_example_passes_on_this_repo(self):
        code_map = codemap.build(REPO)
        for line in COMMANDS:
            tree = make_repo_tree(["docs/"], [line])
            findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                        which=FOUND)
            self.assertEqual(findings, [], line)

    def test_npm_run_lint_still_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"],
                             checks=["npm test", "npm run lint"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=npm_only), [])
        finally:
            tmp.cleanup()

    def test_one_plain_word_after_echo_passes_but_two_are_prose(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            one = make_tree(["src/cart.ts"], checks=["echo hello"])
            self.assertEqual(goalvet.vet_leaf(one, "1.1", code_map,
                                              which=FOUND), [])
            two = make_tree(["src/cart.ts"], checks=["echo it works"])
            findings = goalvet.vet_leaf(two, "1.1", code_map,
                                        which=FOUND)
            self.assertEqual(words_of(findings), ["nocheck"])
        finally:
            tmp.cleanup()


class VetstrictKnownCommandTests(unittest.TestCase):
    def test_a_project_test_command_passes_even_when_prose_like(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            cmd = "test that the suite passes"
            tree = make_tree(["src/cart.ts"], checks=[cmd])
            refused = goalvet.vet_leaf(tree, "1.1", code_map,
                                       which=FOUND)
            self.assertEqual(words_of(refused), ["nocheck"])
            passed = goalvet.vet_leaf(tree, "1.1", code_map,
                                      which=FOUND, test_command=cmd)
            self.assertEqual(passed, [])
        finally:
            tmp.cleanup()

    def test_a_test_command_prefix_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"],
                             checks=["mytool run fast quickly"])
            refused = goalvet.vet_leaf(tree, "1.1", code_map,
                                       which=FOUND)
            self.assertEqual(words_of(refused), ["nocheck"])
            passed = goalvet.vet_leaf(tree, "1.1", code_map,
                                      which=FOUND,
                                      test_command="mytool run")
            self.assertEqual(passed, [])
        finally:
            tmp.cleanup()

    def test_a_project_tools_entry_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            line = "mytool run fast quickly"
            tree = make_tree(["src/cart.ts"], checks=[line])
            refused = goalvet.vet_leaf(tree, "1.1", code_map,
                                       which=FOUND)
            self.assertEqual(words_of(refused), ["nocheck"])
            passed = goalvet.vet_leaf(tree, "1.1", code_map,
                                      which=FOUND, tools=[line])
            self.assertEqual(passed, [])
        finally:
            tmp.cleanup()

    def test_a_tools_dict_with_a_string_value_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            line = "mytool run fast quickly"
            tree = make_tree(["src/cart.ts"], checks=[line])
            passed = goalvet.vet_leaf(
                tree, "1.1", code_map, which=FOUND,
                tools={"mycheck": line})
            self.assertEqual(passed, [])
        finally:
            tmp.cleanup()

    def test_a_planted_umwayi_json_test_command_is_used(self):
        tmp, root = planted_root()
        try:
            (root / "umwayi.json").write_text(
                json.dumps({"test_command": "sh check.sh"}),
                encoding="utf-8")
            commit_all(root, "add a test command")
            shown = anyproject.test_command(root)
            self.assertEqual(shown, "sh check.sh")
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"], checks=["sh check.sh"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=FOUND,
                                              test_command=shown), [])
        finally:
            tmp.cleanup()

    def test_a_planted_umwayi_json_tools_entry_is_used(self):
        tmp, root = planted_root()
        try:
            (root / "umwayi.json").write_text(
                json.dumps({"tools":
                            {"mycheck": "mytool run fast quickly"}}),
                encoding="utf-8")
            commit_all(root, "add a tools entry")
            raw = json.loads((root / "umwayi.json").read_text(
                encoding="utf-8"))
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"],
                             checks=["mytool run fast quickly"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=FOUND,
                                              tools=raw.get("tools")),
                             [])
        finally:
            tmp.cleanup()


class VetstrictGoNodeTests(unittest.TestCase):
    def test_a_go_project_natural_command_is_accepted(self):
        tmp, root = planted_root()
        try:
            (root / "umwayi.json").write_text(
                json.dumps({"test_command": "go test ./..."}),
                encoding="utf-8")
            commit_all(root, "add a go test command")
            shown = anyproject.test_command(root)
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"],
                             checks=["go test ./..."])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=FOUND,
                                              test_command=shown), [])
        finally:
            tmp.cleanup()

    def test_a_node_project_natural_command_is_accepted(self):
        tmp, root = planted_root()
        try:
            (root / "umwayi.json").write_text(
                json.dumps({"test_command": "npm test"}),
                encoding="utf-8")
            commit_all(root, "add a node test command")
            shown = anyproject.test_command(root)
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"], checks=["npm test"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=FOUND,
                                              test_command=shown), [])
        finally:
            tmp.cleanup()


class VetstrictParseTests(unittest.TestCase):
    def test_a_line_shlex_cannot_split_is_refused(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"], checks=['echo "unclosed'])
            findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                        which=FOUND)
            self.assertEqual(words_of(findings), ["nocheck"])
            self.assertEqual(findings[0][1], (1,))
        finally:
            tmp.cleanup()

    def test_a_line_shlex_cannot_split_is_refused_on_this_repo(self):
        code_map = codemap.build(REPO)
        tree = make_repo_tree(["docs/"], ['echo "unclosed'])
        findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                    which=FOUND)
        self.assertEqual(words_of(findings), ["nocheck"])

    def test_sentence_plus_one_command_passes(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(
                ["src/cart.ts"],
                checks=["test that the cart keeps its books",
                        "npm test"])
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=FOUND), [])
        finally:
            tmp.cleanup()

    def test_prose_only_is_refused_with_count_and_phrase(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(
                ["src/cart.ts"],
                checks=["test that the cart keeps its books",
                        "echo it works"])
            findings = goalvet.vet_leaf(tree, "1.1", code_map,
                                        which=FOUND)
            self.assertEqual(words_of(findings), ["nocheck"])
            self.assertEqual(findings[0][1],
                             (2, "reads as a sentence"))
        finally:
            tmp.cleanup()


class VetstrictBacktickTests(unittest.TestCase):
    def test_a_backticked_command_followed_by_a_sentence_passes_and_is_stored_command_first(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            split = goalvet.split_backticked("`npm test` runs the suite and checks the cart count")
            self.assertEqual(split, ["npm test", "runs the suite and checks the cart count"])
            tree = make_tree(["src/cart.ts"], checks=list(split))
            self.assertEqual(goalvet.vet_leaf(tree, "1.1", code_map, which=FOUND), [])
        finally:
            tmp.cleanup()


class VetstrictReplayTests(unittest.TestCase):
    def test_the_four_shop_goals_still_behave(self):
        from umwayi import goalgaps
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            reply = (REPO / "tests" / "data"
                     / "grow_real_shop_gaps_reply.txt").read_text(
                         encoding="utf-8")
            goals, opened, _dropped = goalgaps.parse_gaps(
                reply, "zzz", "Storefront", code_map)
            self.assertEqual(len(goals), 4)
            self.assertEqual(len(opened), 1)
            for goal in goals:
                area = goal["area"]
                claim = area if area.endswith("/") or "/" in area \
                    else area + "/"
                tree = make_tree([claim], checks=list(goal["checks"]))
                as_written = goalvet.vet_leaf(tree, "1.1", code_map,
                                              which=npm_only)
                self.assertEqual(words_of(as_written), ["nocheck"],
                                 goal["title"])
                with_command = make_tree(
                    [claim], checks=["npm test"] + list(goal["checks"]))
                self.assertEqual(goalvet.vet_leaf(with_command, "1.1",
                                                  code_map,
                                                  which=npm_only),
                                 [], goal["title"])
        finally:
            tmp.cleanup()


class VetstrictSourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalvet.py").read_text(
            encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalvet.py").read_text(
            encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalvet.py").read_text(
            encoding="utf-8")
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
