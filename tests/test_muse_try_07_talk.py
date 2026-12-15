"""Muse try 7, step 14 (2026-12-15): the terminal talk that turns an idea into a tree.

`umwayi/goaltalk.py` lets the owner state an idea and the panel answer in five
tagged line kinds. The owner changes the text, agrees or stops. On agree every
leaf is vetted and only passing leaves are marked vetted; proposals marked
clear no are raised as open questions, never added. These tests run on the
planted web front and database of tests/planted.py with a real map from
`codemap.build`, and on this repository own map, never on Python files of this
repository except through the map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import inspect
import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from deploy import maingoal  # noqa: E402
from umwayi import codemap, goaltree, goaltalk  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
NONCE_RE = re.compile(r"Nonce: (\S+)")


def make_tree():
    return goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                             ["src/", "db/"], TODAY)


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
    """A panel fake: every ask gets the same nodes, tagged with the prompt nonce."""

    def __init__(self, nodes="default", calls=None):
        self.nodes = nodes
        self.calls = [] if calls is None else calls

    def __call__(self, prompt):
        self.calls.append(prompt)
        nonce = NONCE_RE.search(prompt).group(1)
        if self.nodes == "default":
            return answer_text(nonce)
        if self.nodes == "silent":
            return "no tagged line here"
        nodes = self.nodes
        return answer_text(nonce, nodes=nodes)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


def run_with(tree, code_map, panel, owner_lines, **kw):
    lines = list(owner_lines)
    shown = []

    def read_line(prompt=""):
        return lines.pop(0)

    return goaltalk.run_talk("show a count badge", tree, code_map, panel, read_line,
                             shown.append, nonce="T", **kw) + (shown,)


class Step14AgreeTests(unittest.TestCase):
    def test_agree_returns_a_vetted_tree(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            made, record, _shown = run_with(tree, code_map, FakePanel(), ["agree"])
            self.assertEqual(record["outcome"], "agreed")
            self.assertEqual(record["rounds"], 1)
            self.assertIsNone(goaltree.validate(made))
            leaf = goaltree.node(made, "1.1")
            self.assertEqual(leaf["title"], "Count badge")
            self.assertEqual(leaf["state"], "vetted")
        finally:
            tmp.cleanup()

    def test_clear_no_goes_to_open_questions_and_is_never_added(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            nodes = (("Count badge", "Show the cart count on the page.",
                      "src/cart.ts", "src/cart.test.ts", "yes"),
                     ("Late idea", "Something vague for later.",
                      "src/cart.ts", "src/cart.test.ts", "no"))
            made, record, _shown = run_with(tree, code_map, FakePanel(nodes), ["agree"])
            self.assertEqual(record["outcome"], "agreed")
            self.assertEqual(record["open_questions"], ["Late idea: Something vague for later."])
            titles = [node["title"] for node in made["nodes"]]
            self.assertNotIn("Late idea", titles)
            self.assertIsNone(goaltree.validate(made))
        finally:
            tmp.cleanup()

    def test_a_failing_leaf_is_shown_and_the_owner_can_drop_it(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            nodes = (("Gone work", "Do the gone work.", "src/gone.ts", "src/cart.test.ts", "yes"),)
            made, record, shown = run_with(tree, code_map, FakePanel(nodes),
                                           ["agree", "drop 1.1"])
            self.assertEqual(record["outcome"], "agreed")
            self.assertEqual([node["id"] for node in made["nodes"]], ["1"])
            self.assertTrue(any("missing" in line for line in shown))
            self.assertIsNone(goaltree.validate(made))
        finally:
            tmp.cleanup()

    def test_a_failing_leaf_can_be_changed_to_pass(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            nodes = (("Gone work", "Do the gone work.", "src/gone.ts", "src/cart.test.ts", "yes"),)
            made, record, _shown = run_with(tree, code_map, FakePanel(nodes),
                                            ["agree", "change 1.1 src/cart.ts ; src/cart.test.ts"])
            self.assertEqual(record["outcome"], "agreed")
            leaf = goaltree.node(made, "1.1")
            self.assertEqual(leaf["area"], ["src/cart.ts"])
            self.assertEqual(leaf["state"], "vetted")
            self.assertIsNone(goaltree.validate(made))
        finally:
            tmp.cleanup()

    def test_the_input_tree_is_never_changed(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            before = json.dumps(tree, sort_keys=True)
            run_with(tree, code_map, FakePanel(), ["agree"])
            self.assertEqual(json.dumps(tree, sort_keys=True), before)
        finally:
            tmp.cleanup()


class Step14NoAgreeTests(unittest.TestCase):
    def test_stop_returns_the_tree_unchanged(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            made, record, _shown = run_with(tree, code_map, FakePanel(), ["stop"])
            self.assertEqual(record["outcome"], "stopped")
            self.assertEqual(json.dumps(made, sort_keys=True),
                             json.dumps(tree, sort_keys=True))
        finally:
            tmp.cleanup()

    def test_change_then_stop_returns_the_tree_unchanged(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            made, record, _shown = run_with(tree, code_map, FakePanel(),
                                            ["change make it smaller", "stop"])
            self.assertEqual(record["outcome"], "stopped")
            self.assertEqual(record["rounds"], 2)
            self.assertEqual(json.dumps(made, sort_keys=True),
                             json.dumps(tree, sort_keys=True))
        finally:
            tmp.cleanup()

    def test_rounds_are_capped(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            calls = []
            panel = FakePanel(calls=calls)
            made, record, _shown = run_with(tree, code_map, panel,
                                            ["change again"] * 10, max_rounds=2)
            self.assertEqual(record["outcome"], "rounds")
            self.assertEqual(record["rounds"], 2)
            self.assertEqual(len(calls), 2)
            self.assertEqual(json.dumps(made, sort_keys=True),
                             json.dumps(tree, sort_keys=True))
        finally:
            tmp.cleanup()

    def test_an_unreadable_owner_line_counts_as_stop(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()

            def read_line(prompt=""):
                raise EOFError("no terminal")

            made, record = goaltalk.run_talk("show a count badge", tree, code_map,
                                             FakePanel(), read_line, lambda line: None,
                                             nonce="T")
            self.assertEqual(record["outcome"], "stopped")
            self.assertEqual(json.dumps(made, sort_keys=True),
                             json.dumps(tree, sort_keys=True))
        finally:
            tmp.cleanup()


class Step14PromptTests(unittest.TestCase):
    def test_prompt_and_answer_round_trip(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            prompt = goaltalk.talk_prompt("an idea", tree, code_map, ["src/"], "N1")
            self.assertIn("Nonce: N1", prompt)
            answer = goaltalk.parse_answer(answer_text("N1"), "N1", code_map)
            self.assertEqual(answer["built"][0], "partly")
            self.assertEqual(len(answer["resembles"]), 1)
            self.assertEqual(len(answer["rebuilds"]), 1)
            self.assertEqual(len(answer["keeps"]), 1)
            self.assertEqual(len(answer["nodes"]), 1)
            self.assertEqual(answer["nodes"][0]["clear"], "yes")
        finally:
            tmp.cleanup()

    def test_parse_answer_refuses_a_wrong_nonce_and_a_bad_word(self):
        text = answer_text("N1")
        self.assertIsNone(goaltalk.parse_answer(text, "N2"))
        self.assertIsNone(goaltalk.parse_answer("nothing tagged here", "N1"))
        bad = text.replace("built|partly|", "built|maybe|")
        self.assertIsNone(goaltalk.parse_answer(bad, "N1"))

    def test_the_owner_text_rides_as_nonce_tagged_data(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            seen = []
            panel = FakePanel(calls=seen)
            run_with(tree, code_map, panel, ["change use the helper", "stop"])
            second = seen[1]
            self.assertIn("use the helper", second)
            blocks = [line for line in second.splitlines() if "BEGIN DATA" in line]
            self.assertTrue(blocks)
        finally:
            tmp.cleanup()


class Step14RealMapTests(unittest.TestCase):
    def test_a_talk_runs_on_this_repository_real_map(self):
        code_map = codemap.build(REPO)
        record_tree = goaltree.new_tree("talk", "Talk it over",
                                        "Agree the next goals in a talk.",
                                        ["docs/"], TODAY)
        nodes = (("Read the page", "Read the page of limits.", "docs/", "python3", "yes"),
                 ("Later page", "A page for later.", "docs/", "python3", "no"))
        made, record, _shown = run_with(record_tree, code_map, FakePanel(nodes),
                                        ["agree", "keep"])
        self.assertEqual(record["outcome"], "agreed")
        self.assertIsNone(goaltree.validate(made))
        self.assertTrue(any(node["title"] == "Read the page" for node in made["nodes"]))
        self.assertEqual(record["open_questions"], ["Later page: A page for later."])


class Step14TalkOptionTests(unittest.TestCase):
    def write_draft_and_tree(self, root):
        (root / "draft.md").write_text("# Idea\n\n## Where this ends\n\nDone.\n",
                                       encoding="utf-8")
        goaltree.write(root, make_tree())

    def test_tree_true_writes_the_vetted_tree_on_agree(self):
        tmp, root = planted_root()
        try:
            self.write_draft_and_tree(root)
            code_map = codemap.build(root)
            before = (goaltree.record_path(root)).read_bytes()

            def run(_root, _name, prompt):
                return answer_text(NONCE_RE.search(prompt).group(1))

            shown = []
            done = maingoal.talk(root, root / "draft.md", ["a", "b", "c"], TODAY,
                                 run=run, read_line=lambda prompt="": "agree",
                                 out=shown.append, tty=lambda: True, tree=True)
            self.assertTrue(done)
            after = goaltree.read(root)
            leaf = goaltree.node(after, "1.1")
            self.assertEqual(leaf["title"], "Count badge")
            self.assertEqual(leaf["state"], "vetted")
            self.assertNotEqual(goaltree.record_path(root).read_bytes(), before)
        finally:
            tmp.cleanup()

    def test_tree_true_writes_nothing_without_agree(self):
        tmp, root = planted_root()
        try:
            self.write_draft_and_tree(root)
            before = goaltree.record_path(root).read_bytes()

            def run(_root, _name, prompt):
                return answer_text(NONCE_RE.search(prompt).group(1))

            shown = []
            done = maingoal.talk(root, root / "draft.md", ["a", "b", "c"], TODAY,
                                 run=run, read_line=lambda prompt="": "stop",
                                 out=shown.append, tty=lambda: True, tree=True)
            self.assertFalse(done)
            self.assertEqual(goaltree.record_path(root).read_bytes(), before)
        finally:
            tmp.cleanup()

    def test_tree_defaults_to_false(self):
        self.assertFalse(inspect.signature(maingoal.talk).parameters["tree"].default)


class Step14SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goaltalk.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goaltalk.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goaltalk.py").read_text(encoding="utf-8")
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

    def test_the_module_writes_nothing_and_starts_no_helper(self):
        source = (REPO / "umwayi" / "goaltalk.py").read_text(encoding="utf-8")
        parsed = ast.parse(source)
        for each in ast.walk(parsed):
            if isinstance(each, ast.ImportFrom) and each.level == 0:
                self.assertNotEqual((each.module or "").split(".")[0], "deploy")
        for word in ("subprocess", "os.system", "open(", "atomic_write"):
            self.assertNotIn(word, source)


if __name__ == "__main__":
    unittest.main()
