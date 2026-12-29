"""N45 (guide note, row G-0423, note 1): no status row is lost. A row of docs/status-log.md or docs/status-log-archive.md at the merge base that is
missing from BOTH files at HEAD fails the build. A row is a table line, keyed by its date and the first 60 characters of its `what` cell (the pull
request number is not in the key: the integration renumbers it). A row that moved to the archive is still there. Emulates `git merge-base`: the
common ancestor is what the change is measured against, as in a three way merge. When HEAD is the base (a build of main itself), its first parent is
the base. A checkout with no history, or no `origin/main`, skips the check and says so."""
import collections
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FILES = ("docs/status-log.md", "docs/status-log-archive.md")
KEY_LEN = 60


def git(*args):
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def row_keys(text) -> collections.Counter:
    """{(date, first 60 characters of what): count} over the table rows of a status page."""
    out = collections.Counter()
    for line in (text or "").splitlines():
        if not line.startswith("| 20"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3:
            out[(cells[0], cells[2][:KEY_LEN])] += 1
    return out


def rows_at(ref) -> collections.Counter:
    total = collections.Counter()
    for rel in FILES:
        total += row_keys(git("show", f"{ref}:{rel}"))
    return total


def lost_rows(base, now) -> list:
    """The rows of `base` that `now` has fewer of (each as 'date | first 60 characters')."""
    gone = base - now
    return sorted(f"{d} | {w}" for (d, w), n in gone.items() for _ in range(n))


def base_ref():
    head = (git("rev-parse", "HEAD") or "").strip()
    main = (git("rev-parse", "--verify", "-q", "origin/main") or "").strip()
    if not head or not main:
        return None
    base = (git("merge-base", "HEAD", "origin/main") or "").strip()
    if base == head:
        parent = (git("rev-parse", "--verify", "-q", "HEAD^1") or "").strip()
        base = parent or head
    return base or None


class RowKeys(unittest.TestCase):
    def test_a_row_is_keyed_by_date_and_what_not_by_the_pull_request(self):
        a = row_keys("| 2026-12-08 | 12 | Did a thing. | t |\n| --- | --- | --- | --- |\n")
        b = row_keys("| 2026-12-08 | 99 | Did a thing. | t |\n")
        self.assertEqual(a, b)

    def test_a_missing_row_is_named_and_a_moved_row_is_not(self):
        base = row_keys("| 2026-12-08 | 1 | One. | t |\n| 2026-12-08 | 2 | Two. | t |\n")
        moved = row_keys("| 2026-12-08 | 1 | One. | t |\n") + row_keys("| 2026-12-08 | 2 | Two. | t |\n")
        self.assertEqual(lost_rows(base, moved), [])
        self.assertEqual(lost_rows(base, row_keys("| 2026-12-08 | 1 | One. | t |\n")), ["2026-12-08 | Two."])

    def test_a_row_written_twice_is_lost_when_one_copy_goes(self):
        base = row_keys("| 2026-12-08 | 1 | Same. | t |\n| 2026-12-08 | 2 | Same. | t |\n")
        self.assertEqual(lost_rows(base, row_keys("| 2026-12-08 | 1 | Same. | t |\n")), ["2026-12-08 | Same."])

    def test_text_that_is_no_row_is_ignored(self):
        self.assertEqual(row_keys("# Status log\n\n| date | PR | what | tests |\n| --- | --- | --- | --- |\nplain\n"), collections.Counter())


class NoRowLost(unittest.TestCase):
    def test_every_row_of_the_merge_base_is_still_in_the_log_or_the_archive(self):
        base = base_ref()
        if base is None:
            self.skipTest("no history or no origin/main in this checkout")
        before = rows_at(base)
        if not before:
            self.skipTest("the base has no status rows")
        lost = lost_rows(before, rows_at("HEAD"))
        self.assertEqual(lost, [], f"{len(lost)} status rows of {base[:8]} are in neither docs/status-log.md nor docs/status-log-archive.md. "
                                  "Restore the part files (docs-parts/status-log/) or the archive rows, then run python3 -m umwayi goal docs build.")


if __name__ == "__main__":
    unittest.main()
