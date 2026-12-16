"""Muse try 7, step 12 (2026-12-15): what a leaf that changes code keeps holding.

`umwayi/goalintegrity.py` names the checks that must stay green (keep),
the files that need a new test (add) and the older test files that must
not change (frozen). `umwayi tree keep ID` prints the counts and the
prompt lines for one leaf. These tests run on the planted web front and
database of tests/planted.py with a real map from `codemap.build`, never
on Python files and never on this repository own tree, except one timing
test that runs integrity over this repository real map.
Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, make_planted_project  # noqa: E402
from umwayi import codemap, goaltree, goalintegrity  # noqa: E402
from umwayi.goalintegrity import IntegrityError  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")


def planted_root(extra=(), rules=None):
    tmp = tempfile.TemporaryDirectory()
    root = make_planted_project(Path(tmp.name) / "planted")
    if extra or rules is not None:
        for rel, text in extra:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        if rules is not None:
            (root / "rules.yaml").write_text(rules, encoding="utf-8")
        commit_all(root, "add the integrity fixtures")
    return tmp, root


def make_tree(child_area, new=(), checks=("true",), parent_area=("src/", "db/")):
    record = goaltree.new_tree("shop", "Sell goods", "Run the shop front and its base.",
                               list(parent_area), TODAY)
    return goaltree.add_child(record, "1", "Cart work", "Do the cart work.",
                              list(child_area), new=list(new), checks=list(checks))


class Step12KeepTests(unittest.TestCase):
    def test_a_leaf_on_a_file_with_tests_carries_those_tests(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            found = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", code_map)
            self.assertEqual(found["keep"], ["src/cart.test.ts"])
            self.assertEqual(found["add"], [])
            self.assertEqual(found["more"], 0)
            lines = goalintegrity.checks_line(found)
            self.assertIn("src/cart.test.ts", lines)
            self.assertTrue(any(line.startswith("keep green:") for line in lines))
        finally:
            tmp.cleanup()

    def test_a_claimed_folder_takes_every_mapped_file_under_it(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            found = goalintegrity.integrity(make_tree(["src/"]), "1.1", code_map)
            self.assertIn("src/cart.test.ts", found["keep"])
            self.assertIn("src/mention.test.ts", found["keep"])
            self.assertEqual(found["add"], [])
        finally:
            tmp.cleanup()

    def test_truncation_of_the_map_is_reported_as_more(self):
        tmp, root = planted_root()
        try:
            mapping = {"src/cart.ts": ["t%02d.test.ts" % n for n in range(15)]}
            test_map = Path(root) / "test-map.json"
            test_map.write_text(json.dumps(mapping), encoding="utf-8")
            code_map = codemap.build(root, test_map=test_map)
            found = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", code_map)
            self.assertEqual(len(found["keep"]), 12)
            self.assertEqual(found["more"], 3)
            lines = goalintegrity.checks_line(found)
            self.assertIn("(and 3 more)", lines)
        finally:
            tmp.cleanup()


class Step12AddTests(unittest.TestCase):
    def test_a_leaf_on_a_file_with_no_test_found_must_add_one(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            found = goalintegrity.integrity(make_tree(["db/schema.sql"]), "1.1", code_map)
            self.assertEqual(found["keep"], [])
            self.assertEqual(found["add"], ["db/schema.sql"])
            lines = goalintegrity.checks_line(found)
            self.assertIn("db/schema.sql", lines)
            self.assertTrue(any(line.startswith("add tests for:") for line in lines))
        finally:
            tmp.cleanup()

    def test_a_docs_file_with_no_test_found_needs_no_test(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            found = goalintegrity.integrity(make_tree(["README.md"],
                                                      parent_area=["src/", "db/", "README.md"]),
                                            "1.1", code_map)
            self.assertEqual(found["add"], [])
        finally:
            tmp.cleanup()


class Step12FrozenTests(unittest.TestCase):
    def test_every_unclaimed_test_file_is_frozen(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            found = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", code_map)
            self.assertIn("src/mention.test.ts", found["frozen"])
            self.assertIn("go/shop_test.go", found["frozen"])
            self.assertIn("src/cart.test.ts", found["frozen"])
            lines = goalintegrity.checks_line(found)
            self.assertTrue(any(line.startswith("frozen:") for line in lines))
        finally:
            tmp.cleanup()

    def test_a_claimed_test_file_is_not_frozen(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts", "src/cart.test.ts"])
            found = goalintegrity.integrity(tree, "1.1", code_map)
            self.assertNotIn("src/cart.test.ts", found["frozen"])
        finally:
            tmp.cleanup()

    def test_a_frozen_test_file_freed_by_why(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            why = {"src/mention.test.ts": "covers prose only, replaced by the new test"}
            found = goalintegrity.integrity(tree, "1.1", code_map, why=why)
            self.assertNotIn("src/mention.test.ts", found["frozen"])
            self.assertEqual(found["freed"], ["src/mention.test.ts"])
            self.assertEqual(goalintegrity.allowed_test_changes(found, ["src/mention.test.ts"]), [])
            self.assertEqual(goalintegrity.allowed_test_changes(found, ["src/cart.test.ts"]),
                             ["src/cart.test.ts"])
        finally:
            tmp.cleanup()

    def test_a_new_file_the_leaf_declares_is_always_allowed(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/"], new=["src/next.ts"])
            found = goalintegrity.integrity(tree, "1.1", code_map)
            self.assertEqual(found["new"], ["src/next.ts"])
            self.assertEqual(goalintegrity.allowed_test_changes(found, ["src/next.ts"]), [])
        finally:
            tmp.cleanup()


class Step12CutTests(unittest.TestCase):
    def big_map(self, nsrc=300, nothers=0):
        sources = [{"path": "d/sub/f%03d.ts" % i, "lang": "ts", "bytes": 10, "lines": 5,
                    "tests": ["d/checks/t%03d.test.ts" % i], "tests_how": "names",
                    "tests_total": 1, "rules": "yes"} for i in range(nsrc)]
        tests = [{"path": "d/checks/t%03d.test.ts" % i, "lang": "ts", "bytes": 10, "lines": 5,
                  "tests": [], "tests_how": "none",
                  "tests_total": 0, "rules": "yes"} for i in range(nsrc)]
        strays = [{"path": "d/other/u%03d.test.ts" % i, "lang": "ts", "bytes": 10, "lines": 5,
                   "tests": [], "tests_how": "none",
                   "tests_total": 0, "rules": "yes"} for i in range(nothers)]
        return {"version": 1, "made": TODAY, "rules_as": None,
                "areas": [{"area": "d/sub", "files": sources},
                          {"area": "d/checks", "files": tests},
                          {"area": "d/other", "files": strays}],
                "skipped": [], "rules_file": False}

    def tree_on(self, area):
        record = goaltree.new_tree("shop", "Sell goods", "Run the shop front.",
                                   ["d/"], TODAY)
        return goaltree.add_child(record, "1", "Sub work", "Do the sub work.",
                                  [area], checks=["true"])

    def test_frozen_is_summarised_by_count_before_keep_is_cut(self):
        code_map = self.big_map(nsrc=3, nothers=120)
        tree = self.tree_on("d/sub/")
        found = goalintegrity.integrity(tree, "1.1", code_map)
        self.assertEqual(len(found["keep"]), 3)
        self.assertEqual(len(found["frozen"]), 123)
        lines = goalintegrity.checks_line(found)
        text = "\n".join(lines)
        self.assertLessEqual(len(text.encode("utf-8")), goalintegrity.MAX_PROMPT_BYTES)
        frozen = [line for line in lines if line.startswith("frozen:")]
        self.assertEqual(len(frozen), 1)
        self.assertIn("123 test files must stay unchanged", frozen[0])
        keep = [line for line in lines if line.startswith("keep green:")][0]
        self.assertIn("d/checks/t000.test.ts", keep)
        self.assertIn("d/checks/t002.test.ts", keep)
        self.assertNotIn("(and", keep)

    def test_the_lines_hold_within_the_cap_when_keep_is_long(self):
        code_map = self.big_map(nsrc=300)
        tree = self.tree_on("d/sub/")
        found = goalintegrity.integrity(tree, "1.1", code_map)
        self.assertEqual(len(found["keep"]), 300)
        lines = goalintegrity.checks_line(found)
        text = "\n".join(lines)
        self.assertLessEqual(len(text.encode("utf-8")), goalintegrity.MAX_PROMPT_BYTES)
        self.assertIn("must stay unchanged", lines)
        keep = [line for line in lines if line.startswith("keep green:")][0]
        self.assertIn("(and", keep)


class Step12WordTests(unittest.TestCase):
    def test_notleaf_for_a_parent_and_for_an_unknown_node(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            for node_id in ("1", "1.9"):
                with self.assertRaises(IntegrityError) as cm:
                    goalintegrity.integrity(tree, node_id, code_map)
                self.assertEqual(cm.exception.word, "notleaf")
                self.assertEqual(str(cm.exception), goalintegrity.LINES["notleaf"])
                self.assertEqual(str(cm.exception), goalintegrity.fixed_line("notleaf"))
        finally:
            tmp.cleanup()

    def test_why_for_a_path_that_is_not_a_test_of_the_map(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            with self.assertRaises(IntegrityError) as cm:
                goalintegrity.integrity(tree, "1.1", code_map,
                                        why={"src/cart.ts": "it changes too"})
            self.assertEqual(cm.exception.word, "why")
            self.assertEqual(str(cm.exception), goalintegrity.LINES["why"])
        finally:
            tmp.cleanup()

    def test_why_for_a_reason_out_of_range(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            for reason in ("", "x" * 301, "two\nlines"):
                with self.assertRaises(IntegrityError) as cm:
                    goalintegrity.integrity(tree, "1.1", code_map,
                                            why={"src/mention.test.ts": reason})
                self.assertEqual(cm.exception.word, "why")
            found = goalintegrity.integrity(tree, "1.1", code_map,
                                            why={"src/mention.test.ts": "y" * 300})
            self.assertEqual(found["freed"], ["src/mention.test.ts"])
        finally:
            tmp.cleanup()

    def test_fixed_line_has_one_sentence_per_word(self):
        for word in goalintegrity.WORDS:
            line = goalintegrity.fixed_line(word)
            self.assertIsInstance(line, str)
            self.assertTrue(line)
            self.assertEqual(line, goalintegrity.LINES[word])

    def test_the_record_holds_the_named_keys(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            found = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", code_map)
            self.assertEqual(set(found), {"keep", "add", "frozen", "more", "freed", "new", "partial"})
        finally:
            tmp.cleanup()


class Step12SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalintegrity.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalintegrity.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalintegrity.py").read_text(encoding="utf-8")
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


class Step12CommandTests(unittest.TestCase):
    def run_umwayi(self, root, *argv):
        import subprocess
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(root),
                               *argv], cwd=REPO, capture_output=True, text=True)

    def test_keep_with_no_tree_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            shown = self.run_umwayi(tmp, "tree", "keep", "1.1")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertEqual(shown.stdout, "No tree yet.\n")

    def test_keep_prints_counts_and_lines_and_reads_only(self):
        tmp, root = planted_root()
        try:
            record = make_tree(["src/cart.ts"], parent_area=["src/", "db/"])
            goaltree.write(root, record)
            before = goaltree.record_path(root).read_bytes()
            shown = self.run_umwayi(root, "tree", "keep", "1.1")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertIn("keep: 1\n", shown.stdout)
            self.assertIn("add: 0\n", shown.stdout)
            self.assertIn("keep green: src/cart.test.ts", shown.stdout)
            self.assertEqual(goaltree.record_path(root).read_bytes(), before)
            self.assertFalse((root / ".umwayi" / "code-map.json").exists())
        finally:
            tmp.cleanup()

    def test_keep_refuses_a_bad_leaf_with_exit_two(self):
        tmp, root = planted_root()
        try:
            record = make_tree(["src/cart.ts"], parent_area=["src/", "db/"])
            goaltree.write(root, record)
            shown = self.run_umwayi(root, "tree", "keep", "1")
            self.assertEqual(shown.returncode, 2, shown.stderr)
            self.assertEqual(shown.stdout, "")
            self.assertIn("not a leaf", shown.stderr)
        finally:
            tmp.cleanup()


class Step12LargeMapTests(unittest.TestCase):
    def test_integrity_runs_fast_on_this_repository_map(self):
        code_map = codemap.build(REPO)
        record = goaltree.new_tree("keep", "Keep the checks",
                                   "Name what keeps holding for one leaf.",
                                   ["docs/", "umwayi/goalintegrity.py"], TODAY)
        record = goaltree.add_child(record, "1", "Read the page",
                                    "Read the page of limits.", ["docs/"],
                                    checks=["python3"])
        start = time.monotonic()
        found = goalintegrity.integrity(record, "1.1", code_map)
        lines = goalintegrity.checks_line(found)
        elapsed = time.monotonic() - start
        self.assertTrue(found["keep"] or found["frozen"])
        self.assertLessEqual(len("\n".join(lines).encode("utf-8")),
                             goalintegrity.MAX_PROMPT_BYTES)
        self.assertLess(elapsed, 10)


class Step12UncappedTests(unittest.TestCase):
    def test_uncapped_map_keeps_every_test_of_a_cut_file(self):
        tmp, root = planted_root()
        try:
            names = ["t%02d.test.ts" % n for n in range(5)]
            mapping = {"src/cart.ts": names}
            test_map = Path(root) / "test-map.json"
            test_map.write_text(json.dumps(mapping), encoding="utf-8")
            capped = codemap.build(root, test_map=test_map, max_tests=2)
            full = codemap.build(root, test_map=test_map, max_tests=None)
            entry_capped = {e["path"]: e for a in capped["areas"] for e in a["files"]}["src/cart.ts"]
            entry_full = {e["path"]: e for a in full["areas"] for e in a["files"]}["src/cart.ts"]
            self.assertEqual(entry_capped["tests"], sorted(names)[:2])
            self.assertEqual(entry_capped["tests_total"], 5)
            self.assertEqual(entry_full["tests"], sorted(names))
            self.assertEqual(entry_full["tests_total"], len(entry_full["tests"]))
            found_capped = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", capped)
            found_full = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", full)
            self.assertEqual(len(found_capped["keep"]), 2)
            self.assertEqual(found_capped["more"], 3)
            self.assertEqual(found_full["keep"], sorted(names))
            self.assertEqual(found_full["more"], 0)
            self.assertEqual(found_full["partial"], [])
        finally:
            tmp.cleanup()

    def test_uncapped_map_matches_the_cap_below_the_cap(self):
        tmp, root = planted_root()
        try:
            capped = codemap.build(root)
            full = codemap.build(root, max_tests=None)
            by_capped = {e["path"]: e for a in capped["areas"] for e in a["files"]}
            by_full = {e["path"]: e for a in full["areas"] for e in a["files"]}
            self.assertEqual(set(by_capped), set(by_full))
            for path, entry in by_capped.items():
                if entry["tests_total"] < codemap.MAX_TESTS:
                    self.assertEqual(by_full[path]["tests"], entry["tests"], path)
                    self.assertEqual(by_full[path]["tests_total"], entry["tests_total"], path)
        finally:
            tmp.cleanup()


class Step12PartialTests(unittest.TestCase):
    def test_partial_lists_the_cut_file_and_the_line_says_so_once(self):
        tmp, root = planted_root()
        try:
            mapping = {"src/cart.ts": ["t%02d.test.ts" % n for n in range(15)]}
            test_map = Path(root) / "test-map.json"
            test_map.write_text(json.dumps(mapping), encoding="utf-8")
            code_map = codemap.build(root, test_map=test_map)
            found = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", code_map)
            self.assertEqual(found["partial"], ["src/cart.ts"])
            lines = goalintegrity.checks_line(found)
            notes = [line for line in lines if line == goalintegrity.PARTIAL_NOTE]
            self.assertEqual(len(notes), 1)
            uncapped = codemap.build(root, test_map=test_map, max_tests=None)
            plain = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", uncapped)
            self.assertEqual(plain["partial"], [])
            self.assertNotIn(goalintegrity.PARTIAL_NOTE, goalintegrity.checks_line(plain))
        finally:
            tmp.cleanup()


class Step12AlwaysTests(unittest.TestCase):
    def test_always_tests_lead_keep_and_are_never_frozen(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            guards = ["go/shop_test.go", "src/mention.test.ts"]
            found = goalintegrity.integrity(make_tree(["src/cart.ts"]), "1.1", code_map,
                                            always=guards)
            self.assertEqual(found["keep"][:2], sorted(guards))
            self.assertIn("src/cart.test.ts", found["keep"])
            for guard in guards:
                self.assertNotIn(guard, found["frozen"])
        finally:
            tmp.cleanup()

    def test_a_bad_always_path_gives_the_word_always(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            tree = make_tree(["src/cart.ts"])
            for bad in (["no/such.test.ts"], ["src/cart.ts"]):
                with self.assertRaises(IntegrityError) as cm:
                    goalintegrity.integrity(tree, "1.1", code_map, always=bad)
                self.assertEqual(cm.exception.word, "always")
                self.assertEqual(str(cm.exception), goalintegrity.LINES["always"])
                self.assertEqual(str(cm.exception), goalintegrity.fixed_line("always"))
            self.assertIn("always", goalintegrity.WORDS)
        finally:
            tmp.cleanup()


class Step12AlwaysCommandTests(unittest.TestCase):
    def run_umwayi(self, root, *argv):
        import subprocess
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(root),
                               *argv], cwd=REPO, capture_output=True, text=True)

    def test_cli_passes_always(self):
        tmp, root = planted_root()
        try:
            record = make_tree(["src/cart.ts"], parent_area=["src/", "db/"])
            goaltree.write(root, record)
            shown = self.run_umwayi(root, "tree", "keep", "1.1",
                                    "--always", "src/mention.test.ts",
                                    "--always", "go/shop_test.go")
            self.assertEqual(shown.returncode, 0, shown.stderr)
            keep_line = next(line for line in shown.stdout.splitlines()
                             if line.startswith("keep green:"))
            self.assertTrue(keep_line.index("go/shop_test.go")
                            < keep_line.index("src/cart.test.ts"))
            self.assertTrue(keep_line.index("src/mention.test.ts")
                            < keep_line.index("src/cart.test.ts"))
            frozen_line = next(line for line in shown.stdout.splitlines()
                               if line.startswith("frozen:"))
            self.assertNotIn("src/mention.test.ts", frozen_line)
            bad = self.run_umwayi(root, "tree", "keep", "1.1",
                                  "--always", "no/such.test.ts")
            self.assertEqual(bad.returncode, 2, bad.stderr)
            self.assertIn("always", bad.stderr)
        finally:
            tmp.cleanup()


class Step12RealMapTests(unittest.TestCase):
    def test_uncapped_real_map_keep_holds_every_named_test(self):
        code_map = codemap.build(REPO, max_tests=None)
        by_path = {e["path"]: e for a in code_map["areas"] for e in a["files"]}
        target = "umwayi/goalrun.py"
        self.assertIn(target, by_path)
        self.assertGreaterEqual(len(by_path[target]["tests"]), 40)
        self.assertEqual(by_path[target]["tests_total"], len(by_path[target]["tests"]))
        record = goaltree.new_tree("keep", "Keep the checks",
                                   "Name what keeps holding for one leaf.",
                                   ["umwayi/"], TODAY)
        record = goaltree.add_child(record, "1", "Read the page",
                                    "Hold every guard.", [target],
                                    checks=["python3"])
        start = time.monotonic()
        found = goalintegrity.integrity(record, "1.1", code_map)
        lines = goalintegrity.checks_line(found)
        elapsed = time.monotonic() - start
        self.assertEqual(found["keep"], sorted(by_path[target]["tests"]))
        self.assertEqual(found["partial"], [])
        self.assertLessEqual(len("\n".join(lines).encode("utf-8")),
                             goalintegrity.MAX_PROMPT_BYTES)
        self.assertLess(elapsed, 10)


if __name__ == "__main__":
    main = unittest.main
    main()
