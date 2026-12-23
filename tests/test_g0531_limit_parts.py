"""G-0531: the parts of the limit swap that need no git root: the fixed limit line of `agent run`, the scribe notes that the next
helper keeps, the committed files in the scribe's diff and the uncommitted files in the hand over. Fakes only."""
import types
import unittest
from unittest import mock

from umwayi import agents, goalrun, scribe, usagepause

NOTES = """# Notes of task G-1-T-1

Agent: first-helper
Updated: x
Commit: none yet

## Timeline (time, files changed)
- 10:00:00: 1

## Files
- added umwayi/a.py (area umwayi, python)

## The last lines the builder printed (filtered)
    wrote a.py
"""


class LimitLineTests(unittest.TestCase):
    def test_the_line_is_read_as_a_usage_limit_with_no_time_when_the_text_names_none(self):
        line = agents.limit_line("u-x", "402 payment required")
        self.assertEqual(line, "Agent u-x: usage limit reached")
        self.assertEqual(usagepause.seen(line), 0)

    def test_the_line_carries_the_return_time_the_message_named(self):
        with mock.patch.object(agents.limitwindows, "parse_reset", return_value=1_800_003_600):
            line = agents.limit_line("u-x", "try again in 1 hour")
        self.assertEqual(usagepause.seen(line), 1_800_003_600)

    def test_a_fault_gives_the_plain_line(self):
        with mock.patch.object(agents.limitwindows, "parse_reset", side_effect=ValueError):
            self.assertEqual(agents.limit_line("u-x", "t"), "Agent u-x: usage limit reached")

    def test_the_texts_of_droid_and_antigravity_that_usagepause_does_not_know_are_covered_by_the_line(self):
        for text in ("You're out of free usage. Add a payment method.", "error: Individual quota reached."):
            self.assertIsNone(usagepause.seen(text))
            self.assertIsNotNone(usagepause.seen(agents.limit_line("u-x", text)))


class EarlierPartTests(unittest.TestCase):
    def test_another_helper_leaves_its_files_and_last_lines_as_a_named_part(self):
        text = "\n".join(scribe.earlier_part(NOTES, "second-helper"))
        self.assertIn("## Earlier helper first-helper", text)
        self.assertIn("umwayi/a.py", text)
        self.assertIn("wrote a.py", text)
        self.assertNotIn("Timeline", text)

    def test_the_same_helper_again_adds_no_part_of_its_own(self):
        self.assertEqual(scribe.earlier_part(NOTES, "first-helper"), [])

    def test_earlier_parts_of_the_file_stay_and_a_bad_text_gives_nothing(self):
        twice = NOTES.replace("Agent: first-helper", "Agent: second-helper") + "\n" + "\n".join(scribe.earlier_part(NOTES, "second-helper"))
        text = "\n".join(scribe.earlier_part(twice, "third-helper"))
        self.assertIn("## Earlier helper first-helper", text)
        self.assertIn("## Earlier helper second-helper", text)
        for bad in (None, 7, "", "   "):
            self.assertEqual(scribe.earlier_part(bad, "x"), [])

    def test_the_part_is_cut_to_its_cap_oldest_first(self):
        big = NOTES.replace("    wrote a.py", "\n".join("    line %d %s" % (i, "y" * 80) for i in range(400)))
        self.assertLessEqual(len("\n".join(scribe.earlier_part(big, "z")).encode("utf-8")), scribe.EARLIER_MAX + 200)


class DiffTests(unittest.TestCase):
    def test_committed_files_since_base_are_listed_after_the_waiting_ones_with_no_repeat(self):
        with mock.patch.object(goalrun.GIT, "status", return_value=[(" M", "b.py")]), \
                mock.patch.object(goalrun.GIT, "changed", return_value=[("A", "a.py"), ("M", "b.py"), ("D", "c.py")]):
            got = goalrun.scribe_diff("/nonexistent", "/nonexistent", "abc")
        self.assertEqual([(k, p) for k, p, _t in got], [("modified", "b.py"), ("added", "a.py"), ("deleted", "c.py")])

    def test_with_no_base_only_the_waiting_files_are_read_as_before(self):
        with mock.patch.object(goalrun.GIT, "status", return_value=[("??", "n.py")]), mock.patch.object(goalrun.GIT, "changed", side_effect=AssertionError):
            got = goalrun.scribe_diff("/nonexistent", "/nonexistent")
        self.assertEqual([(k, p) for k, p, _t in got], [("added", "n.py")])


class HandoverDiffTests(unittest.TestCase):
    def run_of(self):
        run = types.SimpleNamespace(root="/r", worktree="/w", base="abc")
        run._handover_diff = types.MethodType(goalrun._Run._handover_diff, run)
        return run

    def test_uncommitted_files_come_first_with_the_instruction_to_finish_and_commit_them(self):
        with mock.patch.object(goalrun.GIT, "fix_diff", return_value="@@ -1 +1 @@\n+x\n"), \
                mock.patch.object(goalrun.GIT, "status", return_value=[("??", "n.py"), (" M", "m.py")]):
            text = self.run_of()._handover_diff()
        self.assertTrue(text.startswith("Not committed yet by the earlier helper"))
        self.assertIn("  ?? n.py", text)
        self.assertIn("  M m.py", text)
        self.assertTrue(text.endswith("+x\n"))

    def test_a_clean_tree_gives_the_plain_diff_and_a_fault_gives_what_is_left(self):
        with mock.patch.object(goalrun.GIT, "fix_diff", return_value="D\n"), mock.patch.object(goalrun.GIT, "status", return_value=[]):
            self.assertEqual(self.run_of()._handover_diff(), "D\n")
        with mock.patch.object(goalrun.GIT, "fix_diff", side_effect=OSError), mock.patch.object(goalrun.GIT, "status", side_effect=OSError):
            self.assertEqual(self.run_of()._handover_diff(), "")


if __name__ == "__main__":
    unittest.main()
