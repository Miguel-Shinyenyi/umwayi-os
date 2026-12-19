"""G-0353: a goal made on Modal is `G-M0001`, so a Mac goal and a Modal goal never share a claim name, a branch or a folder."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalclaim, goalgit, goalpacket, goalpr, goalstate, taskqueue


class IdTests(unittest.TestCase):
    def test_number_side_and_key(self):
        self.assertEqual((goalstate.goal_number("G-0007"), goalstate.goal_side("G-0007")), (7, ""))
        self.assertEqual((goalstate.goal_number("G-M0007"), goalstate.goal_side("G-M0007")), (7, "M"))
        self.assertLess(goalstate.goal_key("G-0007"), goalstate.goal_key("G-M0007"))
        self.assertLess(goalstate.goal_key("G-M0007"), goalstate.goal_key("G-0008"))

    def test_the_side_word_is_one_capital_letter(self):
        self.assertEqual(goalstate.goal_side_word({"UMWAYI_QUEUE_SIDE": "M"}), "M")
        for bad in ("", "m", "MM", "1", None):
            self.assertEqual(goalstate.goal_side_word({"UMWAYI_QUEUE_SIDE": bad} if bad is not None else {}), "")


class AllocationTests(unittest.TestCase):
    def ids(self, existing, logged=(), side=None):
        with mock.patch.object(goalstate, "list_goals", return_value=list(existing)), \
                mock.patch.object(goalstate, "_logged_goal_ids", return_value=set(logged)):
            return goalstate.next_goal_id(Path("/nowhere"), side)

    def test_the_mac_counts_only_its_own_goals(self):
        self.assertEqual(self.ids(["G-0001", "G-0002", "G-M0009"], side=""), "G-0003")

    def test_modal_counts_only_its_own_goals(self):
        self.assertEqual(self.ids(["G-0001", "G-0002", "G-M0009"], side="M"), "G-M0010")
        self.assertEqual(self.ids(["G-0001"], side="M"), "G-M0001")

    def test_the_logbook_counts_too(self):
        self.assertEqual(self.ids([], logged=["G-M0004"], side="M"), "G-M0005")

    def test_the_env_word_decides_when_no_side_is_given(self):
        with mock.patch.dict("os.environ", {"UMWAYI_QUEUE_SIDE": "M"}):
            self.assertEqual(self.ids(["G-0001"]), "G-M0001")
        env = {k: v for k, v in __import__("os").environ.items() if k != "UMWAYI_QUEUE_SIDE"}
        with mock.patch.dict("os.environ", env, clear=True):
            self.assertEqual(self.ids(["G-0001"]), "G-0002")


class PatternTests(unittest.TestCase):
    def test_every_id_pattern_takes_both_forms(self):
        for goal in ("G-0001", "G-M0001"):
            self.assertTrue(goalstate._GOAL_ID.fullmatch(goal))
            self.assertTrue(goalpacket._GOAL_ID.fullmatch(goal))
            self.assertTrue(taskqueue._GAP_GOAL.match(goal))
        self.assertFalse(goalstate._GOAL_ID.fullmatch("G-m0001"))
        self.assertFalse(goalstate._GOAL_ID.fullmatch("G-MM0001"))

    def test_the_branch_and_its_ids_round_trip(self):
        branch = goalgit.task_branch("G-M0001", "T-02")
        self.assertEqual(branch, "umwayi/g-m0001-t-02")
        self.assertEqual(goalgit.fix_ids(branch), ("G-M0001", "T-02"))
        self.assertEqual(goalgit.fix_ids("umwayi/g-0001-t-02"), ("G-0001", "T-02"))
        self.assertEqual(goalpr.goal_of_head(branch), "G-M0001")
        self.assertEqual(goalpr.task_of_head(branch), "T-02")
        self.assertEqual(goalgit.worktree_name("G-M0001", "T-02"), "g-m0001-t-02")

    def test_the_two_sides_never_share_a_branch_or_a_claim_name(self):
        self.assertNotEqual(goalgit.task_branch("G-0001", "T-01"), goalgit.task_branch("G-M0001", "T-01"))
        self.assertNotEqual(goalclaim.REF_PREFIX + "G-0001", goalclaim.REF_PREFIX + "G-M0001")

    def test_the_claim_reads_a_modal_goal(self):
        self.assertTrue(goalclaim._GOAL.fullmatch("G-M0001"))
        msg = "umwayi claim G-M0001 side=M at=2026-12-19T10:00:00Z"
        self.assertIsNotNone(goalclaim._GOAL.search(msg))

    def test_the_start_rows_read_both_forms(self):
        m = taskqueue._START_ROW.fullmatch("Goal G-M0003 could not start its planning run (rules_said_ask)")
        self.assertEqual(m.group(1), "M0003")
        self.assertLess(taskqueue._goal_key("0002"), taskqueue._goal_key("M0002"))
        self.assertLess(taskqueue._goal_key("M0002"), taskqueue._goal_key("0003"))


if __name__ == "__main__":
    unittest.main()
