"""G-0414: a grow pass that stops early prints one line of counts.

The real Modal slice stopped with `The pass stopped (bound) after 32 ask(s); 0 leave(s) vetted.` and nothing said which stage
used the asks. The counts line names asks per role, answers with no text, leaves in the tree, leaves the vet refused and leaves
marked vetted. Counts only: no name, no text. Standard library and umwayi only."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.test_muse_try_07_grow import FakePanel, TODAY, planted_root  # noqa: E402
from umwayi import goalgrow  # noqa: E402

LINE = re.compile(r"^Main goal pass: (\d+) asks \(there (\d+), gaps (\d+), proven (\d+), split (\d+), judge (\d+), repair (\d+)\), "
                  r"silent (\d+), leaves in the tree (\d+), vet refused (\d+), vetted (\d+)\.$")


class SilentJudges(FakePanel):
    """A panel whose judges answer with no text."""

    def __call__(self, role, prompt):
        if role == "judge":
            self.calls.append(role)
            return ""
        return super().__call__(role, prompt)


def counts_of(found):
    rows = [ln for ln in found["line"].splitlines() if ln.startswith("Main goal pass:") and " asks (there " in ln]  # G-0416: the checkpoint line also starts so
    return rows


class CountsLineTests(unittest.TestCase):
    def test_a_bound_stop_prints_the_counts_after_the_stop_line(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, max_asks=3)
            self.assertEqual(found["stopped"], "bound")
            lines = [ln for ln in found["line"].splitlines() if ln != goalgrow.LINE_FRESH]  # G-0416: a stopped fresh pass names itself first
            self.assertTrue(lines[0].startswith("The pass stopped (bound) after 3 ask(s)"), lines)
            match = LINE.match(lines[1])
            self.assertIsNotNone(match, lines)
            asks, there, gaps, proven, split, judge, repair, silent = (int(match.group(i)) for i in range(1, 9))
            self.assertEqual((asks, there, gaps, proven, split, judge, repair, silent), (3, 1, 1, 1, 0, 0, 0, 0))
        finally:
            tmp.cleanup()

    def test_judges_that_answer_nothing_are_counted_as_silent(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, SilentJudges(proven_area="public"), TODAY)
            self.assertEqual(found["stopped"], "empty")
            rows = counts_of(found)
            self.assertEqual(len(rows), 1, found["line"])
            match = LINE.match(rows[0])
            self.assertIsNotNone(match, rows)
            self.assertEqual(int(match.group(6)), 3)  # three judge asks in a row
            self.assertEqual(int(match.group(8)), 3)  # all three were silent
        finally:
            tmp.cleanup()

    def test_a_pass_that_ran_whole_prints_no_counts_line(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY)
            self.assertEqual(found["stopped"], "")
            self.assertEqual(counts_of(found), [])
        finally:
            tmp.cleanup()

    def test_the_line_holds_only_words_and_numbers_of_the_fixed_form(self):
        tmp, root = planted_root()
        try:
            found = goalgrow.grow(root, FakePanel(proven_area="public"), TODAY, max_asks=2)
            for row in counts_of(found):
                self.assertRegex(row, LINE)
                self.assertNotIn("/", row)
                self.assertNotIn("Harbour", row)
        finally:
            tmp.cleanup()


class CountsHelperTests(unittest.TestCase):
    def test_a_broken_record_reads_as_zero_and_never_raises(self):
        line = goalgrow._counts_line({}, {}, None)
        self.assertRegex(line, LINE)
        self.assertEqual(goalgrow._counts_line(None, None, None), "")


if __name__ == "__main__":
    unittest.main()
