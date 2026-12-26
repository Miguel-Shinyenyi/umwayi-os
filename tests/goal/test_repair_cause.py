"""M0128: `goalstate.repair` names the cause of the wait it makes when a task file is ahead of the logbook."""

import unittest

from tests.goal.goalsupport import GoalCase
from umwayi import gapfeed, logbook, needsyou, taskqueue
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

    def test_a_real_logbook_repair_parks_the_task_with_the_cause_word_and_its_gap_row(self):  # G-0711e ask 2
        goal = self.approved(n=1)
        before = len(logbook.read_checked(self.root))
        t = gs.read_task(self.root, goal, "T-01")
        t.update(state="running", seq=1)
        gs.write_task(self.root, goal, "T-01", t)  # the file is ahead: the logbook has no move to running
        self.assertEqual(gs.view(self.root)[goal].tasks["T-01"].state, "queued")
        done = gs.repair(self.root, when=self.when, now=self.clock())
        self.assertIn(f"{goal} T-01 file ahead", done)
        tv = gs.view(self.root)[goal].tasks["T-01"]
        self.assertEqual((tv.state, tv.reason, tv.cause), ("needs owner", "unclear", WORD))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")
        text = gapfeed.title(goal, "T-01", WORD)
        self.assertIn(WORD, text)
        row = taskqueue.find_open(self.root, "task", text)
        self.assertIsNotNone(row, "the cause word must feed one gap row under this title")
        self.assertGreater(len(logbook.read_checked(self.root)), before)

    def test_every_repair_of_a_file_ahead_writes_one_named_logbook_line(self):  # G-0711e ask 1
        goal = self.approved(n=1)
        t = gs.read_task(self.root, goal, "T-01")
        t.update(state="running", seq=3)
        gs.write_task(self.root, goal, "T-01", t)
        gs.repair(self.root, when=self.when, now=self.clock())
        gs.repair(self.root, when=self.when, now=self.clock())  # idempotent: no second line
        lines = [e.added for e in logbook.read_checked(self.root) if " repair, file position " in e.added]
        self.assertEqual(lines, [f"Goal {goal} task T-01: repair, file position 3, logbook position 0, logbook won"])
        self.assertEqual(gs.repairs_logged(self.root), 1)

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
