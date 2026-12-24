"""G-0567, Q-1271 (Modal run e2e20): a goal planned from a gap row whose own task parks as fix_cap or failed_scope adds NO new gap row
(G-M0065 and G-M0067 filled the cap of 5 and waited for a free row). The first such goal leaves its row open for one replan; a second goal
of the row that parked closes the row, with one fixed line, and frees its slot."""
from umwayi import gapfeed, goalstate as gs, taskqueue
from tests.test_g0525_stuck_tasks import Stuck


class GapOfGap(Stuck):
    def parked_row(self):
        parked = self.g_approved()
        gs.change_state(self.root, parked, "T-01", "needs owner", "leftover", when=self.when, now=self.clock())
        return parked, self.gaps()[0]

    def test_a_goal_of_a_gap_row_that_parks_adds_no_gap_row_and_keeps_the_row_for_one_replan(self):
        _parked, row = self.parked_row()
        goal, _text = self.plan_again()
        self.said.clear()
        self.assertIsNone(gapfeed.feed(self.root, goal, "T-01", "fix_cap", [], self.when))
        self.assertIsNone(gapfeed.feed_failed(self.root, goal, "T-01", "scope", False, self.when))
        self.assertEqual([r.id for r in self.gaps()], [row.id])
        self.assertEqual(self.said.count(gapfeed.LINE_ROW_KEPT % (row.id, goal, "fix_cap")), 1, self.said)

    def test_the_second_goal_of_the_row_that_parks_closes_the_row_and_frees_the_slot(self):
        _parked, row = self.parked_row()
        first, _t = self.plan_again()
        gs.stop_goal(self.root, first, "owner", when=self.when, now=int(self.clock()))
        second, _t = self.plan_again()
        self.said.clear()
        self.assertIsNone(gapfeed.feed(self.root, second, "T-01", "fix_cap", [], self.when))
        self.assertEqual(self.gaps(), [])
        self.assertEqual({r.id: r for r in taskqueue.list_rows(self.root)}[row.id].status, "closed")
        self.assertIn(f"Gap row {row.id} closed: its goal {second} parked too (cause fix_cap)", self.said)

    def test_a_goal_not_planned_from_a_gap_row_is_fed_as_before(self):
        goal = self.g_approved()
        row_id = gapfeed.feed(self.root, goal, "T-01", "fix_cap", [], self.when)
        self.assertIsNotNone(row_id)
        self.assertEqual(len(self.gaps()), 1)

    def test_other_words_of_a_goal_of_a_gap_row_are_fed(self):
        _parked, row = self.parked_row()
        goal, _t = self.plan_again()
        self.assertIsNotNone(gapfeed.feed(self.root, goal, "T-01", "check_unclear", [], self.when))
        self.assertEqual(len(self.gaps()), 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
