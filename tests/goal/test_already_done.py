"""A build that changed no file of its task, with every listed file already there, ends as `already_done` (G-M0110)."""

import os
import tempfile
import unittest

from umwayi import goalpacket as gp
from umwayi import goalrun as gr

CODE, TEST = "umwayi/piece1.py", "tests/goal/test_piece1.py"
OWN = ("docs-parts/status-log/G-0001-T-01.md", "docs-parts/known-limits/G-0001-T-01.md")


class AlreadyDoneTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tree = self.tmp.name

    def make(self, *paths):
        for p in paths:
            full = os.path.join(self.tree, p)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write("x\n")

    def test_only_own_files_changed_and_every_listed_file_exists(self):
        self.make(CODE, TEST)
        self.assertTrue(gr.already_done([OWN[0], OWN[1]], (CODE, TEST), OWN, self.tree))

    def test_nothing_changed_at_all_and_every_listed_file_exists(self):
        self.make(CODE, TEST)
        self.assertTrue(gr.already_done([], (CODE, TEST), OWN, self.tree))

    def test_a_changed_listed_file_is_work(self):
        self.make(CODE, TEST)
        self.assertFalse(gr.already_done([OWN[0], CODE], (CODE, TEST), OWN, self.tree))

    def test_a_missing_listed_file_is_left_to_nothing_built(self):
        self.make(CODE)
        self.assertFalse(gr.already_done([OWN[0]], (CODE, TEST), OWN, self.tree))
        self.assertTrue(gr.nothing_built([OWN[0]], (CODE, TEST), OWN, self.tree))

    def test_a_path_under_a_listed_folder_is_work(self):
        self.make(CODE)
        self.assertFalse(gr.already_done(["docs/new/a.md"], (CODE, "docs/new/"), OWN, self.tree))

    def test_a_packet_of_only_a_folder_is_not_judged(self):
        self.assertFalse(gr.already_done([], ("docs/new/",), OWN, self.tree))

    def test_values_that_cannot_be_read_are_false(self):
        for changed, files in ((None, (CODE,)), ([], None), ([], (7, None, ""))):
            with self.subTest(changed=changed, files=files):
                self.assertFalse(gr.already_done(changed, files, OWN, self.tree))

    def test_the_cause_is_failed_with_the_reason_empty(self):
        self.assertEqual(gp.CAUSES["already_done"], ("failed", "empty"))
        self.assertEqual(gp.reason_for("already_done"), ("failed", "empty"))


if __name__ == "__main__":
    unittest.main()
