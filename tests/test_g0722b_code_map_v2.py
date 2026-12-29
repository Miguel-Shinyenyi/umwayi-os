"""G-0722b: code map version 2. What each Python file does, its defs, and how the files lead into each other.

A planted mini project in a temp folder: docstrings, imports in the three forms, a log call, a LINE_ constant, a syntax error
file and a secret named file. Standard library and umwayi only.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, planted_tmp  # noqa: E402
from umwayi import codegraph, codemap  # noqa: E402

FILES = {
    "pkg/__init__.py": "",
    "pkg/core.py": (
        '"""G-0696b (e2e35 S3-19): The planted core. It does more things.\n\nLong text after.\n"""\n'
        'LINE_READY = "Planted core is ready for work"\n'
        "LINE_SHORT = \"tiny\"\n\n\n"
        "class Thing:\n    \"\"\"A thing that runs.\"\"\"\n\n    def run(self):\n        \"\"\"Run once.\"\"\"\n        return 1\n\n\n"
        "def helper(ctx, n):\n    \"\"\"G-0001: Help the caller. Second sentence.\"\"\"\n"
        "    ctx.say(f\"Planted helper started the run {n}\")\n    ctx.warn(\"short\")\n    return n\n\n\n"
        "async def go():\n    return 2\n"
    ),
    "pkg/util.py": '"""Layer 5: utilities."""\nfrom . import core\n\n\ndef one():\n    return core.helper\n',
    "app.py": (
        "import pkg.core\nfrom pkg import util as u\nfrom pkg.core import helper\nimport os\nimport json\n\n"
        "def main(out):\n    out(\"Planted app writes %s now\" % u)\n\n\nif __name__ == \"__main__\":\n    main(print)\n"
    ),
    "broken.py": "def oops(:\n    pass\n",
    "api_secret.py": '"""A secret named file."""\nimport pkg.core\n',
    "tests/test_core.py": '"""Tests."""\nfrom pkg import core\n\n\ndef test_it():\n    assert core\n',
}


def plant(folder) -> Path:
    root = Path(folder)
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    commit_all(root, "plant")
    return root


def by_path(record):
    return {e["path"]: e for a in record["areas"] for e in a["files"]}


class CodeMapV2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = planted_tmp()
        self.root = plant(Path(self.tmp.name) / "p")
        self.record = codemap.build(self.root)
        self.files = by_path(self.record)

    def tearDown(self):
        self.tmp.cleanup()

    def run_umwayi(self, *argv):
        return subprocess.run([sys.executable, "-m", "umwayi", "--root", str(self.root), *argv],
                              cwd=REPO, capture_output=True, text=True)

    def test_version_two_keeps_the_old_fields(self):
        self.assertEqual(self.record["version"], 2)
        for key in ("path", "lang", "bytes", "lines", "tests", "tests_total", "tests_how", "rules"):
            self.assertIn(key, self.files["pkg/core.py"])

    def test_purpose_strips_the_goal_tag_and_takes_one_sentence(self):
        self.assertEqual(self.files["pkg/core.py"]["purpose"], "The planted core.")
        self.assertEqual(self.files["pkg/util.py"]["purpose"], "Layer 5: utilities.")
        self.assertIsNone(self.files["pkg/__init__.py"]["purpose"])

    def test_purpose_is_cut_at_160(self):
        got = codegraph.analyze("x.py", '"""' + "word " * 80 + '"""\n')["purpose"]
        self.assertLessEqual(len(got), 160)

    def test_defs_list_functions_classes_and_methods(self):
        defs = {d[1]: d for d in self.files["pkg/core.py"]["defs"]}
        self.assertEqual(defs["Thing"][0], "class")
        self.assertEqual(defs["Thing.run"][0], "def")
        self.assertEqual(defs["Thing.run"][3], "Run once.")
        self.assertEqual(defs["helper"][3], "Help the caller.")
        self.assertEqual(defs["go"][0], "async")
        self.assertEqual(self.files["pkg/core.py"]["defs_total"], 4)

    def test_defs_are_capped_and_the_total_says_so(self):
        text = "".join("def f%d():\n    pass\n" % i for i in range(codegraph.MAX_NAMES + 5))
        got = codegraph.analyze("x.py", text)
        self.assertEqual(len(got["defs"]), codegraph.MAX_NAMES)
        self.assertEqual(got["defs_total"], codegraph.MAX_NAMES + 5)

    def test_every_listed_def_has_a_summary(self):
        text = "".join("def f%d():\n    pass\n" % i for i in range(250))
        got = codegraph.analyze("x.py", text)
        self.assertEqual([d for d in got["defs"] if not d[3]], [])

    def test_imports_resolve_the_three_forms_to_tracked_files(self):
        self.assertEqual(self.files["app.py"]["imports"], ["pkg/core.py", "pkg/util.py"])
        self.assertEqual(self.files["pkg/util.py"]["imports"], ["pkg/core.py"])

    def test_imported_by_and_tested_by_are_the_reverse_edges(self):
        core = self.files["pkg/core.py"]
        self.assertEqual(core["imported_by"], ["app.py", "pkg/util.py"])
        self.assertEqual(core["tested_by"], ["tests/test_core.py"])
        self.assertEqual(self.files["pkg/util.py"]["imported_by"], ["app.py"])

    def test_log_index_holds_fixed_prefixes_only(self):
        index = dict(self.record["log_index"])
        self.assertEqual(index["Planted helper started the run "], "pkg/core.py:19")
        self.assertEqual(index["Planted core is ready for work"], "pkg/core.py:5")
        self.assertEqual(index["Planted app writes "], "app.py:8")
        self.assertNotIn("short", index)
        self.assertNotIn("tiny", index)
        self.assertEqual(self.record["log_index"], sorted(self.record["log_index"]))

    def test_entry_point_and_flow(self):
        self.assertTrue(self.files["app.py"]["entry"])
        self.assertEqual(self.record["flow"]["pkg"]["core"], ["pkg/core.py", "pkg/util.py"])
        self.assertNotIn("tests", self.record["flow"])

    def test_summary_drops_any_ticket_tag_and_cuts_at_a_word(self):
        for doc, want in (("Q-1448: write the refusal.", "write the refusal."),
                          ("G-0709p2 (G-0402 ask 3): the line.", "the line."),
                          ("E2E 31 (F6, B14): the day's spend.", "the day's spend."),
                          ("W9.13: one turn.", "one turn.")):
            got = codegraph.analyze("x.py", 'def f():\n    """%s"""\n' % doc)["defs"][0][3]
            self.assertEqual(got, want)
        long = codegraph.analyze("x.py", 'def f():\n    """' + "wordy " * 40 + '"""\n')["defs"][0][3]
        self.assertLessEqual(len(long), codegraph.SUMMARY_CAP)
        self.assertTrue(long.endswith("wordy"))

    def test_a_def_without_a_docstring_says_what_it_calls(self):
        got = codegraph.analyze("x.py", "def f(a):\n    b = len(a)\n    a.split()\n    return max(b, 1)\n")["defs"][0][3]
        self.assertEqual(got, "f: calls len, split, max")  # N10: the name as words, then up to five calls

    def test_text_purpose_takes_a_heading_or_a_comment(self):
        self.assertEqual(codegraph.text_purpose("# Title here\n\ntext"), "Title here")
        self.assertEqual(codegraph.text_purpose("#!/bin/bash\n# Run the build.\nset -e\n"), "Run the build.")
        self.assertEqual(codegraph.text_purpose("key: value\n"), "")

    def test_flow_edges_count_imports_between_folders(self):
        self.assertEqual(self.record["flow"]["edges"], {})  # the planted project has one package and a root file
        files = {"a/x.py": {"imported_by": [], "imports": ["b/y.py", "b/z.py", "a/w.py"]},
                 "b/y.py": {"imported_by": ["a/x.py"], "imports": []}}
        self.assertEqual(codegraph.flow(files, set())["edges"], {"a": {"b": 2}})

    def test_syntax_error_and_secret_name_leave_empty_fields_and_do_not_fail(self):
        for rel, purpose in (("broken.py", None), ("api_secret.py", codemap.HIDDEN_PURPOSE)):
            one = self.files[rel]
            self.assertEqual((one["defs"], one["imports"], one["purpose"]), ([], [], purpose))
        self.assertNotIn("api_secret.py", self.files["pkg/core.py"]["imported_by"])

    def test_two_builds_are_equal_apart_from_made(self):
        again = codemap.build(self.root)
        a, b = dict(self.record), dict(again)
        a.pop("made")
        b.pop("made")
        self.assertEqual(a, b)
        self.assertEqual(codemap.dumps(self.record), codemap.dumps(dict(self.record)))

    def test_dumps_reads_back_as_the_record(self):
        self.assertEqual(json.loads(codemap.dumps(self.record)), json.loads(json.dumps(self.record)))

    def test_commands_show_deps_where(self):
        self.assertEqual(self.run_umwayi("map", "build").returncode, 0)
        shown = self.run_umwayi("map", "show", "pkg/core.py")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn("purpose: The planted core.", shown.stdout)
        self.assertIn("imported_by: app.py, pkg/util.py", shown.stdout)
        deps = self.run_umwayi("map", "deps", "app.py")
        self.assertEqual(deps.returncode, 0, deps.stderr)
        self.assertIn("  pkg/core.py", deps.stdout)
        deep = self.run_umwayi("map", "deps", "pkg/core.py", "--depth", "2")
        self.assertIn("app.py", deep.stdout)
        where = self.run_umwayi("map", "where", "HELPER STARTED")
        self.assertEqual(where.returncode, 0, where.stderr)
        self.assertIn("pkg/core.py:19 Planted helper started the run ", where.stdout)
        self.assertEqual(self.run_umwayi("map", "deps", "app.py", "--depth", "4").returncode, 64)
        self.assertEqual(self.run_umwayi("map", "deps", "nope.py").returncode, 2)

    def test_readers_accept_version_one_and_refuse_others(self):
        path = codemap.record_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        old = {"version": 1, "made": "2026-01-01", "rules_as": None, "rules_file": False, "skipped": [],
               "areas": [{"area": ".", "files": [{"path": "a.py", "lang": "py", "bytes": 1, "lines": 1, "tests": [],
                                                  "tests_total": 0, "tests_how": "none", "rules": "yes"}]}]}
        path.write_text(json.dumps(old), encoding="utf-8")
        self.assertIn("a.py", "\n".join(codemap.show_lines(self.root)))
        self.assertIn("no code analysis", "\n".join(codemap.show_lines(self.root, "a.py")))
        with self.assertRaises(codemap.CodemapError):
            codemap.deps_lines(self.root, "a.py")
        with self.assertRaises(codemap.CodemapError):
            codemap.where_lines(self.root, "x")
        old["version"] = 9
        path.write_text(json.dumps(old), encoding="utf-8")
        with self.assertRaises(codemap.CodemapError):
            codemap.show_lines(self.root)

    def test_source_names_no_project_path(self):
        for name in ("codegraph.py", "codemap.py"):
            text = (REPO / "umwayi" / name).read_text(encoding="utf-8")
            for word in ("umwayi/", "deploy/", "tools/"):
                self.assertNotIn(word, text, name)


if __name__ == "__main__":
    unittest.main()
