"""G-0664 (owner 2026-12-25): a builder builds with the tests in mind, reads the tests that pin the area while it writes, runs only the one
module it wrote, and leaves the rest to CI. The shared diligence block says so to a builder, a tester and a guide."""
from __future__ import annotations

import unittest

from umwayi import diligence


class TestsInMindTests(unittest.TestCase):
    def test_the_builder_block_says_it_in_fixed_words(self):
        for role in ("builder", "tester", "guide"):
            text = diligence.block(role)
            self.assertIn("4. Build with the tests in mind", text, role)
            self.assertIn("Run only the one test module you wrote. CI runs the rest.", text, role)

    def test_the_block_stays_short_enough_for_an_argv_helper(self):
        for role in ("builder", "tester", "guide"):
            self.assertLess(len(diligence.block(role)), diligence.MAX_CHARS, role)

    def test_a_judge_block_is_not_changed(self):
        self.assertNotIn("Build with the tests in mind", diligence.JUDGE_BLOCK)


if __name__ == "__main__":
    unittest.main()
