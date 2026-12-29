"""N51 (Q-1804, Q-1913): the code map says what each file does, what it calls, who calls it and in which order the files build up.

A planted tiny project in a temp folder: a core, a middle file, a top file, two files that import each other, a guard file that the
scan never reads, a secret named file, a file with no docstring and a file with 250 functions. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import commit_all, planted_tmp  # noqa: E402
from umwayi import codegraph, codemap, orient  # noqa: E402

FILES = {
    "pkg/__init__.py": "",
    "pkg/core.py": '"""The core. It imports nothing."""\n\n\ndef base_value():\n    """The base."""\n    return 1\n',
    "pkg/mid.py": ('"""The middle."""\nfrom pkg import core\nfrom pkg.core import base_value\n\n\n'
                   "def double():\n    return base_value() * 2\n\n\ndef again():\n    return core.base_value()\n"),
    "pkg/top.py": ('"""The top."""\nfrom pkg import mid\nfrom pkg import api_secret\nfrom umwayi import kill\n\n\n'
                   "def go():\n    return mid.double() + mid.again() + kill.switch_is_on() + api_secret.token()\n\n\n"
                   'if __name__ == "__main__":\n    go()\n'),
    "pkg/ring_a.py": '"""Ring a."""\nfrom pkg import ring_b\nfrom pkg import core\n\n\ndef a():\n    return ring_b.b()\n',
    "pkg/ring_b.py": '"""Ring b."""\nfrom pkg import ring_a\n\n\ndef b():\n    return ring_a.a\n',
    "pkg/api_secret.py": '"""A secret named file."""\n\n\ndef token():\n    return 1\n',
    "umwayi/__init__.py": "",
    "umwayi/kill.py": '"""A guard file the scan never reads."""\n\n\ndef switch_is_on():\n    return False\n',
    "pkg/nodoc.py": "def lonely():\n    return 3\n",
    "pkg/many.py": '"""Many functions."""\n' + "".join("def f%d():\n    pass\n" % i for i in range(250)),
    "tests/test_mid.py": '"""Tests."""\nfrom pkg import mid\n',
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


class CodeMapFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = planted_tmp()
        self.root = plant(Path(self.tmp.name) / "p")
        self.record = codemap.build(self.root)
        self.files = by_path(self.record)

    def tearDown(self):
        self.tmp.cleanup()

    def test_layers_run_from_the_core_upward(self):
        got = {rel: self.files[rel]["layer"] for rel in ("pkg/core.py", "pkg/mid.py", "pkg/top.py")}
        self.assertEqual(got, {"pkg/core.py": 0, "pkg/mid.py": 1, "pkg/top.py": 2})
        for rel, entry in self.files.items():
            for dep in entry.get("imports", []):
                if "layer" in entry and "layer" in self.files[dep] and dep not in self.record["flow"]["order"]["cycles"][0]:
                    self.assertLess(self.files[dep]["layer"], entry["layer"], rel + " imports " + dep)
        order = self.record["flow"]["order"]["layers"]
        self.assertEqual([row["layer"] for row in order], sorted(row["layer"] for row in order))
        self.assertIn("pkg/core.py", order[0]["files"])

    def test_a_ring_shares_one_layer_and_is_listed(self):
        self.assertEqual(self.files["pkg/ring_a.py"]["layer"], self.files["pkg/ring_b.py"]["layer"])
        self.assertEqual(self.record["flow"]["order"]["cycles"], [["pkg/ring_a.py", "pkg/ring_b.py"]])
        self.assertGreater(self.files["pkg/ring_a.py"]["layer"], self.files["pkg/core.py"]["layer"])

    def test_calls_into_and_called_from_between_files(self):
        self.assertEqual(self.files["pkg/mid.py"]["calls_into"], {"pkg/core.py": ["base_value"]})
        self.assertEqual(self.files["pkg/core.py"]["called_from"], {"pkg/mid.py": ["base_value"]})
        self.assertEqual(self.files["pkg/top.py"]["calls_into"]["pkg/mid.py"], ["double", "again"])
        self.assertEqual(self.files["pkg/mid.py"]["called_from"], {"pkg/top.py": ["double", "again"]})

    def test_a_file_the_scan_never_reads_is_marked_and_still_has_importers(self):
        guard = self.files["umwayi/kill.py"]
        self.assertEqual(guard["purpose"], codemap.HIDDEN_PURPOSE)
        self.assertEqual(guard["imported_by"], ["pkg/top.py"])
        self.assertEqual(guard["defs"], [])
        secret = self.files["pkg/api_secret.py"]
        self.assertEqual(secret["purpose"], codemap.HIDDEN_PURPOSE)
        self.assertEqual(secret["imported_by"], ["pkg/top.py"])
        self.assertNotIn("layer", guard)

    def test_purpose_for_a_file_with_no_docstring_says_what_it_defines(self):
        self.assertEqual(self.files["pkg/nodoc.py"]["purpose"], "defines lonely")

    def test_every_def_has_a_summary_even_past_the_cap(self):
        defs = self.files["pkg/many.py"]["defs"]
        self.assertEqual(len(defs), 250)
        self.assertEqual([d for d in defs if not d[3]], [])

    def test_same_tree_same_bytes(self):
        self.assertEqual(codemap.dumps(self.record).replace(self.record["made"], ""),
                         codemap.dumps(codemap.build(self.root)).replace(self.record["made"], ""))

    def test_one_pass_a_file_that_did_not_change_is_not_parsed_again(self):
        codemap.build(self.root)  # warm
        real = codegraph.analyze
        with mock.patch.object(codegraph, "analyze", side_effect=real) as spy:
            codemap.build(self.root)
            same = [c for c in spy.call_args_list if not c.kwargs.get("light")]
        self.assertEqual(same, [])
        path = self.root / "pkg" / "core.py"
        path.write_text(path.read_text() + "\n\ndef extra_def():\n    return 2\n")
        with mock.patch.object(codegraph, "analyze", side_effect=real) as spy:
            record = codemap.build(self.root)
            changed = [c.args[0] for c in spy.call_args_list if not c.kwargs.get("light")]
        self.assertEqual(changed, ["pkg/core.py"])
        self.assertIn("extra_def", [d[1] for d in by_path(record)["pkg/core.py"]["defs"]])

    def test_show_prints_layer_and_the_call_edges(self):
        out = codegraph.file_lines(self.files["pkg/mid.py"])
        text = "\n".join(out)
        self.assertIn("layer: 1", text)
        self.assertIn("calls_into: pkg/core.py (base_value)", text)
        self.assertIn("called_from: pkg/top.py (double, again)", text)

    def test_the_orientation_text_has_the_dependency_flow(self):
        text = orient._map_text(self.root, lambda root: self.record, orient.MAP_CAP)
        self.assertIn("Dependency flow, core upward", text)
        self.assertIn("layer 0", text)
        self.assertIn("pkg/core.py", text.split("Dependency flow, core upward", 1)[1].splitlines()[1])
        small = orient._map_text(self.root, lambda root: self.record, orient.REPLAN_MAP_CAP)
        self.assertNotIn("Dependency flow", small)


ALLOWED_NO_DOCSTRING = ("umwayi/__main__.py", "umwayi/errors.py")  # the current offenders; a new file must carry a docstring
FOLDERS = ("umwayi/", "deploy/")


def no_docstring(root, paths) -> list:
    """The Python files among paths (under FOLDERS) whose module docstring has no first line."""
    out = []
    for rel in sorted(paths):
        if not rel.endswith(".py") or not rel.startswith(FOLDERS):
            continue
        try:
            tree = ast.parse((Path(root) / rel).read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            continue
        doc = ast.get_docstring(tree) or ""
        if not doc.strip():
            out.append(rel)
    return out


class ModuleDocstringTests(unittest.TestCase):
    def test_the_checker_finds_a_planted_module_with_no_docstring(self):
        tmp = planted_tmp()
        try:
            root = plant(Path(tmp.name) / "p")
            self.assertEqual(no_docstring(root, ["umwayi/kill.py", "pkg/nodoc.py"]), [])  # a docstring, and outside the folders
            (root / "umwayi" / "newfile.py").write_text("def x():\n    return 1\n")
            (root / "umwayi" / "blank.py").write_text('"""\n"""\n')
            self.assertEqual(no_docstring(root, ["umwayi/newfile.py", "umwayi/blank.py", "umwayi/kill.py"]),
                             ["umwayi/blank.py", "umwayi/newfile.py"])
        finally:
            tmp.cleanup()

    def test_a_new_file_in_umwayi_or_deploy_needs_a_module_docstring(self):
        got = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "umwayi", "deploy"], capture_output=True, text=True,
                             check=True).stdout.split("\0")
        found = no_docstring(REPO, [p for p in got if p])
        self.assertEqual([p for p in found if p not in ALLOWED_NO_DOCSTRING], [],
                         "add a module docstring whose first line says what the file does")
        stale = [p for p in ALLOWED_NO_DOCSTRING if p not in found]
        self.assertEqual(stale, [], "remove it from ALLOWED_NO_DOCSTRING: it has a docstring now")


if __name__ == "__main__":
    unittest.main()
