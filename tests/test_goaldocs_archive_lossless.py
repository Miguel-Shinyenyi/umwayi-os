"""Q-1458 (guide G-0401 ask 7): the build moves the oldest status parts into docs/status-log-archive.md. No row may be lost and none may be
doubled: every row of the log before the move, the decision rows and the owner accepted rows included, is in the log plus the archive exactly once.
The fixture runs the real `goaldocs.build`. One test also audits the real move of PR 574 (parts at 63afc0fb against main) when git has both."""
from __future__ import annotations

import collections
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from umwayi import goaldocs

REPO = Path(__file__).resolve().parent.parent
BEFORE_574 = "63afc0fb"  # main before PR 574 moved ten status parts into the archive


def rows_of(text: str) -> list:
    """The table rows that start with a date: log rows, decision rows and archive rows."""
    return [line for line in text.splitlines() if line.startswith("| 20")]


def lost_or_doubled(before_text: str, after_text: str, archive_text: str) -> tuple:
    """(rows of the old log that are in neither new file, rows of the old log that are in the new files more than once)."""
    count = collections.Counter(rows_of(after_text) + rows_of(archive_text))
    old = rows_of(before_text)
    return [r for r in old if count[r] == 0], [r for r in old if count[r] > 1]


def git_show(rev: str, path: str):
    r = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=REPO, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-lossless-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("docs", "docs-parts", ".kiro", "adapters"):  # the last two are link targets that the build checks
            shutil.copytree(REPO / name, self.root / name)

    def add_parts(self, n: int) -> str:
        """Write n new parts; return the rows of the log before the build: the built log, the archive and the n new rows."""
        parts = self.root / "docs-parts" / "status-log"
        new = []
        for i in range(n):
            what = f"Owner accepted decision D{i:03d} about the fixture; a plain sentence for row {i}."
            (parts / f"fx-{i:03d}.md").write_text(f"date: 2026-12-{1 + i % 28:02d}\npr: {9000 + i}\nwhat: {what}\ntests: none\n", encoding="utf-8")
            new.append(f"| 2026-12-{1 + i % 28:02d} | {9000 + i} | {what} | |")
        return self.log() + self.archive() + "\n".join(new) + "\n"

    def log(self) -> str:
        return (self.root / "docs" / "status-log.md").read_text(encoding="utf-8")

    def archive(self) -> str:
        p = self.root / goaldocs.ARCHIVE_FILE
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def test_a_move_into_the_archive_loses_no_row_and_doubles_none(self):
        before = self.add_parts(30)  # the real log is near ARCHIVE_AT lines: 30 new rows push it over, so the build must move the oldest parts
        result = goaldocs.build(self.root)
        self.assertEqual(result.code, 0, result.lines)
        lost, doubled = lost_or_doubled(before, self.log(), self.archive())
        self.assertEqual((lost, doubled), ([], []))
        self.assertTrue([l for l in result.lines if l.startswith("docs: archived")], "the build moved nothing, so this test proves nothing")
        for i in range(30):  # every owner accepted decision line is in the log or the archive, exactly once
            marker = f"Owner accepted decision D{i:03d} "
            self.assertEqual(sum(marker in r for r in rows_of(self.log()) + rows_of(self.archive())), 1, marker)

    def test_a_second_build_moves_nothing_more_and_loses_nothing(self):
        before = self.add_parts(30)
        self.assertEqual(goaldocs.build(self.root).code, 0)
        log1, arch1 = self.log(), self.archive()
        self.assertEqual(goaldocs.build(self.root).code, 0)
        self.assertEqual((self.log(), self.archive()), (log1, arch1))
        self.assertEqual(lost_or_doubled(before, self.log(), self.archive()), ([], []))


class DetectorTests(unittest.TestCase):
    """The check itself must fail when a row is dropped or doubled."""
    OLD = "| 2026-01-02 | 2 | two |\n| 2026-01-01 | 1 | one |\n"

    def test_a_dropped_row_is_reported(self):
        self.assertEqual(lost_or_doubled(self.OLD, "| 2026-01-02 | 2 | two |\n", "| 2026-01-09 | 9 | other |\n"), (["| 2026-01-01 | 1 | one |"], []))

    def test_a_row_in_both_files_is_reported_as_doubled(self):
        self.assertEqual(lost_or_doubled(self.OLD, self.OLD, "| 2026-01-01 | 1 | one |\n"), ([], ["| 2026-01-01 | 1 | one |"]))

    def test_a_row_moved_into_the_archive_is_fine(self):
        self.assertEqual(lost_or_doubled(self.OLD, "| 2026-01-02 | 2 | two |\n", "| 2026-01-01 | 1 | one |\n"), ([], []))


class Pr574Audit(unittest.TestCase):
    MOVED = ("broker-socket-exception-approved", "budget-status-units-hint", "clearer-private-context-refusal", "default-timeout-60",
             "enforced-default-timeline-guideline", "honesty-pass-2026-11-23", "landlock-abi-probe", "planning-prompt-check-rules",
             "utc-day-test", "w78h-guard-count")

    def test_the_ten_entries_that_pr_574_moved_are_all_in_the_archive_and_no_row_was_lost(self):
        old_log = git_show(BEFORE_574, "docs/status-log.md")
        if old_log is None:
            self.skipTest(f"git has no commit {BEFORE_574} here (a shallow clone)")
        lost, doubled = lost_or_doubled(old_log, (REPO / "docs/status-log.md").read_text(encoding="utf-8"),
                                        (REPO / goaldocs.ARCHIVE_FILE).read_text(encoding="utf-8"))
        self.assertEqual((lost, doubled), ([], []))
        archive_rows = rows_of((REPO / goaldocs.ARCHIVE_FILE).read_text(encoding="utf-8"))
        for name in self.MOVED:
            part = git_show(BEFORE_574, f"docs-parts/status-log/{name}.md")
            self.assertIsNotNone(part, name)
            what = [l[len("what: "):] for l in part.splitlines() if l.startswith("what: ")][0]
            self.assertEqual(sum(what in r for r in archive_rows), 1, name)
            self.assertFalse((REPO / "docs-parts/status-log" / f"{name}.md").exists(), name)


if __name__ == "__main__":
    unittest.main()
