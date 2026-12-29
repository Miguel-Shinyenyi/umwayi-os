"""N32: a vibe reader keeps its read only word, the builder brief names the generated file commands, the code map says what files do.

Q-1920 (vibe has no per run shell allow), Q-1917 (docs not rebuilt), Q-1913 (code map purpose and folder flow). No model, no network."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import codegraph, codemap, goalrun, orient, routeplatform  # noqa: E402


class VibeReaderTest(unittest.TestCase):
    def argv(self, **kw):
        return routeplatform.exec_argv("vibe", "/bin/vibe", "PROMPT", **kw)

    def test_a_reader_with_a_shell_allow_is_not_loosened(self):
        plain = self.argv()
        allowed = self.argv(shell_allow="python3 -m unittest tests.test_x")
        self.assertEqual(plain, allowed)
        self.assertIn("--approval-policy", allowed)
        self.assertEqual(allowed[allowed.index("--approval-policy") + 1], "ask")
        for word in ("--auto-approve", "--yolo", "--smart-approve"):
            self.assertNotIn(word, allowed)

    def test_a_builder_is_unchanged(self):
        self.assertIn("--auto-approve", self.argv(write=True))


class BuilderBriefTest(unittest.TestCase):
    def test_the_builder_prompt_names_the_regenerate_commands_once(self):
        packet = types.SimpleNamespace(goal="Do the thing.", checks=("It works.",), files=("umwayi/a.py",), context=())
        text = " ".join(goalrun.builder_prompt(packet, "G-0001", "T-01", "umwayi/g-0001-t-01", "2026-12-08", "N").split())
        for cmd in ("python3 -m umwayi goal docs build", "python3 -m tools.ci_map update", "python3 -m tools.ci_map table --write",
                    "python3 -m tools.ci_shards assign-missing"):
            self.assertEqual(text.count(cmd), 1, cmd)
        self.assertNotIn("\u2014", text)
        self.assertLess(len(goalrun.BUILDER_REGEN), 500)


class PurposeTest(unittest.TestCase):
    FILES = ("umwayi/goalrun.py", "umwayi/goalloop.py", "umwayi/gapfeed.py", "umwayi/goalfiles.py", "deploy/driver.py", "deploy/shadow.py")

    def test_the_first_sentence_says_what_the_file_does(self):
        for rel in self.FILES:
            purpose = codegraph.analyze(rel, (REPO / rel).read_text(encoding="utf-8"))["purpose"]
            self.assertTrue(purpose and len(purpose) <= codegraph.PURPOSE_CAP, rel)
            self.assertNotIn("G-0", purpose, rel)
            self.assertNotIn("(W9", purpose, rel)
        run = codegraph.analyze(self.FILES[0], (REPO / self.FILES[0]).read_text(encoding="utf-8"))["purpose"]
        self.assertNotEqual(run, "Goal orchestration (W9.7): the supervisor.")
        self.assertIn("builder", run)


def plant():
    root = Path(tempfile.mkdtemp())
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root)]
    subprocess.run(git + ["init", "-q"], check=True)
    (root / "pkg").mkdir()
    (root / "other").mkdir()
    (root / "pkg" / "core.py").write_text('"""Keeps the shared state of the planted project. More text."""\n\ndef save(x):\n    return x\n')
    (root / "other" / "user.py").write_text('"""Uses the core."""\nfrom pkg import core\n\ndef go():\n    return core.save(1)\n')
    subprocess.run(git + ["add", "."], check=True)
    subprocess.run(git + ["commit", "-qm", "x"], check=True)
    return root


class OrientMapTest(unittest.TestCase):
    def text(self):
        root = plant()
        path = codemap.record_path(root)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(codemap.build(root)), encoding="utf-8")
        return orient._map_text(root, None, 8000)

    def test_each_listed_file_says_what_it_does_and_who_imports_it(self):
        text = self.text()
        self.assertIn("pkg/core.py py", text)
        self.assertIn("Keeps the shared state of the planted project.", text)
        self.assertIn("imported by 1 files", text)

    def test_the_folder_flow_is_listed(self):
        text = self.text()
        self.assertIn("Folder flow (who imports whom", text)
        self.assertIn("other imports: pkg 1", text)

    def test_a_map_without_the_fields_gives_the_old_lines(self):
        root = plant()
        record = codemap.build(root)
        record["flow"].pop("edges", None)
        for area in record["areas"]:
            for entry in area["files"]:
                entry.pop("purpose", None)
                entry.pop("imported_by", None)
        codemap.record_path(root).parent.mkdir(exist_ok=True)
        codemap.record_path(root).write_text(json.dumps(record), encoding="utf-8")
        text = orient._map_text(root, None, 8000)
        self.assertNotIn("Folder flow", text)
        self.assertNotIn("imported by", text)
        self.assertIn("pkg/core.py py 4 lines, 0 tests\n", text)

    def test_the_cap_still_holds(self):
        root = plant()
        codemap.record_path(root).parent.mkdir(exist_ok=True)
        codemap.record_path(root).write_text(json.dumps(codemap.build(root)), encoding="utf-8")
        self.assertLessEqual(len(orient._map_text(root, None, 300)), 300)


if __name__ == "__main__":
    unittest.main()
