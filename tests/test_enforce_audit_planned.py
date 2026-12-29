"""G-M0203-T-01: the enforce audit design note marks a proposed test as planned and not built wherever it names it.

docs/enforce-audit-design.md names tests/test_no_em_dash.py, which is not a file in the repo, and it already marks
tests/test_stdlib_only.py the same way. This module reads the note and fails when a line names one of those two tests
without the mark, when the mark is only a partial word, or when the mark sits in another cell of the same line, so the
note cannot drift from what is built. Standard library only; no network.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NOTE = REPO / "docs" / "enforce-audit-design.md"
EM_DASH_TEST = "tests/test_no_em_dash.py"
STDLIB_TEST = "tests/test_stdlib_only.py"
PLANNED = "planned and not built"
# the stdlib row of the note also says "is planned, not built", so both shapes count there
PLANNED_RE = re.compile(r"planned( and|,)? not built")


def cells(text, name):
    """(line number, the table cell or line rest that follows each naming of `name`) in `text`."""
    out = []
    for n, line in enumerate(text.split("\n"), 1):
        start = 0
        while True:
            i = line.find(name, start)
            if i < 0:
                break
            rest = line[i + len(name):]
            out.append((n, rest.split("|", 1)[0]))
            start = i + len(name)
    return out


def problems(text):
    """Every way the note breaks the planned and not built marks, as text. Empty means the note is honest."""
    out = []
    for test, marked in ((EM_DASH_TEST, lambda cell: PLANNED in cell),
                         (STDLIB_TEST, lambda cell: bool(PLANNED_RE.search(cell)))):
        hits = cells(text, test)
        if not hits:
            out.append(f"the note never names {test}")
        for n, cell in hits:
            if not marked(cell):
                out.append(f"line {n} names {test} without the planned and not built mark")
    return out


def drop_mark(text, name, mark, replacement="proposed"):
    """A copy of `text` with the first `mark` of the first line naming `name` replaced by `replacement`."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if name in line and mark in line:
            lines[i] = line.replace(mark, replacement, 1)
            return "\n".join(lines)
    raise AssertionError(f"no line names {name} with the mark {mark!r}")


def mark_in_another_cell(name):
    """One table row where the mark sits in a later cell of the same line instead of the cell that follows the
    naming of `name`: the naming's own cell is blank, so the row must be reported."""
    return f"| `{name}` | planned and not built | every file of git ls-files that decodes as UTF-8 | a failing test |\n"


class NoteMarkTests(unittest.TestCase):
    def test_the_note_marks_every_name_of_a_proposed_test_as_planned_and_not_built(self):
        self.assertEqual(problems(NOTE.read_text(encoding="utf-8")), [])

    def test_planted_fault_a_line_without_the_mark_is_found(self):
        text = NOTE.read_text(encoding="utf-8")
        found = problems(drop_mark(text, EM_DASH_TEST, PLANNED))
        self.assertTrue(found, "a line naming the em dash test without the mark was not reported")
        self.assertTrue(any(EM_DASH_TEST in p for p in found), found)
        # a partial mark, only the word planned, is not the mark either
        found = problems(drop_mark(text, EM_DASH_TEST, PLANNED, "planned"))
        self.assertTrue(any(EM_DASH_TEST in p for p in found), found)
        # a mark in a later cell of the same line does not mark the naming's own cell
        found = problems(mark_in_another_cell(EM_DASH_TEST))
        self.assertTrue(any(EM_DASH_TEST in p for p in found), found)

    def test_planted_fault_the_stdlib_mark_dropped_is_found(self):
        text = NOTE.read_text(encoding="utf-8")
        found = problems(drop_mark(text, STDLIB_TEST, PLANNED))
        self.assertTrue(found, "a dropped stdlib mark was not reported")
        self.assertTrue(any(STDLIB_TEST in p for p in found), found)
        # a partial stdlib mark, only the word planned, is not the mark either
        found = problems(drop_mark(text, STDLIB_TEST, PLANNED, "planned"))
        self.assertTrue(any(STDLIB_TEST in p for p in found), found)

    def test_planted_fault_a_note_that_never_names_the_test_is_found(self):
        text = NOTE.read_text(encoding="utf-8").replace(EM_DASH_TEST, "tests/test_some_other.py")
        found = problems(text)
        self.assertTrue(any("never names" in p for p in found), found)


class NotBuiltYetTests(unittest.TestCase):
    def test_the_em_dash_test_is_not_a_file_while_the_note_calls_it_planned(self):
        self.assertFalse((REPO / "tests" / "test_no_em_dash.py").exists(),
                         "tests/test_no_em_dash.py exists; the note must then drop the planned and not built mark")
        hits = cells(NOTE.read_text(encoding="utf-8"), EM_DASH_TEST)
        self.assertTrue(hits, "the note never names tests/test_no_em_dash.py")
        self.assertTrue(any(PLANNED in cell for _n, cell in hits),
                        "the note does not say tests/test_no_em_dash.py is planned and not built")


if __name__ == "__main__":
    unittest.main()
