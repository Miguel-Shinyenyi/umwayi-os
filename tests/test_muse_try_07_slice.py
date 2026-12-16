"""Muse try 7, step 2: the judge reads a slice of the code map.

Step 1 (the map itself) is owned by tests/test_muse_try_07.py; this
module proves step 2 (umwayi/codeslice.py) on a small planted project
that is not Python and on a large made up record.
"""

import ast
import sys
import tempfile
import unittest
from pathlib import Path

from umwayi import codeslice
from umwayi import goalpacket

from tests.planted import add_rules_file, make_planted_project

REPO = Path(__file__).resolve().parents[1]


def planted():
    return {
        "version": 1,
        "made": "2026-12-10",
        "rules_as": None,
        "rules_file": True,
        "areas": [
            {"area": "db",
             "files": [{"path": "db/schema.sql", "lang": "sql", "bytes": 800,
                        "lines": 40, "tests": [], "tests_how": "none",
                        "rules": "no"}]},
            {"area": "public",
             "files": [{"path": "public/index.html", "lang": "html", "bytes": 500,
                        "lines": 20, "tests": [], "tests_how": "none",
                        "rules": "yes"}]},
            {"area": "src",
             "files": [
                 {"path": "src/app.ts", "lang": "ts", "bytes": 2400,
                  "lines": 120, "tests": ["src/app.test.ts"], "tests_how": "names",
                  "rules": "ask"},
                 {"path": "src/cart.ts", "lang": "ts", "bytes": 1800,
                  "lines": 90, "tests": ["src/cart.test.ts"], "tests_how": "names",
                  "rules": "ask"},
                 {"path": "src/cart.test.ts", "lang": "ts", "bytes": 900,
                  "lines": 45, "tests": [], "tests_how": "none",
                  "rules": "ask"}]},
        ],
        "skipped": [],
    }


def marked_record():
    def entry(path, rules):
        return {"path": path, "lang": "py", "bytes": 100, "lines": 10,
                "tests": [], "tests_how": "none", "rules": rules}
    return {
        "version": 1,
        "made": "2026-12-10",
        "rules_as": "ann",
        "rules_file": True,
        "areas": [
            {"area": "a",
             "files": [entry("a/one.py", "yes")]},
            {"area": "a/deep",
             "files": [entry("a/deep/keep.py", "yes"),
                       entry("a/deep/hold.py", "ask"),
                       entry("a/deep/shut.py", "no")]},
        ],
        "skipped": [],
    }


def large_record(nareas=400, nfiles=50):
    areas = []
    for a in range(nareas):
        name = "d%03d" % a
        files = []
        for f in range(nfiles):
            path = "%s/f%03d.ts" % (name, f)
            files.append({"path": path, "lang": "ts", "bytes": 100 + f,
                          "lines": 10 + f,
                          "tests": ["%s/f%03d.t1.ts" % (name, f),
                                    "%s/f%03d.t2.ts" % (name, f)],
                          "tests_how": "names"})
        areas.append({"area": name, "files": files, "rules": "yes"})
    return {"version": 1, "made": "2026-12-10", "rules_file": False,
            "areas": areas, "skipped": []}


def byte_len(text):
    return len(text.encode("utf-8"))


