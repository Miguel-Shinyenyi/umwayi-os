"""Muse try 7, step 22 (2026-12-16): what another project teaches comes back.

`umwayi/goallessons.py` reads the records of one project and returns
bounded rows with fixed words only. `file_lessons` files rows into
the home queue through an injected add, never a second row for the
same key while one is open, at most N new rows per call. These tests
run on the planted web front and database of tests/planted.py.
Standard library and umwayi only.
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
from umwayi import goallessons, taskqueue  # noqa: E402

HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")
TODAY = "2026-12-16"


def plant_wait(root) -> None:
    taskqueue.add(Path(root), "decision", "Goal G-0007 waits for the owner (ask)",
                  "Read the goal and decide.", TODAY)


def home_root():
    tmp = tempfile.TemporaryDirectory()
    return tmp, Path(tmp.name) / "home"


class Step22LessonsTests(unittest.TestCase):
    def test_planted_wait_gives_one_row(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            project = make_planted_project(Path(tmp.name) / "planted")
            plant_wait(project)
            rows = goallessons.lessons(project, "shop")
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["cause"], "owner_wait")
            self.assertEqual(row["title"], "Project shop: waits for the owner")
            self.assertLessEqual(len(row["title"]), 200)
            self.assertNotIn("|", row["title"])
        finally:
            tmp.cleanup()

    def test_unreadable_root_gives_no_rows_and_no_error(self):
        rows = goallessons.lessons(REPO / "no-such-root-22", "shop")
        self.assertEqual(rows, [])

    def test_helper_text_with_secret_never_appears_in_a_title(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            project = make_planted_project(Path(tmp.name) / "planted")
            secret = "ghp_" + "A" * 20
            (project / "helper.txt").write_text("token=" + secret + "\n", encoding="utf-8")
            plant_wait(project)
            rows = goallessons.lessons(project, "shop")
            self.assertTrue(rows)
            for row in rows:
                self.assertNotIn(secret, row["title"])
                self.assertNotIn("token", row["title"])
            self.assertEqual(rows[0]["title"], "Project shop: waits for the owner")
        finally:
            tmp.cleanup()

    def test_two_projects_with_same_cause_give_one_row_each(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            first = make_planted_project(Path(tmp.name) / "first")
            second = make_planted_project(Path(tmp.name) / "second")
            plant_wait(first)
            plant_wait(second)
            one = goallessons.lessons(first, "alpha")
            two = goallessons.lessons(second, "beta")
            self.assertEqual(len(one), 1)
            self.assertEqual(len(two), 1)
            self.assertNotEqual(one[0]["title"], two[0]["title"])
            self.assertNotEqual(one[0]["key"], two[0]["key"])
            self.assertEqual(one[0]["cause"], two[0]["cause"])
        finally:
            tmp.cleanup()


class Step22FileTests(unittest.TestCase):
    def test_planted_wait_adds_one_row_to_home_queue(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            project = make_planted_project(Path(tmp.name) / "planted")
            plant_wait(project)
            rows = goallessons.lessons(project, "shop")
            home = Path(tmp.name) / "home"
            home.mkdir()
            result = goallessons.file_lessons(home, rows)
            self.assertEqual(len(result[0]), 1)
            self.assertEqual(len(result[1]), 0)
            open_rows = taskqueue.list_rows(home)
            self.assertEqual(len(open_rows), 1)
            self.assertEqual(open_rows[0].title, rows[0]["title"])
        finally:
            tmp.cleanup()

    def test_same_wait_again_gives_none(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            project = make_planted_project(Path(tmp.name) / "planted")
            plant_wait(project)
            rows = goallessons.lessons(project, "shop")
            home = Path(tmp.name) / "home"
            home.mkdir()
            first = goallessons.file_lessons(home, rows)
            self.assertEqual(len(first[0]), 1)
            second = goallessons.file_lessons(home, rows)
            self.assertEqual(len(second[0]), 0)
            self.assertEqual(len(second[1]), 1)
            self.assertEqual(len(taskqueue.list_rows(home)), 1)
        finally:
            tmp.cleanup()

    def test_two_projects_file_one_row_each(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            first = make_planted_project(Path(tmp.name) / "first")
            second = make_planted_project(Path(tmp.name) / "second")
            plant_wait(first)
            plant_wait(second)
            one = goallessons.lessons(first, "alpha")
            two = goallessons.lessons(second, "beta")
            home = Path(tmp.name) / "home"
            home.mkdir()
            result = goallessons.file_lessons(home, one + two)
            self.assertEqual(len(result[0]), 2)
            self.assertEqual(len(taskqueue.list_rows(home)), 2)
        finally:
            tmp.cleanup()

    def test_cap_holds(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            home = Path(tmp.name) / "home"
            home.mkdir()
            rows = [
                {"cause": "owner_wait", "title": "Project cap%d: waits for the owner" % n,
                 "key": "k%d" % n}
                for n in range(6)
            ]
            result = goallessons.file_lessons(home, rows, max_new=2)
            added = result["added"] if isinstance(result, dict) else result[0]
            self.assertEqual(len(added), 2)
            self.assertEqual(len(taskqueue.list_rows(home)), 2)
        finally:
            tmp.cleanup()

    def test_injected_add_is_used(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            home = Path(tmp.name) / "home"
            home.mkdir()
            seen = []

            def fake(root, kind, title, recommendation, when, **kwargs):
                seen.append((str(root), kind, title))
                return taskqueue.add_row(root, kind, title, recommendation, when, if_not_open=True)

            rows = [{"cause": "owner_wait", "title": "Project shop: waits for the owner",
                     "key": "k1"}]
            result = goallessons.file_lessons(home, rows, fake)
            self.assertEqual(len(seen), 1)
            added = result["added"] if isinstance(result, dict) else result[0]
            self.assertEqual(len(added), 1)
        finally:
            tmp.cleanup()


class Step22SourceTests(unittest.TestCase):
    def test_source_holds_no_name_or_path_of_host(self):
        source = (REPO / "umwayi" / "goallessons.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "goallessons.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))

    def test_module_imports_only_stdlib_and_umwayi(self):
        source = (REPO / "umwayi" / "goallessons.py").read_text(encoding="utf-8")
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

    def test_full_round_trip_runs_fast(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            project = make_planted_project(Path(tmp.name) / "planted")
            plant_wait(project)
            start = time.monotonic()
            rows = goallessons.lessons(project, "shop")
            home = Path(tmp.name) / "home"
            home.mkdir()
            goallessons.file_lessons(home, rows)
            self.assertLess(time.monotonic() - start, 10)
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
