"""Muse try 7, integration C (2026-12-16): project start and lessons commands.

Thin commands over projectstart and goallessons with a fake hosting
service and temp roots. Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import goallessons, goaltalk, project, projectstart, taskqueue  # noqa: E402

TODAY = "2026-12-16"
HOST_WORDS = ("umwayi-os", "umwayi/", "deploy/", "tools/", "tests/goal")


def seed_registry() -> str:
    return json.dumps({"version": 1, "projects": [
        {"id": "self", "kind": "self",
         "repo": "https://github.com/acme/driver",
         "branch_prefix": "driver/",
         "volume": "driver-data",
         "queue_file": "queue.md", "daily_cap_uu": 300,
         "schedule": "0 */6 * * *", "enabled": False}]})


class FakeGh:
    def __init__(self):
        self.calls = []

    def __call__(self, args):
        self.calls.append(list(args))
        return (0, "ok")

    def creates(self):
        return [c for c in self.calls if c[:2] == ["repo", "create"]]


def make_root(tmp, name="driver"):
    root = Path(tmp) / name
    root.mkdir(parents=True, exist_ok=True)
    dot = root / ".umwayi"
    dot.mkdir(parents=True, exist_ok=True)
    (root / "main-goal.md").write_text(
        "# Shop\n\n## Where this ends\n\nShow the cart count on the page.\n",
        encoding="utf-8")
    (root / "projects.json").write_text(seed_registry(), encoding="utf-8")
    return root


def agree_record(day=TODAY):
    text = json.dumps({"tree": "shop"}, sort_keys=True)
    return {"outcome": "agreed", "rounds": 1, "open_questions": [],
            "named": [], "agreement_id": goaltalk.agreement_id_for(text, day)}


def write_agree(root, record=None):
    record = record if record is not None else agree_record()
    path = root / ".umwayi" / "talk-record.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return record


def plant_wait(root) -> None:
    taskqueue.add(Path(root), "decision", "Goal G-0007 waits for the owner (ask)",
                  "Read the goal and decide.", TODAY)


class StartCommandTests(unittest.TestCase):
    def test_no_agree_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            gh = FakeGh()
            out = []
            code = project.start(root, "shop-cart", "acme", gh=gh,
                                 read_line=lambda prompt="": "shop-cart",
                                 out=out.append, tty=lambda: True, day=TODAY)
            self.assertEqual(code, 0)
            self.assertEqual(out, [projectstart.NO_AGREE])
            self.assertEqual(gh.calls, [])
            self.assertFalse((root / "shop-cart").exists())

    def test_no_terminal_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_agree(root)
            gh = FakeGh()
            out = []
            code = project.start(root, "shop-cart", "acme", gh=gh,
                                 read_line=lambda prompt="": "shop-cart",
                                 out=out.append, tty=lambda: False, day=TODAY)
            self.assertEqual(code, 2)
            self.assertEqual(out, [project.NO_TERMINAL])
            self.assertEqual(gh.calls, [])

    def test_wrong_typed_name_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_agree(root)
            gh = FakeGh()
            out = []
            code = project.start(root, "shop-cart", "acme", gh=gh,
                                 read_line=lambda prompt="": "other-name",
                                 out=out.append, tty=lambda: True, day=TODAY)
            self.assertEqual(code, 1)
            self.assertIn(project.MISMATCH, out)
            self.assertEqual(gh.calls, [])
            self.assertFalse((root / "shop-cart").exists())

    def test_dry_run_calls_no_gh_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_agree(root)
            before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
            gh = FakeGh()
            out = []
            code = project.start(root, "shop-cart", "acme", dry_run=True, gh=gh,
                                 read_line=lambda prompt="": "shop-cart",
                                 out=out.append, tty=lambda: False, day=TODAY)
            self.assertEqual(code, 0)
            self.assertEqual(gh.calls, [])
            after = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
            self.assertEqual(before, after)
            self.assertTrue(any("dry run" in line for line in out))

    def test_started_calls_are_public_create_plus_first_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_agree(root)
            gh = FakeGh()
            out = []
            code = project.start(root, "shop-cart", "acme", gh=gh,
                                 read_line=lambda prompt="": "shop-cart",
                                 out=out.append, tty=lambda: True, day=TODAY)
            self.assertEqual(code, 0, out)
            self.assertEqual(out[-1], "started acme/shop-cart.")
            self.assertEqual(len(gh.creates()), 1)
            create = gh.creates()[0]
            self.assertIn("--public", create)
            self.assertNotIn("--private", " ".join(create))
            self.assertIn("MIT", create)
            puts = [c for c in gh.calls if c[:1] == ["api"]]
            self.assertTrue(puts)
            first = puts[0]
            self.assertIn("repos/acme/shop-cart/contents/README.md", first[1])
            self.assertTrue(any("Start shop-cart" in c for call in puts for c in call))


class LessonsCommandTests(unittest.TestCase):
    def test_lessons_prints_and_files_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            planted = make_planted_project(base / "planted")
            plant_wait(planted)
            home = base / "home"
            home.mkdir()
            shown = []
            code = project.show_lessons(planted, "shop", out=shown.append)
            self.assertEqual(code, 0)
            self.assertEqual(shown, ["Project shop: waits for the owner"])
            rows = goallessons.lessons(planted, "shop")
            self.assertEqual(len(rows), 1)
            first = project.file_lessons(home, rows, out=lambda line: None)
            self.assertEqual(len(list(first[0])), 1)
            self.assertEqual(len(taskqueue.list_rows(home)), 1)
            second = project.file_lessons(home, rows, out=lambda line: None)
            self.assertEqual(len(list(second[0])), 0)
            self.assertEqual(len(list(second[1])), 1)
            self.assertEqual(len(taskqueue.list_rows(home)), 1)


class AgreeMintTests(unittest.TestCase):
    def test_mint_is_deterministic_and_fits_the_start_shape(self):
        first = goaltalk.agreement_id_for("some tree", TODAY)
        again = goaltalk.agreement_id_for("some tree", TODAY)
        other = goaltalk.agreement_id_for("some tree", "2026-12-17")
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)
        self.assertTrue(projectstart._AGREE_ID.match(first))


class CliWiringTests(unittest.TestCase):
    def test_project_start_dry_run_through_cli(self):
        from umwayi import cli
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            write_agree(root)
            out = io.StringIO()
            code = cli.main(["--root", str(root), "project", "start",
                             "shop-cart", "--owner", "acme", "--dry-run"], out=out)
            self.assertEqual(code, 0)
            self.assertIn("dry run", out.getvalue())

    def test_project_lessons_through_cli(self):
        from umwayi import cli
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            planted = make_planted_project(base / "planted")
            plant_wait(planted)
            home = base / "home"
            home.mkdir()
            out = io.StringIO()
            code = cli.main(["--root", str(home), "project", "lessons",
                             str(planted), "--id", "shop"], out=out)
            self.assertEqual(code, 0)
            self.assertIn("Project shop: waits for the owner", out.getvalue())


class SourceTests(unittest.TestCase):
    def test_project_source_holds_no_host_name_or_path(self):
        source = (REPO / "umwayi" / "project.py").read_text(encoding="utf-8")
        for word in HOST_WORDS:
            self.assertNotIn(word, source)

    def test_project_source_parses_on_python_3_10(self):
        source = (REPO / "umwayi" / "project.py").read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 10))


if __name__ == "__main__":
    unittest.main()
