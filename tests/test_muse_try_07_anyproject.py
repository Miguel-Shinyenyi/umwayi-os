"""Muse try 7, step 0.2: a planted project opens a pull request in its own name.

The goal flow used to name this repository in every pull request it
opened: the header points at its logo, and the body says umwayi-os
built and opened it. These tests run on the planted web front and
database of tests/planted.py (not this repository, not Python) and
take one queue row to a published pull request with fake helpers and
a fake GitHub. No text of that pull request names this repository.
The same tests pin this repository's own text byte for byte.
Standard library and umwayi only.
"""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.planted import make_planted_project  # noqa: E402
from umwayi import anyproject, goalcombine, goalpr, goalstate as gs, taskqueue  # noqa: E402
from umwayi import goalpacket as gp  # noqa: E402

GOAL, TASK, TODAY = "G-0012", "T-01", "2026-12-16"
HOST_WORDS = ("umwayi-os", "Miguel-Shinyenyi", "raw.githubusercontent.com",
              "umwayi-os@", "amwayi-logo")
TASKFILE = {"packet": {"goal": "Show one item in the cart page.",
                       "checks": ["The cart page shows one item after adding.",
                                  "The schema holds the cart table."],
                       "budget_uu": 40},
            "tip": "b" * 40, "spent_uu": 12}
GOALFILE = {"builder": "acme-builder", "tester": "acme-tester", "guide": "acme-guide"}
VERDICTS = ((1, "pass"), (2, "pass"))

STORY = ("Before this change the cart page showed nothing after adding, so a shopper could not tell the cart held "
         "anything and left without buying, which cost the shop sales every day it stayed broken in that state.\n\n"
         "Think of a market stall where the shopkeeper puts an apple in a bag behind the counter and shows an empty "
         "counter, so the buyer walks away hungry although the bag is full and paid for in that same moment.\n\n"
         "The picture stops being true in one place: a stall keeper sees the bag, and this change only shows the "
         "count it wrote down at the time, which may lag behind the real cart when two tabs add at once.\n\n"
         "It does not change what the cart holds, and it does not change the schema. It only shows the count where "
         "the shopper looks first.")


def planted_root(tmp, name="acme-shop"):
    """A planted project whose own files name it, not this repository."""
    root = make_planted_project(Path(tmp.name) / "planted")
    (root / "umwayi.json").write_text(json.dumps({"memory_dir": "memory",
                                                  "private_paths": [],
                                                  "project_name": name,
                                                  "pr_header": f"Made with {name}"}),
                                       encoding="utf-8")
    return root


def open_published(root, repo, story):
    """Open the draft through the real open_draft with a fake GitHub; return (word, title, body)."""
    branch = gp.branch_name(GOAL, TASK)
    tv = types.SimpleNamespace(state="in review", branch=branch)
    view = {GOAL: types.SimpleNamespace(stopped=None, tasks={TASK: tv})}
    seen = {}

    def fake_gh(argv):
        body = Path(argv[argv.index("--body-file") + 1]).read_text(encoding="utf-8")
        title = argv[argv.index("--title") + 1]
        seen["title"], seen["body"] = title, body
        return 0, f"https://github.com/{repo}/pull/7\n".encode("utf-8")

    with mock.patch.object(goalpr.kill, "state", return_value="off"), \
            mock.patch.object(goalpr.kill, "stopped", return_value=False), \
            mock.patch.object(goalpr.gs, "view", return_value=view), \
            mock.patch.object(goalpr, "_origin_on_github", return_value=True), \
            mock.patch.object(goalpr.goalpublish, "decide", return_value="yes"), \
            mock.patch.object(goalpr.shutil, "which", return_value="/usr/bin/fake-gh"), \
            mock.patch.object(goalpr.gs, "read_task", return_value=TASKFILE), \
            mock.patch.object(goalpr.gs, "read_goal", return_value=GOALFILE), \
            mock.patch.object(goalpr, "builder_story", return_value=story), \
            mock.patch.object(goalpr, "_log", return_value=True), \
            mock.patch.object(goalpr, "_gh", side_effect=fake_gh):
        word = goalpr.open_draft(str(root), GOAL, TASK, repo, when=TODAY,
                                 verdicts=VERDICTS, files=2)
    return word, seen.get("title", ""), seen.get("body", "")


