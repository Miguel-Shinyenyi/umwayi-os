"""G-0419 (the owner, 2026-12-21): the panel's earlier shadow rows travel to a Modal project as a merge file. The staged rows come
first, the rows already there follow, a row whose key the project has is left out, and running it twice changes nothing."""
from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from deploy import seed

PLANT = "PLANTED-JUDGE-LINE-77aa"


def row(key, match=True, line=PLANT, kind="plan", pr=None):
    r = {"class": kind, "match": match, "votes": [{"agent": "a", "verdict": "accept", "codes": ["ok"], "line": line}]}
    if pr is not None:
        r["pr"] = pr
    else:
        r["id"] = key
    return json.dumps(r, sort_keys=True)


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.root = self.base / "root"
        self.home.mkdir()
        self.root.mkdir()
        self.lines = []

    def out(self, text):
        self.lines.append(text)

    def stage(self, lines, rel=seed.SHADOW_ROWS):
        path = self.home / seed.STAGE_DIR / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(x + "\n" for x in lines), encoding="utf-8")
        return path

    def have(self, lines):
        (self.home / seed.SHADOW_ROWS).write_text("".join(x + "\n" for x in lines), encoding="utf-8")

    def merged(self):
        return (self.home / seed.SHADOW_ROWS).read_text(encoding="utf-8").splitlines()

    def place(self):
        return seed.place(self.home, self.root, self.out, "toy", today="2026-12-21")


