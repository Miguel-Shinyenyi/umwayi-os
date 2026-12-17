"""Muse try 7, step Opt-9, item 4: `host: none` refuses pull request calls.

A project with no code host set up names `none`: every pull request
call refuses with one fixed line instead of calling `gh`, and the
owner merges each branch by hand. The creating calls return the line;
the reading calls answer nothing without calling `gh`. Standard
library and umwayi only.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import goalpr  # noqa: E402

LINE = "This project has no code host set up: open the pull request yourself."
KEYS = {"host": "none"}


def no_host_root(tmp) -> str:
    root = Path(tmp) / "planted"
    root.mkdir()
    (root / "umwayi.json").write_text(json.dumps(KEYS), encoding="utf-8")
    return str(root)


def no_gh(test):
    """Patch every way this module reaches `gh` to fail loudly if called."""
    def _boom(*args, **kwargs):
        raise AssertionError("gh must not start for host: none")
    test._old_memo = goalpr._MEMO
    goalpr._MEMO = None
    test.addCleanup(setattr, goalpr, "_MEMO", test._old_memo)
    p1 = mock.patch.object(goalpr, "_gh", side_effect=_boom)
    p2 = mock.patch.object(goalpr.shutil, "which", side_effect=_boom)
    p1.start()
    p2.start()
    test.addCleanup(p1.stop)
    test.addCleanup(p2.stop)


class NoHostTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = no_host_root(self._tmp.name)
        no_gh(self)

    def test_creating_calls_return_the_fixed_line(self):
        self.assertEqual(goalpr.NO_HOST, LINE)
        self.assertEqual(goalpr.open_draft(self.root, "G-0001", "T-01", "o/r", when="2026-12-17"), (LINE, None))
        self.assertEqual(goalpr.reopen(self.root, "G-0001", "T-01", "o/r", 7, when="2026-12-17"), LINE)
        self.assertEqual(goalpr.mark_ready(self.root, "G-0001", "T-01", "o/r", 7, when="2026-12-17"), LINE)

    def test_checking_calls_answer_nothing_without_gh(self):
        self.assertIsNone(goalpr.open_numbers("o/r", host="none"))
        self.assertIsNone(goalpr.open_split("o/r", host="none"))
        self.assertIsNone(goalpr.open_heads("o/r", host="none"))
        self.assertIsNone(goalpr.branch_open_numbers("o/r", "bot/g-0001-t-01", host="none"))
        self.assertIsNone(goalpr.adoptable_number("o/r", "bot/g-0001-t-01", host="none"))
        self.assertIsNone(goalpr.merged_prs("o/r", "bot/g-0001-t-01", host="none"))
        self.assertIsNone(goalpr.pr_state("o/r", 7, host="none"))
        self.assertEqual(goalpr.merge_answer("o/r", 7, "bot/g-0001-t-01", host="none"), ("unreadable", None))
        self.assertFalse(goalpr.idle_draft("o/r", 7, "bot/g-0001-t-01", host="none"))

    def test_slot_on_a_hostless_root_reads_nothing(self):
        self.assertEqual(goalpr.slot(self.root, "o/r", "G-0001"), (None, None, None))

    def test_a_repo_with_a_host_is_unchanged(self):
        self.assertIsNone(goalpr._host_refuses(REPO))
        with mock.patch.object(goalpr, "_gh", return_value=(0, b"[]")), \
                mock.patch.object(goalpr.shutil, "which", return_value="/usr/bin/gh"):
            self.assertEqual(goalpr.open_numbers("o/r"), [])


if __name__ == "__main__":
    unittest.main()
