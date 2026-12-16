"""Muse try 7, step 9 (2026-12-15): split a goal node that is too large.

`umwayi/goalsplit.py` names when a node claims more than one pull
request holds, asks the panel for children of one area each, and names
a node at the depth cap that still does not fit for the open questions
file. These tests run on a small hand made map, on the planted web
front and database of tests/planted.py with a real map from
`codemap.build`, and on this repository own map, never on Python files
of this repository except through the map. Standard library and umwayi
only.
"""

from __future__ import annotations

import ast
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import codemap, goaltree, goalsplit  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")


def small_map():
    def entry(path):
        return {"path": path, "lang": "ts", "bytes": 100, "lines": 10,
                "tests": [], "tests_how": "none", "rules": "yes"}
    return {
        "version": 1,
        "made": TODAY,
        "rules_as": None,
        "rules_file": False,
        "areas": [
            {"area": "db", "files": [entry("db/schema.sql")]},
            {"area": "public", "files": [entry("public/index.html")]},
            {"area": "src", "files": [entry("src/app.ts"), entry("src/cart.ts")]},
        ],
        "skipped": [],
    }


def root_of(claims):
    return goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                             list(claims), TODAY)


def deep_tree(claims):
    record = root_of(claims)
    for parent in ("1", "1.1", "1.1.1"):
        record = goaltree.add_child(record, parent, "Kid", "Aim.", list(claims))
    return record


def asker(reply, calls):
    def ask(prompt):
        calls.append(prompt)
        return reply
    return ask


THREE = "\n".join([
    "child|Front work|Do the front work.|src/|no|true",
    "child|Base work|Do the base work.|db/|no|true",
    "child|Page work|Do the page work.|public/|no|true",
])


class Step09TooLargeTests(unittest.TestCase):
    def test_three_areas_are_too_large_by_areas(self):
        node = root_of(["src/", "db/", "public/"])["nodes"][0]
        self.assertEqual(goalsplit.too_large(node, small_map()), "areas")

    def test_many_files_are_too_large_by_files(self):
        node = root_of(["src/"])["nodes"][0]
        self.assertEqual(goalsplit.too_large(node, small_map(), max_files=1), "files")

    def test_one_small_area_fits(self):
        node = root_of(["db/"])["nodes"][0]
        self.assertIsNone(goalsplit.too_large(node, small_map()))

    def test_files_win_when_both_limits_break(self):
        node = root_of(["src/", "db/", "public/"])["nodes"][0]
        self.assertEqual(goalsplit.too_large(node, small_map(), max_files=1), "files")


class Step09SplitTests(unittest.TestCase):
    def test_three_areas_become_three_children_of_one_area_each(self):
        record = root_of(["src/", "db/", "public/"])
        calls = []
        made, result = goalsplit.split(record, "1", small_map(), asker(THREE, calls))
        self.assertEqual(result["outcome"], "split")
        self.assertEqual(len(calls), 1)
        kids = goaltree.children(made, "1")
        self.assertEqual(len(kids), 3)
        self.assertEqual([kid["area"] for kid in kids],
                         [["src/"], ["db/"], ["public/"]])
        self.assertEqual(result["children"], ["1.1", "1.2", "1.3"])
        self.assertEqual(result["dropped"], 0)
        self.assertEqual(len(record["nodes"]), 1)

    def test_depth_four_still_too_large_is_deep_with_no_children(self):
        record = deep_tree(["src/", "db/", "public/"])
        calls = []
        made, result = goalsplit.split(record, "1.1.1.1", small_map(), asker(THREE, calls))
        self.assertEqual(result, {"outcome": "deep", "node": "1.1.1.1", "word": "areas"})
        self.assertEqual(calls, [])
        self.assertEqual(made, record)

    def test_a_fitting_leaf_is_fits_without_asking(self):
        record = root_of(["db/"])
        calls = []
        made, result = goalsplit.split(record, "1", small_map(), asker(THREE, calls))
        self.assertEqual(result, {"outcome": "fits", "node": "1"})
        self.assertEqual(calls, [])
        self.assertEqual(made, record)

    def test_an_answer_claiming_outside_the_parent_is_dropped(self):
        record = root_of(["src/", "db/", "public/"])
        reply = "\n".join([
            "child|Front work|Do the front work.|src/|no|true",
            "child|Way out|Do something else.|other/|no|true",
            "just some prose from the panel",
        ])
        calls = []
        made, result = goalsplit.split(record, "1", small_map(), asker(reply, calls))
        self.assertEqual(result["outcome"], "split")
        self.assertEqual(result["dropped"], 1)
        kids = goaltree.children(made, "1")
        self.assertEqual([kid["area"] for kid in kids], [["src/"]])

    def test_an_answer_with_nothing_usable_is_bad_with_one_call(self):
        record = root_of(["src/", "db/", "public/"])
        calls = []
        made, result = goalsplit.split(record, "1", small_map(),
                                       asker("no usable lines here", calls))
        self.assertEqual(result["outcome"], "bad")
        self.assertEqual(len(calls), 1)
        self.assertEqual(made, record)

    def test_an_unknown_node_is_bad(self):
        record = root_of(["src/", "db/", "public/"])
        calls = []
        made, result = goalsplit.split(record, "1.9", small_map(), asker(THREE, calls))
        self.assertEqual(result["outcome"], "bad")
        self.assertEqual(calls, [])
        self.assertEqual(made, record)

    def test_at_most_seven_children_come_back(self):
        record = root_of(["src/", "db/", "public/", "a/", "b/", "c/", "d/", "e/"])
        lines = ["child|Kid %d|Do kid %d.|src/|no|true" % (n, n) for n in range(8)]
        calls = []
        made, result = goalsplit.split(record, "1", small_map(), asker("\n".join(lines), calls),
                                       limits={"max_files": 1000, "max_areas": 1000 - 999})
        self.assertEqual(result["outcome"], "split")
        self.assertEqual(len(goaltree.children(made, "1")), 7)
        self.assertEqual(result["dropped"], 1)

    def test_parse_keeps_only_the_parsed_fields(self):
        node = root_of(["src/", "db/", "public/"])["nodes"][0]
        kids, dropped = goalsplit.parse_split(THREE, "deadbeef", node, small_map())
        self.assertEqual(dropped, 0)
        self.assertEqual(len(kids), 3)
        for kid in kids:
            self.assertEqual(sorted(kid), ["aim", "area", "checks", "new", "title"])

    def test_parse_after_an_echoed_prompt_reads_only_the_answers(self):
        record = root_of(["src/", "db/", "public/"])
        node = record["nodes"][0]
        prompt = goalsplit.split_prompt(node, small_map(), "abc123")
        kids, dropped = goalsplit.parse_split(prompt + "\n" + THREE, "abc123", node, small_map())
        self.assertEqual(len(kids), 3)
        self.assertEqual(dropped, 0)