class MergeTests(Case):
    def test_staged_rows_come_first_then_the_rows_already_there(self):
        self.stage([row("old1"), row("old2")])
        self.have([row("mine1"), row("mine2")])
        self.place()
        self.assertEqual(self.merged(), [row("old1"), row("old2"), row("mine1"), row("mine2")])
        self.assertIn("project toy: seed shadow rows: added 2, already there 0, dropped 0", self.lines)

    def test_a_key_the_project_has_keeps_the_project_row(self):
        self.stage([row("k1", match=False), row("k2")])
        self.have([row("k1", match=True)])
        self.place()
        self.assertEqual(self.merged(), [row("k2"), row("k1", match=True)])
        self.assertIn("project toy: seed shadow rows: added 1, already there 1, dropped 0", self.lines)

    def test_the_key_of_a_pull_request_row_is_pr_number(self):
        self.stage([row(None, pr=7, kind="code"), row("k3")])
        self.have([row(None, pr=7, kind="code", match=False)])
        self.place()
        self.assertEqual(self.merged(), [row("k3"), row(None, pr=7, kind="code", match=False)])

    def test_an_exact_line_twice_in_the_staged_file_is_added_once(self):
        self.stage([row("a"), row("a")])
        self.place()
        self.assertEqual(self.merged(), [row("a")])
        self.assertIn("added 1, already there 1, dropped 0", self.lines[0])  # the second copy of the line counts as already kept

    def test_several_lines_of_one_key_in_the_staged_file_all_stay(self):
        first, second = row("a", match=None), row("a", match=True)
        self.stage([first, second])
        self.place()
        self.assertEqual(self.merged(), [first, second])

    def test_a_bad_line_is_dropped_and_counted_in_both_files(self):
        self.stage([row("a"), "not json", "[1, 2]", ""])
        self.have(["{broken", row("b")])
        self.place()
        self.assertEqual(self.merged(), [row("a"), row("b")])
        self.assertIn("added 1, already there 0, dropped 3", self.lines[0])

    def test_running_it_twice_changes_nothing(self):
        self.stage([row("a"), row("b")])
        self.have([row("c")])
        self.place()
        first = (self.home / seed.SHADOW_ROWS).read_bytes()
        self.stage([row("a"), row("b")])
        self.place()
        self.assertEqual((self.home / seed.SHADOW_ROWS).read_bytes(), first)
        self.assertIn("added 0, already there 2, dropped 0", self.lines[-2])

    def test_with_no_file_there_the_staged_rows_become_the_file(self):
        self.stage([row("a")])
        self.place()
        self.assertEqual(self.merged(), [row("a")])

    def test_the_file_is_mode_0600_and_no_temporary_file_stays(self):
        self.stage([row("a")])
        self.place()
        mode = stat.S_IMODE(os.stat(self.home / seed.SHADOW_ROWS).st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual([p.name for p in self.home.iterdir() if p.name.endswith(".seed-new")], [])

    def test_the_file_is_not_placed_in_the_root_and_not_excluded(self):
        self.stage([row("a")])
        self.place()
        self.assertFalse((self.root / seed.SHADOW_ROWS).exists())
        exclude = self.root / ".git" / "info" / "exclude"
        self.assertFalse(exclude.exists() and seed.SHADOW_ROWS in exclude.read_text(encoding="utf-8"))


class RefusalTests(Case):
    def test_a_symlink_as_the_staged_file_is_refused(self):
        real = self.base / "elsewhere.jsonl"
        real.write_text(row("a") + "\n", encoding="utf-8")
        path = self.home / seed.STAGE_DIR / seed.SHADOW_ROWS
        path.parent.mkdir(parents=True)
        path.symlink_to(real)
        self.assertIsNone(seed.merge_shadow_rows(self.home, path, self.out, "toy"))
        self.assertFalse((self.home / seed.SHADOW_ROWS).exists())
        self.assertIn("the staged file was refused", self.lines[0])

    def test_a_symlink_as_the_target_is_refused(self):
        real = self.base / "elsewhere.jsonl"
        real.write_text("", encoding="utf-8")
        (self.home / seed.SHADOW_ROWS).symlink_to(real)
        path = self.stage([row("a")])
        self.assertIsNone(seed.merge_shadow_rows(self.home, path, self.out, "toy"))
        self.assertEqual(real.read_text(encoding="utf-8"), "")

    def test_a_staged_file_over_the_size_cap_is_refused(self):
        path = self.stage([row("a")])
        old = seed.MAX_FILE
        seed.MAX_FILE = 10
        try:
            self.assertIsNone(seed.merge_shadow_rows(self.home, path, self.out, "toy"))
        finally:
            seed.MAX_FILE = old
        self.assertFalse((self.home / seed.SHADOW_ROWS).exists())

    def test_a_folder_as_the_staged_file_is_refused(self):
        path = self.home / seed.STAGE_DIR / seed.SHADOW_ROWS
        path.mkdir(parents=True)
        self.assertIsNone(seed.merge_shadow_rows(self.home, path, self.out, "toy"))


class OutputTests(Case):
    def test_the_line_has_counts_only_never_a_row(self):
        self.stage([row("a", line=PLANT), "garbage " + PLANT])
        self.place()
        for line in self.lines:
            self.assertNotIn(PLANT, line)
        self.assertEqual(self.lines[0], "project toy: seed shadow rows: added 1, already there 0, dropped 1")

    def test_the_shadow_line_comes_before_the_final_counts_line(self):
        self.stage([row("a")])
        self.place()
        self.assertTrue(self.lines[0].startswith("project toy: seed shadow rows:"))
        self.assertTrue(self.lines[-1].startswith("project toy: seeded 0 files"))


class OtherFilesTests(Case):
    def test_another_staged_file_is_placed_as_before_and_counted_as_before(self):
        self.stage(["x"], rel="main-goal.md")
        self.stage([row("a")])
        got = self.place()
        self.assertEqual(got["placed"], 1)
        self.assertEqual(got["skipped"], 0)
        self.assertTrue((self.root / "main-goal.md").is_file())
        self.assertIn("seeded 1 files", self.lines[-1])

    def test_the_staging_folder_is_removed_after_the_merge(self):
        self.stage([row("a")])
        self.place()
        self.assertFalse((self.home / seed.STAGE_DIR).exists())


if __name__ == "__main__":
    unittest.main()
