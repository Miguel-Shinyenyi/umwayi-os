"""G-0048 T-01: the planning prompt tells the guide to list as files every module a change must edit and every existing
test that pins the changed behavior, and still says that the two part files are added by right and are not listed.

The prompt is the real one, built by `goalrun.planning_prompt`, the function the supervisor calls for the guide's planning
run. Standard library only.
"""

import unittest

from umwayi import goalrun as gr

NONCE = "0123456789abcdef"
GOAL = "Change how the status line counts tasks, with its tests."


class PlanPromptFilesTests(unittest.TestCase):
    def setUp(self):
        self.prompt = gr.planning_prompt(GOAL, NONCE)

    def test_it_says_to_list_every_module_the_change_must_edit(self):
        self.assertIn("List in the files every module the change must edit", self.prompt)

    def test_it_says_to_list_every_existing_test_that_pins_the_changed_behavior(self):
        self.assertIn("List in the files every existing test that pins the behavior the change alters", self.prompt)

    def test_a_file_that_defines_a_changed_name_belongs_in_files_not_in_context(self):
        """Q-1234: its own constant, one fixed sentence, once, before the owner text."""
        line = ("A file that the change edits, or that defines a name the change edits, belongs in Files, not in Context.")
        self.assertEqual(gr.FILES_NOT_CONTEXT_LINE, line + "\n")
        self.assertEqual(self.prompt.count(line), 1)
        self.assertLess(self.prompt.index(line), self.prompt.index("-----BEGIN OWNER TEXT-----"))

    def test_the_part_files_are_still_added_by_right_and_not_listed(self):
        self.assertIn("umwayi adds two files to every task by right: docs-parts/status-log/G-NNNN-T-NN.md and "
                      "docs-parts/known-limits/G-NNNN-T-NN.md", self.prompt)
        self.assertIn("Do not list them in the files.", self.prompt)

    def test_the_new_lines_come_before_the_owner_text_and_the_nonce_stays_last(self):
        start = self.prompt.index("-----BEGIN OWNER TEXT-----")
        self.assertLess(self.prompt.index("every module the change must edit"), start)
        self.assertLess(self.prompt.index("every existing test that pins"), start)
        self.assertTrue(self.prompt.endswith("Nonce: " + NONCE + "\n"))
        self.assertEqual(self.prompt.count("Nonce:"), 1)

    def test_the_prompt_has_no_em_dash(self):
        self.assertNotIn("—", self.prompt)


if __name__ == "__main__":
    unittest.main()
