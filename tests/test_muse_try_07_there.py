"""Muse try 7, step 5 (2026-12-15): are we there yet.

`umwayi/goalthere.py` reads one row per bullet or numbered line under
`Where this ends`, asks the panel once for yes, partly or no with proof
in the project, and returns the record of the lines met, the lines not
met and the proof. A yes with no proof counts as no. When every row is
met with proof the record says so in one line and has no not_met, so
the caller adds no node.

These tests run on a planted web project (a shop front and a store
base, no Python and no umwayi-os names) with a real map from
`codemap.build`, and on this repository own map with a fixture copy of
a goal root file, never on Python files of this repository except
through the map. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import codemap, goalthere  # noqa: E402

TODAY = "2026-12-15"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")

SHOP_GOAL = (
    "# Harbour Shop\n"
    "\n"
    "A small web shop with a front and a store.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "- The front lists goods for sale.\n"
    "- The till counts the goods bought.\n"
    "1. The store keeps the goods dry.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
    "\n"
    "## Shop front\n"
    "\n"
    "The web front of the shop.\n"
)

REAL_COPY = (
    "# Corner Shop\n"
    "\n"
    "A corner shop site and its store, kept as a fixture copy of a goal root file.\n"
    "\n"
    "## Where this ends\n"
    "\n"
    "- The short README stays short and linked.\n"
    "- The rules file still answers a builder write.\n"
    "\n"
    "## Current module\n"
    "\n"
    "Shop front\n"
)


def planted_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, make_planted_project(Path(tmp.name) / "planted")


def panel_answer(lines):
    """A made up panel: it answers with `lines`, one per row, after thinking."""
    def ask(prompt):
        ask.prompts.append(prompt)
        return "some thinking first.\n" + "\n".join(lines)
    ask.prompts = []
    return ask


class Step05RowsTests(unittest.TestCase):
    def test_bullets_and_a_numbered_line_are_one_row_each(self):
        self.assertEqual(goalthere.end_lines(SHOP_GOAL),
                         ["The front lists goods for sale.",
                          "The till counts the goods bought.",
                          "The store keeps the goods dry."])

    def test_rows_stop_at_forty_and_are_cut_to_a_fixed_length(self):
        body = "\n".join("- row %d with a long tail %s" % (n, "x" * 300) for n in range(45))
        text = "# Shop\n\n## Where this ends\n\n%s\n" % body
        rows = goalthere.end_lines(text)
        self.assertEqual(len(rows), 40)
        for row in rows:
            self.assertLessEqual(len(row), goalthere.ROW_MAX)

    def test_no_part_or_no_rows_is_no_rows(self):
        self.assertEqual(goalthere.end_lines("# Shop\n\nNo end part here.\n"), [])
        self.assertEqual(goalthere.end_lines("# Shop\n\n## Where this ends\n\nJust prose.\n"), [])

    def test_the_part_read_is_the_one_the_main_goal_reader_finds(self):
        from deploy import maingoal
        texts = [SHOP_GOAL, REAL_COPY,
                 "# Shop\n\n## WHERE this ENDS\n\n- Row one.\n\n## Next\n\n- Other.\n",
                 "# Shop\n\n  ## Where this ends\n\n- Indented is no heading.\n",
                 "# Shop\n\n## Where this ends\n\n- Row.\n\n### Kept sub part\n\n- Still in.\n"]
        for text in texts:
            with self.subTest(text=text[:40]):
                found = maingoal._END.search(text)
                if found is None:
                    self.assertEqual(goalthere._section(text), "")
                    continue
                rest = text[found.end():]
                later = maingoal._NEXT.search(rest)
                want = rest[:later.start()] if later else rest
                self.assertEqual(goalthere._section(text).strip("\n"), want.strip("\n"))

    def test_the_part_reader_holds_no_copied_pattern(self):
        source = (REPO / "umwayi" / "goalthere.py").read_text(encoding="utf-8")
        self.assertNotIn("re.compile", source)
        self.assertNotIn("import re", source)


class Step05YesProofTests(unittest.TestCase):
    def test_a_yes_with_a_file_of_the_map_is_met(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            reply = panel_answer(["row 1|yes|src/cart.ts|src/cart.test.ts|the front lists goods",
                                  "row 2|no|||not counted yet",
                                  "row 3|no|||the store is damp"])
            record = goalthere.there(SHOP_GOAL, code_map, reply)
            self.assertEqual(record["met"], ["The front lists goods for sale."])
            self.assertEqual(record["not_met"], ["The till counts the goods bought.",
                                                 "The store keeps the goods dry."])
            self.assertEqual(record["downgraded"], 0)
            self.assertEqual(len(reply.prompts), 1)
        finally:
            tmp.cleanup()

    def test_a_yes_with_no_file_is_recorded_as_no(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            fake = panel_answer(["row 1|yes||npm test|lists goods but names no file",
                                 "row 2|no|||not counted yet",
                                 "row 3|no|||the store is damp"])
            found = goalthere.parse_there(fake("prompt without a nonce"), "zzz", rows, code_map)
            self.assertEqual(found["met"], [])
            self.assertIn("The front lists goods for sale.", found["not_met"])
            self.assertEqual(found["proof"][0]["verdict"], "no")
            self.assertEqual(found["downgraded"], 1)
        finally:
            tmp.cleanup()

    def test_a_yes_naming_a_file_that_is_not_in_the_map_is_no(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            fake = panel_answer(["row 1|yes|no/such/file.ts|npm test|names a file the map never saw",
                                 "row 2|no|||not counted yet",
                                 "row 3|no|||the store is damp"])
            found = goalthere.parse_there(fake("prompt without a nonce"), "zzz", rows, code_map)
            self.assertEqual(found["met"], [])
            self.assertEqual(found["proof"][0]["verdict"], "no")
            self.assertEqual(found["downgraded"], 1)
        finally:
            tmp.cleanup()

    def test_an_unreadable_row_counts_as_no_and_is_not_downgraded(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            found = goalthere.parse_there("garbage with no answer lines", "zzz", rows, code_map)
            self.assertEqual(found["met"], [])
            self.assertEqual(found["not_met"], rows)
            self.assertEqual(found["downgraded"], 0)
        finally:
            tmp.cleanup()


class Step05PartlyTests(unittest.TestCase):
    def test_a_partly_with_no_proof_stays_partly_but_is_listed_unproven(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            fake = panel_answer(["row 1|no|||not listed yet",
                                 "row 2|partly|||the till half counts",
                                 "row 3|no|||the store is damp"])
            found = goalthere.parse_there(fake("prompt"), "zzz", rows, code_map)
            self.assertEqual(found["proof"][1]["verdict"], "partly")
            self.assertTrue(found["proof"][1]["unproven"])
            self.assertIn("The till counts the goods bought.", found["not_met"])
            self.assertEqual(found["downgraded"], 0)
        finally:
            tmp.cleanup()

    def test_a_partly_with_a_check_is_not_unproven(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            fake = panel_answer(["row 1|no|||not listed yet",
                                 "row 2|partly||npm test|the till half counts",
                                 "row 3|no|||the store is damp"])
            found = goalthere.parse_there(fake("prompt"), "zzz", rows, code_map)
            self.assertEqual(found["proof"][1]["verdict"], "partly")
            self.assertFalse(found["proof"][1]["unproven"])
        finally:
            tmp.cleanup()


class Step05AllMetTests(unittest.TestCase):
    def test_all_met_says_the_one_line_and_has_no_not_met(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            fake = panel_answer(["row 1|yes|src/cart.ts|src/cart.test.ts|the front lists goods",
                                 "row 2|yes|db/schema.sql|psql|the till counts goods",
                                 "row 3|yes|db/migrate.sql|psql|the store keeps goods"])
            record = goalthere.there(SHOP_GOAL, code_map, fake)
            self.assertEqual(record["met"], goalthere.end_lines(SHOP_GOAL))
            self.assertNotIn("not_met", record)
            self.assertEqual(record["downgraded"], 0)
            self.assertIn("All 3 row(s)", record["line"])
            self.assertIn("no node is added", record["line"])
            self.assertEqual(len(record["line"].splitlines()), 1)
        finally:
            tmp.cleanup()

    def test_a_panel_that_raises_counts_every_row_as_no(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            def ask(prompt):
                raise TimeoutError("the panel timed out")
            record = goalthere.there(SHOP_GOAL, code_map, ask)
            self.assertEqual(record["met"], [])
            self.assertEqual(record["not_met"], goalthere.end_lines(SHOP_GOAL))
            self.assertIn("not_met", record)
        finally:
            tmp.cleanup()


class Step05PromptTests(unittest.TestCase):
    def test_the_prompt_carries_rows_and_slice_as_nonce_data(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            prompt = goalthere.there_prompt(rows, code_map, "n0nce")
            self.assertIn("row N|yes or partly or no|proof path|proof test or command|one line", prompt)
            self.assertIn("Nonce: n0nce", prompt)
            self.assertIn("The front lists goods for sale.", prompt)
            self.assertIn("data n0nce", prompt)
            self.assertIn("end n0nce", prompt)
            self.assertLessEqual(len(prompt.encode("utf-8")), 60000)
        finally:
            tmp.cleanup()

    def test_an_echoed_prompt_never_parses_as_an_answer(self):
        tmp, root = planted_root()
        try:
            code_map = codemap.build(root)
            rows = goalthere.end_lines(SHOP_GOAL)
            prompt = goalthere.there_prompt(rows, code_map, "n0nce")
            echo = prompt + "\nrow 1|yes|src/cart.ts|x|echoed\n"
            reply = echo + "Nonce: n0nce\nrow 1|no|||not listed yet\nrow 2|no|||x\nrow 3|no|||y\n"
            found = goalthere.parse_there(reply, "n0nce", rows, code_map)
            self.assertEqual(found["met"], [])
            self.assertEqual(found["proof"][0]["verdict"], "no")
        finally:
            tmp.cleanup()


class Step05RealMapTests(unittest.TestCase):
    def test_this_repository_map_with_a_fixture_copy_of_an_end_text(self):
        code_map = codemap.build(REPO)
        files = {e["path"] for a in code_map["areas"] for e in a["files"]}
        self.assertIn("README.md", files)
        self.assertIn("rules.yaml", files)
        rows = goalthere.end_lines(REAL_COPY)
        self.assertEqual(len(rows), 2)
        fake = panel_answer(["row 1|yes|README.md|python3 -m unittest tests.test_docs|the README is short",
                             "row 2|yes|rules.yaml|python3 -m unittest tests.test_rules|the rules answer writes"])
        start = time.monotonic()
        record = goalthere.there(REAL_COPY, code_map, fake)
        elapsed = time.monotonic() - start
        self.assertEqual(record["met"], rows)
        self.assertNotIn("not_met", record)
        self.assertIn("no node is added", record["line"])
        self.assertLess(elapsed, 20)


class Step05SourceTests(unittest.TestCase):
    def test_the_source_holds_no_name_or_path_of_the_host_project(self):
        source = (REPO / "umwayi" / "goalthere.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_the_source_names_no_git_command_word_as_a_string(self):
        source = (REPO / "umwayi" / "goalthere.py").read_text(encoding="utf-8")
        for word in ("branch", "checkout", "merge", "rebase"):
            self.assertNotIn(word, source)

    def test_the_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goalthere.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_the_module_imports_only_the_standard_library_and_umwayi(self):
        source = (REPO / "umwayi" / "goalthere.py").read_text(encoding="utf-8")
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
