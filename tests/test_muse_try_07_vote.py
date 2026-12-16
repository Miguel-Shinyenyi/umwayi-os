"""Muse try 7, step 10 (2026-12-15): one vote per node by two judges.

`umwayi/goalvote.py` lets two judges vote on one node of a goal tree.
Each judge reads the node aim and only the slice for the node own
areas and answers accept or reject with one reason line. Two accepts
keep the node; anything else drops it with its children and keeps the
reason. A dropped text voted again is dropped at once with the word
again: no judge is asked and no vote is spent. These tests run on the
planted web front and database of tests/planted.py with a real map
from `codemap.build`, and on this repository own map, never on Python
files of this repository except through the map. Standard library and
umwayi only.
"""

from __future__ import annotations

import ast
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
from umwayi import codemap, goaltree, goalvote, panel  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
NONCE_RE = re.compile(r"Nonce: ([0-9a-f]+)")
ROW_KEYS = ("node", "hash", "judges", "words", "rule", "accepts", "day")


def make_tree():
    record = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                               ["src/"], TODAY)
    return goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                              ["src/cart.ts"], checks=["true"])


def make_deep_tree():
    record = make_tree()
    return goaltree.add_child(record, "1.1", "Cart lines", "Do the cart lines.",
                              ["src/cart.ts"], checks=["true"])


def verdict_text(nonce, verdict, codes, line):
    return "read it\n%s %s %s" % (panel.TAG, nonce,
                                  json.dumps({"verdict": verdict, "codes": codes, "line": line}))


class FakeJudge:
    """A judge fake: `plan` maps a judge name to accept, reject, garbage or raise."""

    def __init__(self, plan):
        self.plan = dict(plan)
        self.calls = []

    def __call__(self, name, prompt):
        match = NONCE_RE.search(prompt)
        self.calls.append((name, prompt))
        nonce = match.group(1)
        want = self.plan.get(name, "accept")
        if want == "accept":
            return verdict_text(nonce, "accept", ["ok"], "fits the slice")
        if want == "reject":
            return verdict_text(nonce, "reject", ["scope"], "names a file outside")
        if want == "raise":
            raise TimeoutError("the judge timed out")
        return "no verdict here"


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


