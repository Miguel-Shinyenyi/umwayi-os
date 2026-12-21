"""G-0434: the e2e five run of 2026-12-21 refused the publish of a reviewed task with `merge_failed` and no cause. The task's
worktree had been removed after review and its branch was behind origin/main. Publish makes a missing worktree again before
it runs the merge tool, so a removed worktree is not the cause; this module pins that, and pins the fixed phrase that now
names how the tool ended. `origin` is a local bare repo and the merge tool is a double, so nothing here uses the network."""
import os
import unittest

from umwayi import goalpush
from tests.test_goalpublish_behind import Behind


class MissingWorktreeTests(Behind):
    def remove_worktree(self):
        self.git(self.root, "worktree", "remove", "--force", self.worktree)
        self.assertFalse(os.path.lexists(self.worktree))

    def test_a_removed_worktree_is_made_again_and_the_publish_goes_through(self):
        main = self.origin_ahead()
        self.in_review()
        self.remove_worktree()
        self.tool(0, merge=True)
        code, out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", "push"])
        [(where, _x)] = self.seen
        self.assertEqual(os.path.realpath(where), os.path.realpath(self.worktree))
        merged = self.remote_tip()
        self.git(self.root, "merge-base", "--is-ancestor", main, merged)
        self.assertIn("pushed branch", out)


class FixedPhraseTests(Behind):
    def refuse(self, code):
        self.origin_ahead()
        self.in_review()
        self.tool(code, merge=True)
        exit_code, _out, err = self.publish()
        self.assertEqual(exit_code, 2)
        self.assertIn("(merge_failed)", err)
        return err

    def test_the_refusal_names_the_exit_code(self):
        self.assertIn("How it ended: merge tool exit 2.", self.refuse(2))

    def test_the_refusal_names_a_tool_that_gave_no_exit_code(self):
        self.assertIn("How it ended: could not start or timed out.", self.refuse(None))


class ClassWordTests(unittest.TestCase):
    def test_the_words(self):
        self.assertEqual(goalpush.merge_class_of(0), "merge tool exit 0")
        self.assertEqual(goalpush.merge_class_of(64), "merge tool exit 64")
        self.assertEqual(goalpush.merge_class_of(None), "could not start or timed out")
        self.assertEqual(goalpush.merge_class_of(True), "could not start or timed out")
        self.assertEqual(goalpush.merge_class_of(-9), "could not start or timed out")
        self.assertEqual(goalpush.merge_class_of("boom"), "could not start or timed out")


if __name__ == "__main__":
    unittest.main()
