"""G-0687g (Q-1373, Q-1372). Fakes only: no network, no subprocess, no helper.

Q-1373: open goal pull requests are looked at and merged in module order (core up), with one fixed line per decision; a pull request
whose base moved and whose CI still runs gets main merged in first.
Q-1372: `goalfiles._imports` reads JS and TS, Go and Rust imports with plain text scans, so a non-Python project gets an order."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalci, goalfiles, goalloop


def write(root, rel, text):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class MergeOrderTests(unittest.TestCase):
    ORDER = {"G-0001": ("G-0002", ["umwayi/core.py"])}  # G-0001 reads a file that G-0002 changes: G-0002 is the core

    def test_the_prerequisite_goal_merges_first_not_the_lower_number(self):
        with mock.patch.object(goalfiles, "order_map", return_value=self.ORDER):
            got = goalfiles.merge_order("r", ["G-0001", "G-0002"])
        self.assertEqual([g for g, _w in got], ["G-0002", "G-0001"])
        self.assertIn("umwayi/core.py", got[1][1])

    def test_no_dependency_is_the_goal_id_order(self):
        with mock.patch.object(goalfiles, "order_map", return_value={}):
            got = goalfiles.merge_order("r", ["G-0003", "G-0001"])
        self.assertEqual([g for g, _w in got], ["G-0001", "G-0003"])

    def test_the_loop_looks_at_the_core_pull_request_before_the_one_opened_first(self):
        mine = [("G-0001", "T-01", 5, "b1"), ("G-0002", "T-01", 6, "b2")]  # #5 was opened first
        with mock.patch.object(goalfiles, "order_map", return_value=self.ORDER):
            self.assertEqual([m[2] for m in goalci.by_merge_order("r", mine)], [6, 5])

    def test_one_fixed_line_per_decision_names_the_order_and_the_reason(self):
        mine = [("G-0001", "T-01", 5, "b1"), ("G-0002", "T-01", 6, "b2")]
        lines = []
        with mock.patch.object(goalfiles, "order_map", return_value=self.ORDER):
            goalci.merge_notes("r", mine, lambda cause, line: lines.append(line))
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("Merge order: pull request #6 of goal G-0002 merges first"), lines[0])
        self.assertTrue(lines[1].startswith("Merge order: pull request #5 of goal G-0001 waits for goal G-0002: it reads umwayi/core.py"), lines[1])

    def test_one_goal_says_nothing(self):
        lines = []
        goalci.merge_notes("r", [("G-0001", "T-01", 5, "b1")], lambda cause, line: lines.append(line))
        self.assertEqual(lines, [])


class BaseMovedTests(unittest.TestCase):
    def test_a_moved_base_with_unfinished_ci_takes_main_first(self):
        from umwayi import goalgit as gg

        ctx = types.SimpleNamespace(root="r")
        runs = [{"status": "in_progress", "conclusion": None}]
        with mock.patch.object(gg, "branch_behind_origin", return_value=True), \
                mock.patch.object(goalci, "_events", return_value=[]), \
                mock.patch("shutil.which", return_value="/fake/gh"), \
                mock.patch.object(goalci, "read_runs", return_value=runs):
            self.assertTrue(goalloop._behind_and_stuck(ctx, "G-0001", "T-01", 7, "umwayi/g-0001-t-01", "c" * 40, "o/p"))


class OtherLanguageImportTests(unittest.TestCase):
    def reads(self, root, *files):
        return goalfiles._imports(root, files)

    def test_js_and_ts_relative_imports_and_requires(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "src/a.ts", "import { x } from './b';\nimport './side.js';\nexport * from '../lib/c';\nconst d = require('./d.cjs');\n"
                                    "import React from 'react';\n")
            got = self.reads(root, "src/a.ts")
            self.assertIn("src/b.ts", got)
            self.assertIn("src/b/index.ts", got)
            self.assertIn("src/side.js", got)
            self.assertIn("lib/c.tsx", got)
            self.assertIn("src/d.cjs", got)
            self.assertFalse([p for p in got if "react" in p])
            self.assertEqual(goalfiles.overlap(sorted(got), {"src/b.ts"}), ["src/b.ts"])

    def test_go_imports_below_the_module_path(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "go.mod", "module example.com/app\n\ngo 1.22\n")
            write(root, "main.go", 'package main\n\nimport (\n\t"fmt"\n\tdb "example.com/app/internal/db"\n\t"example.com/app/pkg/util"\n)\n'
                                   'import "example.com/app/cmd/x"\n')
            got = self.reads(root, "main.go")
            self.assertEqual(got, {"internal/db/", "pkg/util/", "cmd/x/"})
            self.assertEqual(goalfiles.overlap(sorted(got), {"internal/db/conn.go"}), ["internal/db/"])

    def test_rust_mod_and_use(self):
        with tempfile.TemporaryDirectory() as root:
            write(root, "src/main.rs", "mod util;\npub mod net;\nuse crate::net::http::get;\nuse std::fs;\n")
            got = self.reads(root, "src/main.rs")
            self.assertIn("src/util.rs", got)
            self.assertIn("src/net/mod.rs", got)
            self.assertIn("src/net/http.rs", got)
            self.assertFalse([p for p in got if "fs" in p])

    def test_a_missing_file_gives_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(self.reads(root, "src/none.ts", "none.go", "src/none.rs"), set())


if __name__ == "__main__":
    unittest.main()
