"""G-0610: a wait the panel leaves to the owner says why in one fixed plain phrase. Fakes only."""
import unittest
from unittest import mock

from deploy import panelstep
from umwayi import panel


class OwnerWhyTests(unittest.TestCase):
    def test_ask_with_a_write_block(self):
        self.assertEqual(panel.owner_why("ask", {"answer": "No", "type": "tool_write"}, 0), "a rule blocks a tool that is not a read")

    def test_unclear_tester_did_not_pass(self):
        self.assertEqual(panel.owner_why("unclear", None, 0, False), "the tester did not pass")

    def test_second_wait(self):
        self.assertEqual(panel.owner_why("ask", None, 1), "a second wait of this kind")
        self.assertEqual(panel.owner_why("unclear", None, 1, True), "a second wait of this kind")

    def test_other_reasons(self):
        self.assertEqual(panel.owner_why("fix_cap"), "the fix cap is reached")
        self.assertEqual(panel.owner_why("weird"), "the owner decides")

    def test_may_answer_unchanged(self):
        self.assertFalse(panel.may_answer("ask", {"answer": "No", "type": "tool_write"}, 0))
        self.assertFalse(panel.may_answer("unclear", None, 0, False, False))


class OwnerWhyOfTests(unittest.TestCase):
    def test_reads_the_record(self):
        with mock.patch("umwayi.goalstate.read_task", return_value={"reason": "unclear", "blocked": None}), \
                mock.patch.object(panelstep, "tester_all_passed", return_value=False):
            self.assertEqual(panelstep.owner_why_of("/x", "G-1", "T-01"), "the tester did not pass")

    def test_ask_shows_the_original_cause(self):
        rec = {"reason": "ask", "blocked": {"answer": "No", "type": "tool_write"}}
        with mock.patch("umwayi.goalstate.read_task", return_value=rec), \
                mock.patch.object(panelstep, "tester_all_passed", return_value=False):
            self.assertEqual(panelstep.owner_why_of("/x", "G-1", "T-01"), "a rule blocks a tool that is not a read")

    def test_unreadable_is_closed(self):
        with mock.patch("umwayi.goalstate.read_task", side_effect=OSError):
            self.assertEqual(panelstep.owner_why_of("/x", "G-1", "T-01"), "the owner decides")


if __name__ == "__main__":
    unittest.main()