class Step02SliceTests(unittest.TestCase):
    def test_a_slice_of_one_folder_holds_only_its_areas(self):
        text, left_out = codeslice.slice_text(planted(), ["src"])
        self.assertIn("1 area, 3 files", text)
        self.assertIn("area src: 3 files", text)
        self.assertIn("src/app.ts (ts, 120 lines, tests: src/app.test.ts)", text)
        self.assertIn("src/cart.test.ts (ts, 45 lines, no test found)", text)
        self.assertNotIn("asks first", text)
        self.assertNotIn("db/schema.sql", text)
        self.assertNotIn("public/index.html", text)
        self.assertEqual(left_out, [])

    def test_a_file_path_selects_one_file(self):
        text, left_out = codeslice.slice_text(planted(), ["src/cart.ts"])
        self.assertIn("1 area, 1 file", text)
        self.assertIn("area src: 1 file", text)
        self.assertIn("src/cart.ts (ts, 90 lines, tests: src/cart.test.ts)", text)
        self.assertNotIn("asks first", text)
        self.assertNotIn("src/app.ts (", text)
        self.assertEqual(left_out, [])

    def test_a_record_with_no_areas_gives_a_head_and_no_error(self):
        record = {"version": 1, "made": "2026-12-10", "rules_file": False,
                  "areas": [], "skipped": []}
        text, left_out = codeslice.slice_text(record, ["."])
        self.assertEqual(text, "code map slice: 0 areas, 0 files "
                               "(map 2026-12-10, no builder named)")
        self.assertEqual(left_out, [])

    def test_the_same_input_gives_the_same_text(self):
        record = large_record()
        first = codeslice.slice_text(record, ["."], limit=20000)
        second = codeslice.slice_text(record, ["."], limit=20000)
        self.assertEqual(first, second)
        third = codeslice.slice_text(planted(), ["src"])
        fourth = codeslice.slice_text(planted(), ["src"])
        self.assertEqual(third, fourth)

    def test_the_slice_keeps_the_order_of_the_record(self):
        text, _ = codeslice.slice_text(planted(), ["."])
        self.assertLess(text.index("area db:"), text.index("area public:"))
        self.assertLess(text.index("area public:"), text.index("area src:"))
        self.assertLess(text.index("src/app.ts"), text.index("src/cart.ts (ts"))


class Step02FolderClaimTests(unittest.TestCase):
    def test_a_claimed_folder_takes_the_areas_under_it(self):
        text, left_out = codeslice.slice_text(marked_record(), ["a"])
        self.assertIn("2 areas, 4 files", text)
        self.assertIn("area a: 1 file", text)
        self.assertIn("area a/deep: 3 files", text)
        self.assertIn("a/one.py (", text)
        self.assertIn("a/deep/shut.py (", text)
        self.assertEqual(left_out, [])

    def test_a_claim_with_a_closing_slash_means_the_same(self):
        plain = codeslice.slice_text(marked_record(), ["a"])
        slashed = codeslice.slice_text(marked_record(), ["a/"])
        self.assertEqual(plain, slashed)

    def test_a_file_claim_takes_only_that_file(self):
        text, left_out = codeslice.slice_text(marked_record(), ["a/deep/shut.py"])
        self.assertIn("1 area, 1 file", text)
        self.assertIn("area a/deep: 1 file", text)
        self.assertIn("a/deep/shut.py (py, 10 lines, no test found, owner only)", text)
        self.assertNotIn("a/deep/keep.py (", text)
        self.assertNotIn("a/deep/hold.py (", text)
        self.assertEqual(left_out, [])


class Step02RulesMarkTests(unittest.TestCase):
    def test_file_lines_name_the_mark_in_plain_words(self):
        text, _left_out = codeslice.slice_text(marked_record(), ["a/deep"])
        shut = [line for line in text.split("\n") if line.startswith("a/deep/shut.py")]
        hold = [line for line in text.split("\n") if line.startswith("a/deep/hold.py")]
        keep = [line for line in text.split("\n") if line.startswith("a/deep/keep.py")]
        self.assertEqual(len(shut), 1)
        self.assertIn("owner only", shut[0])
        self.assertEqual(len(hold), 1)
        self.assertIn("asks first", hold[0])
        self.assertEqual(len(keep), 1)
        self.assertNotIn("owner only", keep[0])
        self.assertNotIn("asks first", keep[0])

    def test_a_folded_line_counts_its_no_and_ask_files(self):
        text, left_out = codeslice.slice_text(marked_record(), ["."], limit=300)
        self.assertIn("area a/deep: 3 files, 30 lines folded, 1 owner only, 1 asks first", text)
        self.assertIn("area a/deep: 3 files folded", left_out)

    def test_the_head_line_counts_the_marks_for_the_named_builder(self):
        text, _left_out = codeslice.slice_text(marked_record(), ["a/deep"])
        head = text.split("\n")[0]
        self.assertIn("rules for ann", head)
        self.assertIn("1 owner only", head)
        self.assertIn("1 asks first", head)

    def test_the_head_line_says_when_no_builder_is_named(self):
        text, _left_out = codeslice.slice_text(planted(), ["src"])
        head = text.split("\n")[0]
        self.assertIn("no builder named", head)
        self.assertNotIn("owner only", head)
        self.assertNotIn("asks first", head)

    def test_a_no_file_survives_a_cut_that_drops_other_lines(self):
        text, left_out = codeslice.slice_text(marked_record(), ["a/deep"], limit=250)
        self.assertLessEqual(byte_len(text), 250)
        self.assertIn("a/deep/shut.py (py, 10 lines, no test found, owner only)", text)
        self.assertNotIn("a/deep/keep.py (", text)
        self.assertNotIn("a/deep/hold.py (", text)
        self.assertEqual(left_out, ["file a/deep/keep.py left out",
                                    "file a/deep/hold.py left out"])
        head = text.split("\n")[0]
        self.assertIn("1 owner only", head)
        self.assertIn("1 asks first", head)