class BrandTests(unittest.TestCase):
    def test_this_repository_brand_is_the_default(self):
        self.assertEqual(anyproject.brand(REPO), {"name": "umwayi-os", "header": None})
        self.assertEqual(anyproject.HEADER, goalpr.HEADER)

    def test_an_unreadable_or_bad_project_file_falls_back_to_the_default(self):
        for root in ("/nonexistent-root", tempfile.gettempdir()):
            with self.subTest(root=root):
                self.assertEqual(anyproject.brand(root), {"name": "umwayi-os", "header": None})
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            (root / "umwayi.json").write_text('{"project_name": "bad name!"}', encoding="utf-8")
            self.assertEqual(anyproject.brand(root), {"name": "umwayi-os", "header": None})
            (root / "umwayi.json").write_text("not json", encoding="utf-8")
            self.assertEqual(anyproject.brand(root), {"name": "umwayi-os", "header": None})
        finally:
            tmp.cleanup()

    def test_a_project_header_wins_over_the_logo_line(self):
        self.assertEqual(anyproject.header_for("acme-shop", "Made with acme-shop"), "Made with acme-shop")
        self.assertEqual(anyproject.header_for("umwayi-os"), goalpr.HEADER)
        self.assertEqual(anyproject.header_for("acme-shop"), "Made with acme-shop")
        for bad in ("", "has\nnewline", "x" * 301):
            with self.subTest(bad=bad[:12]):
                with self.assertRaises(ValueError):
                    anyproject.header_for("acme-shop", bad)
                if bad != "":
                    with self.assertRaises(ValueError):
                        anyproject.say("bad name!", "text")

    def test_the_default_text_passes_through_byte_for_byte(self):
        text = "umwayi-os built it. umwayi-os opened it. By an umwayi-os goal."
        self.assertEqual(anyproject.say("umwayi-os", text), text)
        self.assertEqual(anyproject.say("acme-shop", text), "acme-shop built it. acme-shop opened it. By an acme-shop goal.")


class DefaultTextTests(unittest.TestCase):
    def test_this_repository_text_is_today_bytes(self):
        title, body = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 2)
        self.assertTrue(body.startswith(goalpr.HEADER))
        self.assertIn("umwayi-os built this change itself", body)
        self.assertIn("By an umwayi-os goal", body)
        self.assertTrue(body.rstrip().endswith(f"Built-by: umwayi-os goal {GOAL} task {TASK}"))
        again = goalpr.pr_text(GOAL, TASK, TASKFILE, GOALFILE, VERDICTS, 2,
                               project="umwayi-os", header=None)
        self.assertEqual(again, (title, body))


class PlantedProjectTests(unittest.TestCase):
    def test_a_queue_row_reaches_a_published_pull_request_in_its_own_name(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = planted_root(tmp)
            row = taskqueue.add(root, "task", "Show one item in the cart page.",
                                "File the cart page count from the vetted shop node.", TODAY)
            back = taskqueue.list_rows(root, status="open", kind="task")
            self.assertEqual(back, [row])
            word, title, body = open_published(root, "acme/shop", STORY)
            self.assertEqual(word, ("opened", 7))
            for w in HOST_WORDS:
                with self.subTest(word=w):
                    self.assertNotIn(w, title)
                    self.assertNotIn(w, body)
            self.assertIn("acme-shop", body)
            self.assertIn("Made with acme-shop", body)
            self.assertIn("Think of a market stall", body)
            self.assertIn(f"{GOAL} {TASK}", title)
        finally:
            tmp.cleanup()

    def test_a_planted_goal_pull_request_names_nothing_of_this_repository(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = planted_root(tmp)
            with mock.patch.object(gs, "read_goal", return_value=dict(GOALFILE)), \
                    mock.patch.object(gs, "read_task", return_value=dict(TASKFILE)), \
                    mock.patch.object(goalpr, "builder_story", return_value=None):
                title, body = goalcombine.combine_text(root, GOAL, [TASK])
            for w in HOST_WORDS:
                with self.subTest(word=w):
                    self.assertNotIn(w, title)
                    self.assertNotIn(w, body)
            self.assertIn("acme-shop built this goal itself", body)
        finally:
            tmp.cleanup()

    def test_a_default_goal_pull_request_keeps_today_words(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            root = Path(tmp.name)
            with mock.patch.object(gs, "read_goal", return_value=dict(GOALFILE)), \
                    mock.patch.object(gs, "read_task", return_value=dict(TASKFILE)), \
                    mock.patch.object(goalpr, "builder_story", return_value=None):
                _title, body = goalcombine.combine_text(root, GOAL, [TASK])
            self.assertIn("umwayi-os built this goal itself", body)
            self.assertIn("umwayi-os opened this pull request itself", body)
        finally:
            tmp.cleanup()


class SourceTests(unittest.TestCase):
    SOURCE = Path(__file__).resolve().parent.parent / "umwayi" / "anyproject.py"

    def test_parses_under_python_3_10_and_imports_stdlib_only(self):
        text = self.SOURCE.read_text(encoding="utf-8")
        ast.parse(text, feature_version=(3, 10))
        roots = set()
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                roots.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertTrue(roots)
        self.assertEqual(roots - {"__future__", "json", "re", "pathlib"}, set())

    def test_starts_no_process_and_names_no_git_command(self):
        text = self.SOURCE.read_text(encoding="utf-8")
        for mark in ("subprocess", "os.system", "os.popen", "shutil.which", '"branch"', "'branch'"):
            self.assertNotIn(mark, text)


if __name__ == "__main__":
    unittest.main()
