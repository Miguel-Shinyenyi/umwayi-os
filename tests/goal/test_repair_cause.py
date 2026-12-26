"""M0128: `goalstate.repair` names the cause of the wait it makes when a task file is ahead of the logbook."""

import unittest

from tests.goal.goalsupport import GoalCase
from umwayi import gapfeed, needsyou
from umwayi import goalpacket as gp
from umwayi import goalstate as gs

WORD = "file_ahead_of_logbook"


class RepairCauseTests(GoalCase):
    def ahead(self):
        goal = self.approved(n=1)
        t = gs.read_task(self.root, goal, "T-01")
        t.update(state="running", seq=1)
        gs.write_task(self.root, goal, "T-01", t)  # a state the logbook never recorded
        gs.repair(self.root, when=self.when, now=self.clock())
        return goal

    def test_the_state_entry_carries_the_cause_fact(self):
        goal = self.ahead()
        tv = gs.view(self.root)[goal].tasks["T-01"]
        self.assertEqual((tv.state, tv.reason, tv.cause), ("needs owner", "unclear", WORD))

    def test_cause_word_names_the_cause_for_the_repaired_task(self):
        goal = self.ahead()
        word = gapfeed.cause_word("unclear", [("cause", {"word": gs.view(self.root)[goal].tasks["T-01"].cause})])
        self.assertEqual(word, WORD)
        self.assertIn(WORD, gapfeed.title(goal, "T-01", word))

    def test_the_word_has_a_table_row_and_a_fix_sentence(self):
        self.assertIn(WORD, gp.CAUSES)
        self.assertIn(WORD, needsyou.TABLE)
        self.assertTrue(gapfeed.FIX[WORD])
        self.assertTrue(gapfeed.feedable(WORD))

    def test_another_unclear_park_has_no_cause_word(self):
        goal = self.approved(n=1)
        self.move(goal, "T-01", "needs owner", "unclear")
        tv = gs.view(self.root)[goal].tasks["T-01"]
        self.assertIsNone(tv.cause)
        self.assertIsNone(gapfeed.cause_word("unclear", []))


if __name__ == "__main__":
    unittest.main()