class Step02LimitTests(unittest.TestCase):
    def test_the_text_never_passes_the_limit(self):
        record = large_record()
        for limit in (2000, 20000, codeslice.DEFAULT_SLICE_LIMIT):
            text, _left_out = codeslice.slice_text(record, ["."], limit=limit)
            self.assertLessEqual(byte_len(text), limit, limit)

    def test_the_default_comes_from_the_plan_context_constant(self):
        self.assertEqual(codeslice.DEFAULT_SLICE_LIMIT,
                         goalpacket.MAX_CONTEXT_BYTES // codeslice.SLICE_SHARE)

    def test_left_out_names_what_was_cut_and_ends_the_text(self):
        record = large_record(nareas=4, nfiles=6)
        text, left_out = codeslice.slice_text(record, ["."], limit=1200)
        self.assertEqual(left_out, ["tests shortened to counts in 24 files",
                                    "area d000: 6 files folded"])
        self.assertEqual(text.split("\n")[-len(left_out):], left_out)

    def test_a_long_left_out_is_capped_so_the_text_still_fits(self):
        record = large_record()
        text, left_out = codeslice.slice_text(record, ["."], limit=2000)
        self.assertGreater(len(left_out), 100)
        self.assertIn("more trims", text.split("\n")[-1])
        self.assertLessEqual(byte_len(text), 2000)

    def test_the_cut_order_is_tests_then_folds_then_drops(self):
        record = large_record(nareas=6, nfiles=8)
        _text, left_out = codeslice.slice_text(record, ["."], limit=300)
        kinds = []
        for line in left_out:
            if line.startswith("tests shortened"):
                kinds.append("tests")
            elif line.endswith("folded"):
                kinds.append("fold")
            elif line.endswith("left out"):
                kinds.append("drop")
            else:
                kinds.append("other: " + line)
        self.assertEqual(kinds[0], "tests")
        self.assertIn("fold", kinds)
        self.assertIn("drop", kinds)
        first_drop = kinds.index("drop")
        self.assertTrue(all(k == "fold" for k in kinds[1:first_drop]))
        self.assertTrue(all(k == "drop" for k in kinds[first_drop:]))

    def test_dropped_areas_go_deepest_and_largest_first(self):
        record = {"version": 1, "made": "2026-12-10", "rules_file": False,
                  "areas": [
                      {"area": "a", "files": [
                          {"path": "a/1.ts", "lang": "ts", "bytes": 10, "lines": 5,
                           "tests": [], "tests_how": "none"}], "rules": "yes"},
                      {"area": "a/deep", "files": [
                          {"path": "a/deep/1.ts", "lang": "ts", "bytes": 10, "lines": 5,
                           "tests": [], "tests_how": "none"},
                          {"path": "a/deep/2.ts", "lang": "ts", "bytes": 10, "lines": 5,
                           "tests": [], "tests_how": "none"}], "rules": "yes"},
                      {"area": "b", "files": [
                          {"path": "b/1.ts", "lang": "ts", "bytes": 10, "lines": 5,
                           "tests": [], "tests_how": "none"}], "rules": "yes"},
                  ],
                  "skipped": []}
        text, left_out = codeslice.slice_text(record, ["."], limit=200)
        drops = [line for line in left_out if line.endswith("left out")]
        self.assertTrue(drops)
        self.assertTrue(drops[0].startswith("area a/deep:"))
        self.assertLessEqual(byte_len(text), 200)


class Step02EscapeTests(unittest.TestCase):
    def test_a_path_with_a_line_break_is_escaped(self):
        record = planted()
        bad = {"path": "src/bad\nname.ts", "lang": "ts", "bytes": 10,
               "lines": 5, "tests": [], "tests_how": "none"}
        record["areas"][2]["files"].append(bad)
        text, _ = codeslice.slice_text(record, ["src"])
        self.assertIn("src/bad\\nname.ts", text)
        self.assertNotIn("src/bad\nname.ts", text)

    def test_a_path_with_a_control_character_is_escaped(self):
        record = planted()
        bad = {"path": "src/ba\x01d.ts", "lang": "ts", "bytes": 10,
               "lines": 5, "tests": [], "tests_how": "none"}
        record["areas"][2]["files"].append(bad)
        text, _ = codeslice.slice_text(record, ["src"])
        self.assertIn("src/ba\\u0001d.ts", text)

    def test_every_line_is_cut_at_the_fixed_width(self):
        record = planted()
        long_path = "src/" + "x" * 300 + ".ts"
        record["areas"][2]["files"].append(
            {"path": long_path, "lang": "ts", "bytes": 10, "lines": 5,
             "tests": [], "tests_how": "none"})
        text, _ = codeslice.slice_text(record, ["."])
        for line in text.split("\n"):
            self.assertLessEqual(len(line), codeslice.LINE_WIDTH)


class Step02ForGoalTests(unittest.TestCase):
    def test_for_goal_shows_the_claimed_area_in_full(self):
        text, _left_out = codeslice.for_goal(
            planted(), {"folders": ["src"], "files": []})
        self.assertIn("area src: 3 files", text)
        self.assertIn("src/app.ts (ts, 120 lines, tests: src/app.test.ts)", text)
        self.assertIn("src/cart.ts (ts, 90 lines, tests: src/cart.test.ts)", text)
        self.assertNotIn("asks first", text)

    def test_for_goal_shows_siblings_in_one_line_each(self):
        text, _left_out = codeslice.for_goal(
            planted(), {"folders": [], "files": ["src/cart.ts"]})
        self.assertIn("src/cart.ts (ts, 90 lines, tests: src/cart.test.ts)", text)
        self.assertNotIn("asks first", text)
        self.assertNotIn("src/app.ts (", text)
        self.assertIn("sibling db: 1 file, 40 lines", text)
        self.assertIn("sibling public: 1 file, 20 lines", text)

    def test_for_goal_stays_within_the_limit(self):
        record = large_record(nareas=40, nfiles=20)
        text, _left_out = codeslice.for_goal(
            record, {"folders": ["d007"], "files": ["d008/f000.ts"]})
        self.assertLessEqual(byte_len(text), codeslice.DEFAULT_SLICE_LIMIT)
        self.assertIn("area d007:", text)


class Step02SourceTests(unittest.TestCase):
    def test_the_source_holds_no_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "codeslice.py").read_text(encoding="utf-8")
        for word in ("umwayi/", "deploy/", "tools/", "tests/goal"):
            self.assertNotIn(word, source)

    def test_the_default_limit_is_read_from_the_plan_constant(self):
        source = (REPO / "umwayi" / "codeslice.py").read_text(encoding="utf-8")
        self.assertIn("MAX_CONTEXT_BYTES", source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "codeslice.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_itself(self):
        source = (REPO / "umwayi" / "codeslice.py").read_text(encoding="utf-8")
        std = set(sys.stdlib_module_names)
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                self.assertTrue(top in std or top == "umwayi", name)


def planted_root(test):
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    return make_planted_project(Path(tmp.name) / "planted")


class Step02LiveMapTests(unittest.TestCase):
    def test_slice_of_a_real_map_built_on_the_planted_project(self):
        import umwayi.codemap as codemap
        record = codemap.build(str(planted_root(self)))
        self.assertTrue(record["areas"])
        self.assertIsNone(record["rules_as"])
        text, left_out = codeslice.slice_text(record, ["src"])
        self.assertTrue(text.startswith("code map slice:"))
        self.assertLessEqual(byte_len(text), codeslice.DEFAULT_SLICE_LIMIT)
        self.assertIn("src/cart.ts", text)
        self.assertNotIn("db/schema.sql", text)
        self.assertIn("no builder named", text)
        self.assertEqual(left_out, [])

    def test_slice_of_a_real_map_shows_the_file_rules_marks(self):
        import umwayi.codemap as codemap
        root = planted_root(self)
        add_rules_file(root)
        record = codemap.build(str(root))
        record["rules_as"] = "ann"
        text, _left_out = codeslice.slice_text(record, ["db"])
        self.assertIn("db/schema.sql", text)
        self.assertIn("asks first", text)


class Step02AsksFirstGateTests(unittest.TestCase):
    def test_planted_project_with_no_rules_shows_no_marks(self):
        import umwayi.codemap as codemap
        record = codemap.build(str(planted_root(self)))
        self.assertFalse(record["rules_file"])
        self.assertIsNone(record["rules_as"])
        text, _left_out = codeslice.slice_text(record, ["db"])
        self.assertIn("db/schema.sql (sql, 4 lines, no test found)", text)
        self.assertNotIn("asks first", text)
        self.assertNotIn("owner only", text)
        full, _ = codeslice.slice_text(record, ["."])
        self.assertNotIn("asks first", full)
        self.assertNotIn("owner only", full)

    def test_repo_slice_with_builder_keeps_the_old_bytes(self):
        import umwayi.codemap as codemap
        record = codemap.build(str(REPO))
        self.assertTrue(record["rules_file"])
        live, _ = codeslice.slice_text(record, ["adapters/__init__.py"])
        self.assertNotIn("asks first", live)
        record["rules_as"] = "ann"
        text, _left_out = codeslice.slice_text(record, ["adapters/__init__.py"])
        self.assertIn(
            "adapters/__init__.py (py, 1 line, "
            "tests: tests/test_muse_try_07_slice.py, asks first)", text)
        head = text.split("\n")[0]
        self.assertIn("rules for ann", head)
        self.assertIn("0 owner only", head)
        self.assertIn("1 asks first", head)

    def test_rules_file_plus_builder_keeps_both_marks(self):
        text, _left_out = codeslice.slice_text(marked_record(), ["a/deep"])
        self.assertIn(
            "a/deep/shut.py (py, 10 lines, no test found, owner only)", text)
        self.assertIn(
            "a/deep/hold.py (py, 10 lines, no test found, asks first)", text)
        head = text.split("\n")[0]
        self.assertIn("1 owner only", head)
        self.assertIn("1 asks first", head)
        folded, _ = codeslice.slice_text(marked_record(), ["."], limit=300)
        self.assertIn("1 owner only, 1 asks first", folded)

    def test_proven_prompt_for_db_holds_no_asks_first(self):
        import umwayi.codemap as codemap
        from umwayi import goalproven
        root = planted_root(self)
        record = codemap.build(str(root))
        sliced, _ = codeslice.slice_text(record, ["db"])
        exc = codeslice.excerpt_text(str(root), record, ["db"])
        prompt = goalproven.proven_prompt("db", sliced, "nonce0001", excerpts=exc)
        self.assertNotIn("asks first", prompt)
        self.assertIn("db/schema.sql", prompt)
        add_rules_file(root)
        record2 = codemap.build(str(root))
        sliced2, _ = codeslice.slice_text(record2, ["db"])
        exc2 = codeslice.excerpt_text(str(root), record2, ["db"])
        prompt2 = goalproven.proven_prompt("db", sliced2, "nonce0002", excerpts=exc2)
        self.assertNotIn("asks first", prompt2)


if __name__ == "__main__":
    unittest.main()
