"""G-0416 (owner, 2026-12-28): the prompt of a task carries the code map slice of the files it names (purpose, imports, imported_by).

A planted tiny git repo with two Python files, a real `codemap.build` record, no model, no network."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import codemap, goalrun, orient  # noqa: E402

ENV = {"UMWAYI_ORIENT": "1"}


def plant(version2=True):
    root = Path(tempfile.mkdtemp())
    git = ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root)]
    subprocess.run(git + ["init", "-q"], check=True)
    (root / "pkg").mkdir()
    (root / "pkg" / "core.py").write_text('"""Core: adds numbers."""\n\ndef add(a, b):\n    """Add two numbers."""\n    return a + b\n')
    (root / "pkg" / "user.py").write_text('"""User: prints a sum."""\nfrom pkg import core\n\ndef run():\n    return core.add(1, 2)\n')
    subprocess.run(git + ["add", "."], check=True)
    subprocess.run(git + ["commit", "-qm", "x"], check=True)
    record = codemap.build(root)
    if not version2:
        record["version"] = 1
        for area in record["areas"]:
            for entry in area["files"]:
                for key in ("purpose", "defs", "defs_total", "entry", "imports", "imported_by", "tested_by"):
                    entry.pop(key, None)
    path = codemap.record_path(root)
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(record), encoding="utf-8")
    return root


class TaskSliceTest(unittest.TestCase):
    def test_named_file_shows_its_dependent(self):
        root = plant()
        text = orient.task_slice(root, ("pkg/core.py",), ENV)
        self.assertIn("pkg/core.py", text)
        self.assertIn("purpose: Core: adds numbers.", text)
        self.assertIn("imported_by: pkg/user.py", text)
        other = orient.task_slice(root, ("pkg/user.py",), ENV)
        self.assertIn("imports: pkg/core.py", other)

    def test_builder_prompt_carries_it(self):
        root = plant()
        packet = goalrun.gp.Packet(id="T-01", goal="g", context=(), checks=("c",), outcome={}, size=1, model="m", effort="e",
                                   files=("pkg/core.py",), budget_uu=None)
        text = goalrun.builder_prompt(packet, "G-0001", "T-01", "b", "2026-12-28", "0" * 16, slice_text=orient.task_slice(root, packet.files, ENV))
        self.assertIn("imported_by: pkg/user.py", text)
        self.assertNotIn("Code map of the files", goalrun.builder_prompt(packet, "G-0001", "T-01", "b", "2026-12-28", "0" * 16))

    def test_version_1_map_gives_no_guess(self):
        root = plant(version2=False)
        text = orient.task_slice(root, ("pkg/core.py",), ENV)
        self.assertIn(orient.LINE_V1, text)
        self.assertNotIn("imported_by", text)

    def test_cap_new_file_and_off(self):
        root = plant()
        small = orient.task_slice(root, ("pkg/core.py", "pkg/user.py"), {"UMWAYI_TASK_SLICE_CAP": "120"})
        self.assertLessEqual(len(small), 120)
        self.assertIn(orient.LINE_CUT, small)
        self.assertIn(orient.LINE_NEW, orient.task_slice(root, ("pkg/core.py", "pkg/new.py"), ENV))
        self.assertEqual(orient.task_slice(root, ("pkg/core.py",), {"UMWAYI_TASK_SLICE_CAP": "0"}), "")
        self.assertEqual(orient.task_slice(root, ("pkg/core.py",), {"UMWAYI_ORIENT": "0"}), "")
        self.assertEqual(orient.task_slice(tempfile.mkdtemp(), ("pkg/core.py",), ENV), "")

    def test_folder_name(self):
        text = orient.task_slice(plant(), ("pkg/",), ENV)
        self.assertIn("pkg/core.py", text)
        self.assertIn("pkg/user.py", text)


class EnsureMapTest(unittest.TestCase):
    """Q-1839: nothing built the map per slice, so on Modal the slice was empty."""

    def setUp(self):
        from unittest import mock
        patch = mock.patch.dict(os.environ, {"UMWAYI_ORIENT": "1"})
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_root_with_no_map_gets_a_slice_after_the_step(self):
        import types
        root = plant()
        codemap.record_path(root).unlink()
        self.assertEqual(orient.task_slice(root, ("pkg/core.py",), ENV), "")
        said = []
        orient._MAP_BUILT.discard(str(root))
        fake = types.SimpleNamespace(root=root, packet=types.SimpleNamespace(files=("pkg/core.py",)), say=said.append)
        text = goalrun._Run.task_slice(fake)  # old code: ""
        self.assertIn("imported_by: pkg/user.py", text)
        self.assertEqual(len([x for x in said if x.startswith("Code map: built")]), 1)
        goalrun._Run.task_slice(fake)
        self.assertEqual(len(said), 1)  # built once for the process

    def test_a_fault_is_one_line_and_gives_no_slice(self):
        said = []
        root = tempfile.mkdtemp()
        orient._MAP_BUILT.discard(root)
        self.assertFalse(orient.ensure_map(root, say=said.append, build=lambda r: 1 / 0))
        self.assertEqual(said, ["Code map: could not be built for the task slice (ZeroDivisionError)."])


if __name__ == "__main__":
    unittest.main()
