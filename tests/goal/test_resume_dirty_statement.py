"""G-0179 T-02: the goals doc says what a resumed builder inherits on restart."""
import unittest
from pathlib import Path

GOALS = Path(__file__).resolve().parents[2] / "docs" / "goals.md"
HEADING = "### A task whose supervisor ended goes on"


class ResumedBuilderStatementTests(unittest.TestCase):
    def test_the_resume_section_says_the_builder_inherits_a_dirty_worktree(self):
        text = GOALS.read_text(encoding="utf-8")
        self.assertIn(HEADING, text)
        section = text.split(HEADING, 1)[1].split("\n### ", 1)[0]
        self.assertIn("A resumed builder inherits a dirty worktree", section)
        self.assertIn("Nothing resets or cleans it", section)


if __name__ == "__main__":
    unittest.main()