class Step09PromptTests(unittest.TestCase):
    def test_the_prompt_for_a_child_holds_only_its_area(self):
        node = root_of(["src/"])["nodes"][0]
        text = goalsplit.split_prompt(node, small_map(), "abc123")
        self.assertIn("src/app.ts", text)
        self.assertIn("src/cart.ts", text)
        self.assertNotIn("db/schema.sql", text)
        self.assertNotIn("public/index.html", text)
        self.assertIn("abc123", text)
        self.assertIn("child|title|aim|area|new|check", text)


class Step09AllTests(unittest.TestCase):
    def test_split_all_runs_to_a_fixed_point(self):
        record = root_of(["src/", "db/", "public/"])
        calls = []
        made, deeps = goalsplit.split_all(record, small_map(), asker(THREE, calls))
        self.assertEqual(deeps, [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(made["nodes"]), 4)
        again, deeps = goalsplit.split_all(made, small_map(), asker(THREE, calls))
        self.assertEqual(deeps, [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(again, made)

    def test_split_all_names_a_deep_node(self):
        record = deep_tree(["src/", "db/", "public/"])
        calls = []
        made, deeps = goalsplit.split_all(record, small_map(), asker(THREE, calls))
        self.assertEqual(deeps, ["1.1.1.1"])
        self.assertEqual(calls, [])
        self.assertEqual(made, record)


class Step09PlantedTests(unittest.TestCase):
    def test_three_planted_areas_split_into_three_children(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = make_planted_project(Path(tmp.name) / "planted")
            code_map = codemap.build(root)
            record = root_of(["src/", "db/", "public/"])
            calls = []
            made, result = goalsplit.split(record, "1", code_map, asker(THREE, calls))
            self.assertEqual(result["outcome"], "split")
            self.assertEqual([kid["area"] for kid in goaltree.children(made, "1")],
                             [["src/"], ["db/"], ["public/"]])
        finally:
            tmp.cleanup()


class Step09RepoTests(unittest.TestCase):
    def test_three_real_areas_split_into_three_children(self):
        code_map = codemap.build(REPO)
        names = {area["area"] for area in code_map.get("areas", [])}
        for wanted in ("umwayi", "tests", "docs"):
            self.assertIn(wanted, names)
        record = root_of(["umwayi/", "tests/", "docs/"])
        node = record["nodes"][0]
        self.assertEqual(goalsplit.too_large(node, code_map), "files")
        reply = "\n".join([
            "child|Ground work|Do the ground work.|umwayi/|no|true",
            "child|Trial work|Do the trial work.|tests/|no|true",
            "child|Paper work|Do the paper work.|docs/|no|true",
        ])
        calls = []
        made, result = goalsplit.split(record, "1", code_map, asker(reply, calls))
        self.assertEqual(result["outcome"], "split")
        kids = goaltree.children(made, "1")
        self.assertEqual(len(kids), 3)
        self.assertEqual([kid["area"] for kid in kids],
                         [["umwayi/"], ["tests/"], ["docs/"]])


class Step09SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalsplit.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalsplit.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalsplit.py").read_text(encoding="utf-8")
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
