"""G-0422 (the owner, 2026-12-21): the project has been running, its approvals live on the owner's machine. The panel on Modal needs
them. `umwayi.approvaltemplate` makes a small file of names, words and one number; the seed places it into the root; the panel
reads it when the root has no approved goal of its own. No plan text, no reply, no path is in the file."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import seed
from umwayi import approvaltemplate as at

GOOD = {"version": 1, "goal": "G-0329", "guide": "u-muse", "builder": "u-builder", "tester": "u-tester",
        "last_builder": "u-muse-build", "last_tester": "u-tester", "builder_model": "sonnet", "builder_effort": "medium",
        "tester_model": "", "tester_effort": "", "task_uu": 415, "built": 1000}


class Schema(unittest.TestCase):
    def test_good_parses(self):
        self.assertEqual(at.parse(json.dumps(GOOD)), GOOD)

    def test_extra_or_missing_key_refused(self):
        self.assertIsNone(at.parse(json.dumps(dict(GOOD, text="a plan"))))
        short = dict(GOOD)
        del short["goal"]
        self.assertIsNone(at.parse(json.dumps(short)))

    def test_bad_values_refused(self):
        for key, value in (("task_uu", 0), ("task_uu", True), ("task_uu", "415"), ("goal", "x"), ("builder", "a b"),
                           ("builder_model", "x" * 80), ("built", -1), ("version", 2), ("guide", "../etc")):
            self.assertIsNone(at.parse(json.dumps(dict(GOOD, **{key: value}))), key)

    def test_too_long_or_not_json(self):
        self.assertIsNone(at.parse("x" * (at.MAX_BYTES + 1)))
        self.assertIsNone(at.parse("{not json"))
        self.assertIsNone(at.parse("[]"))

    def test_as_goal_words(self):
        g = at.as_goal(GOOD)
        self.assertEqual(g["builder"], "u-builder")
        self.assertEqual(g["_template_words"], ("sonnet", "medium"))
        self.assertEqual(at.as_goal(dict(GOOD, builder_model="", builder_effort=""))["_template_words"], (None, None))


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.root.mkdir()
        self.staged = Path(self.tmp.name) / "staged.json"
        self.lines = []

    def stage(self, obj=GOOD):
        self.staged.write_text(json.dumps(obj), encoding="utf-8")

    def place(self):
        return seed.place_template(self.root, self.staged, self.lines.append, "self")

    def test_read_none_without_file(self):
        self.assertIsNone(at.read(self.root))

    def test_build_none_for_an_empty_root(self):
        self.assertIsNone(at.build(self.root))

    def test_placed_then_read_and_mode(self):
        self.stage()
        self.assertEqual(self.place(), "placed")
        self.assertEqual(at.read(self.root), GOOD)
        self.assertEqual(os.stat(at.path_of(self.root)).st_mode & 0o777, 0o600)
        self.assertEqual(self.lines, ["project self: seed approval template: placed"])

    def test_same_or_older_is_kept_newer_replaces(self):
        self.stage()
        self.place()
        self.assertEqual(self.place(), "kept")
        self.stage(dict(GOOD, built=500, goal="G-0300"))
        self.assertEqual(self.place(), "kept")
        self.assertEqual(at.read(self.root)["goal"], "G-0329")
        self.stage(dict(GOOD, built=2000, goal="G-0330"))
        self.assertEqual(self.place(), "placed")
        self.assertEqual(at.read(self.root)["goal"], "G-0330")

    def test_own_approval_wins(self):
        self.stage()
        with mock.patch.object(at, "build", return_value=dict(GOOD)):
            self.assertEqual(self.place(), "kept")
        self.assertIsNone(at.read(self.root))
        self.assertIn("(own_approval)", self.lines[-1])

    def test_bad_schema_refused(self):
        self.stage(dict(GOOD, text="a plan"))
        self.assertEqual(self.place(), "refused")
        self.assertIn("(schema)", self.lines[-1])
        self.assertIsNone(at.read(self.root))

    def test_staged_symlink_refused(self):
        real = Path(self.tmp.name) / "real.json"
        real.write_text(json.dumps(GOOD), encoding="utf-8")
        self.staged.symlink_to(real)
        self.assertEqual(self.place(), "refused")

    def test_target_symlink_refused(self):
        self.stage()
        target = at.path_of(self.root)
        target.parent.mkdir(parents=True)
        other = Path(self.tmp.name) / "other"
        other.write_text("x", encoding="utf-8")
        target.symlink_to(other)
        self.assertEqual(self.place(), "refused")
        self.assertEqual(other.read_text(encoding="utf-8"), "x")

    def test_too_big_refused(self):
        self.staged.write_text("x" * (at.MAX_BYTES + 5), encoding="utf-8")
        self.assertEqual(self.place(), "refused")

    def test_place_routes_the_staged_file(self):
        home = Path(self.tmp.name) / "home"
        (home / seed.STAGE_DIR).mkdir(parents=True)
        (home / seed.STAGE_DIR / seed.TEMPLATE_NAME).write_text(json.dumps(GOOD), encoding="utf-8")
        said = []
        seed.place(home, self.root, said.append, "self")
        self.assertEqual(at.read(self.root), GOOD)
        self.assertIn("project self: seed approval template: placed", said)
        self.assertFalse((self.root / seed.TEMPLATE_NAME).exists())

    def test_written_file_holds_no_text(self):
        text = at.dump(GOOD)
        self.assertEqual(set(json.loads(text)), at.KEYS)
        self.assertLess(len(text), at.MAX_BYTES)


if __name__ == "__main__":
    unittest.main()