class Step10KeepTests(unittest.TestCase):
    def test_two_accepts_keep_the_node_with_its_state(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            rows = []
            fake = FakeJudge({"first": "accept", "second": "accept"})
            made, result = goalvote.vote_node(tree, "1.1", code_map,
                                             ["first", "second"], fake, rows.append, seen=set())
            self.assertTrue(result["kept"])
            self.assertEqual(result["calls"], 2)
            self.assertEqual(result["accepts"], 2)
            self.assertEqual(result["rule"], panel.MERGE)
            self.assertEqual(result["words"], ["accept", "accept"])
            self.assertEqual(goaltree.node(made, "1.1")["state"], "draft")
            self.assertEqual([n["id"] for n in made["nodes"]], ["1", "1.1"])
            self.assertIsNone(goaltree.validate(made))
            self.assertEqual(len(rows), 1)
            self.assertEqual(result["hash"], rows[0]["hash"])
        finally:
            tmp.cleanup()

    def test_the_input_tree_is_never_changed(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            before = [dict(n) for n in tree["nodes"]]
            fake = FakeJudge({"first": "reject", "second": "reject"})
            goalvote.vote_node(tree, "1.1", code_map,
                               ["first", "second"], fake, lambda row: None, seen=set())
            self.assertEqual(tree["nodes"], before)
        finally:
            tmp.cleanup()


class Step10DropTests(unittest.TestCase):
    def test_one_accept_drops_the_node_and_keeps_the_reason(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            rows = []
            fake = FakeJudge({"first": "accept", "second": "reject"})
            made, result = goalvote.vote_node(tree, "1.1", code_map,
                                             ["first", "second"], fake, rows.append, seen=set())
            self.assertFalse(result["kept"])
            self.assertEqual(result["calls"], 2)
            self.assertEqual(result["accepts"], 1)
            self.assertEqual(result["words"], ["accept", "reject"])
            self.assertIn("names a file outside", result["reason"])
            self.assertEqual([n["id"] for n in made["nodes"]], ["1"])
            self.assertIsNone(goaltree.validate(made))
            self.assertEqual(len(rows), 1)
        finally:
            tmp.cleanup()

    def test_a_reject_adds_no_node(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            fake = FakeJudge({"first": "reject", "second": "reject"})
            made, result = goalvote.vote_node(tree, "1.1", code_map,
                                             ["first", "second"], fake, lambda row: None, seen=set())
            self.assertFalse(result["kept"])
            self.assertEqual(result["rule"], panel.FIX)
            self.assertEqual([n["id"] for n in made["nodes"]], ["1"])
        finally:
            tmp.cleanup()

    def test_children_go_with_a_dropped_parent(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_deep_tree()
            fake = FakeJudge({"first": "reject", "second": "reject"})
            made, result = goalvote.vote_node(tree, "1.1", code_map,
                                             ["first", "second"], fake, lambda row: None, seen=set())
            self.assertFalse(result["kept"])
            self.assertEqual([n["id"] for n in made["nodes"]], ["1"])
            self.assertIsNone(goaltree.validate(made))
        finally:
            tmp.cleanup()

    def test_an_unreadable_answer_drops(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            fake = FakeJudge({"first": "garbage", "second": "garbage"})
            made, result = goalvote.vote_node(tree, "1.1", code_map,
                                             ["first", "second"], fake, lambda row: None, seen=set())
            self.assertFalse(result["kept"])
            self.assertEqual(result["words"], ["none", "none"])
            self.assertEqual(result["accepts"], 0)
            self.assertEqual([n["id"] for n in made["nodes"]], ["1"])
        finally:
            tmp.cleanup()

    def test_a_judge_that_raises_counts_as_no_answer(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            fake = FakeJudge({"first": "raise", "second": "accept"})
            made, result = goalvote.vote_node(tree, "1.1", code_map,
                                             ["first", "second"], fake, lambda row: None, seen=set())
            self.assertFalse(result["kept"])
            self.assertEqual(result["words"], ["none", "accept"])
            self.assertEqual(result["calls"], 2)
            self.assertEqual([n["id"] for n in made["nodes"]], ["1"])
        finally:
            tmp.cleanup()


class Step10AgainTests(unittest.TestCase):
    def test_again_skips_the_judges_and_spends_no_vote(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            first_fake = FakeJudge({"first": "reject", "second": "reject"})
            rows = []
            _made, first = goalvote.vote_node(tree, "1.1", code_map,
                                              ["first", "second"], first_fake, rows.append, seen=set())
            self.assertFalse(first["kept"])
            second_fake = FakeJudge({"first": "accept", "second": "accept"})
            again_rows = []
            made, result = goalvote.vote_node(tree, "1.1", code_map,
                                              ["first", "second"], second_fake,
                                              again_rows.append, seen={first["hash"]})
            self.assertFalse(result["kept"])
            self.assertEqual(result["rule"], "again")
            self.assertEqual(result["reason"], "again")
            self.assertEqual(result["calls"], 0)
            self.assertEqual(second_fake.calls, [])
            self.assertEqual([n["id"] for n in made["nodes"]], ["1"])
            self.assertEqual(len(again_rows), 1)
            self.assertEqual(again_rows[0]["rule"], "again")
        finally:
            tmp.cleanup()

    def test_a_reject_spends_no_second_vote_on_the_same_text(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            judges = ["first", "second"]
            _made, first = goalvote.vote_node(tree, "1.1", code_map, judges,
                                              FakeJudge({"first": "reject", "second": "reject"}),
                                              lambda row: None, seen=set())
            self.assertFalse(first["kept"])
            second_fake = FakeJudge({"first": "accept", "second": "accept"})
            _made, second = goalvote.vote_node(tree, "1.1", code_map, judges,
                                               second_fake, lambda row: None, seen={first["hash"]})
            self.assertEqual(second["calls"], 0)
            self.assertEqual(second_fake.calls, [])
            self.assertEqual(first["hash"], second["hash"])
        finally:
            tmp.cleanup()

    def test_the_same_text_hashes_the_same(self):
        tree = make_tree()
        other = make_tree()
        self.assertEqual(goalvote.text_hash(goaltree.node(tree, "1.1")),
                         goalvote.text_hash(goaltree.node(other, "1.1")))


class Step10PromptTests(unittest.TestCase):
    def test_each_judge_reads_the_aim_and_only_its_own_slice(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            fake = FakeJudge({"first": "accept", "second": "accept"})
            goalvote.vote_node(tree, "1.1", code_map,
                               ["first", "second"], fake, lambda row: None, seen=set())
            self.assertEqual(len(fake.calls), 2)
            for _name, prompt in fake.calls:
                self.assertIn("Do the cart work.", prompt)
                self.assertIn("src/cart.ts", prompt)
                self.assertNotIn("db/schema.sql", prompt)
                self.assertIn(panel.TAG, prompt)
        finally:
            tmp.cleanup()

    def test_text_is_never_kept_beyond_the_reason(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            rows = []
            fake = FakeJudge({"first": "reject", "second": "reject"})
            _made, result = goalvote.vote_node(tree, "1.1", code_map,
                                               ["first", "second"], fake, rows.append, seen=set())
            self.assertLessEqual(len(result["reason"].encode("utf-8")), goalvote.REASON_MAX)
            self.assertNotIn("src/cart.ts", rows[0].get("words", []))
        finally:
            tmp.cleanup()


class Step10RowTests(unittest.TestCase):
    def test_a_vote_row_holds_no_path_and_no_prompt_text(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree()
            rows = []
            fake = FakeJudge({"first": "accept", "second": "accept"})
            _made, result = goalvote.vote_node(tree, "1.1", code_map,
                                               ["first", "second"], fake, rows.append, seen=set())
            row = rows[0]
            self.assertEqual(tuple(sorted(row)), tuple(sorted(ROW_KEYS)))
            self.assertEqual(row["node"], "1.1")
            self.assertEqual(row["judges"], ["first", "second"])
            self.assertEqual(row["words"], ["accept", "accept"])
            self.assertEqual(row["rule"], panel.MERGE)
            self.assertEqual(row["accepts"], 2)
            self.assertEqual(row["day"], goalvote.DAY)
            self.assertEqual(row["hash"], result["hash"])
            for value in row.values():
                if isinstance(value, str):
                    self.assertNotIn("/", value)
        finally:
            tmp.cleanup()


class Step10RepoTests(unittest.TestCase):
    def test_two_accepts_keep_on_this_repository_real_map(self):
        code_map = codemap.build(REPO)
        record = goaltree.new_tree("vote", "Vote the node",
                                   "Vote one node of this tree.",
                                   ["docs/"], TODAY)
        record = goaltree.add_child(record, "1", "Read the page",
                                    "Read the page of limits.", ["docs/"],
                                    checks=["python3"])
        rows = []
        fake = FakeJudge({"first": "accept", "second": "accept"})
        start = time.monotonic()
        made, result = goalvote.vote_node(record, "1.1", code_map,
                                         ["first", "second"], fake, rows.append, seen=set())
        elapsed = time.monotonic() - start
        self.assertTrue(result["kept"])
        self.assertEqual(result["calls"], 2)
        self.assertEqual(goaltree.node(made, "1.1")["state"], "draft")
        self.assertEqual(len(rows), 1)
        self.assertLess(elapsed, 10)


class Step10SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalvote.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalvote.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalvote.py").read_text(encoding="utf-8")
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
