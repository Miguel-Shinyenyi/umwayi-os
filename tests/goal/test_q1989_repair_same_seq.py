"""Q-1989 (e2e63, e2e64): a task file that differs from the logbook at the SAME position is made to agree, the logbook wins (W9.R13.5).

On Modal the file of G-M0219 T-01 said `failed (empty)` at seq 10 and the logbook said `needs owner (fix_cap)` at seq 10 (the logbook was cut back
before a bad entry, the file was not). `repair` mended a file that was ahead or behind but not one that differed at an equal position, so PR 614
refused every write for the task and three loops asked for its fix try about every 30 seconds for ever."""
import unittest

from tests.goal import cmdsupport as cs
from umwayi import goalstate as gs
from umwayi import logbook


class SameSeqTests(cs.CmdCase):
    def diverged(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, state="failed", reason="empty", approval=None))  # same seq, another state
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["seq"], t["seq"])
        return goal

    def chain_parses(self):
        gs.parse_entries(logbook.read_checked(self.root))

    def test_a_file_that_differs_at_the_same_position_is_made_to_say_what_the_logbook_says(self):
        goal = self.diverged()
        done = gs.repair(self.root, when=self.when, now=self.clock())
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "fix_cap"))
        self.assertIn(f"{goal} T-01 file differs", done)
        self.chain_parses()

    def test_the_repair_writes_one_repair_entry_and_a_second_repair_changes_nothing(self):
        goal = self.diverged()
        before = gs.repairs_logged(self.root)
        gs.repair(self.root, when=self.when, now=self.clock())
        self.assertEqual(gs.repairs_logged(self.root), before + 1)
        size = (self.root / "LOGBOOK.md").stat().st_size
        self.assertEqual(gs.repair(self.root, when=self.when, now=self.clock()), [])
        self.assertEqual((self.root / "LOGBOOK.md").stat().st_size, size)

    def test_an_agreeing_task_is_not_touched(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        size = (self.root / "LOGBOOK.md").stat().st_size
        self.assertEqual(gs.repair(self.root, when=self.when, now=self.clock()), [])
        self.assertEqual((self.root / "LOGBOOK.md").stat().st_size, size)

    def test_after_the_repair_a_state_move_is_allowed_again(self):
        goal = self.diverged()
        with self.assertRaises(gs.LogMismatch):
            gs.change_state(self.root, goal, "T-01", "queued", "answered", when=self.when, now=self.clock())
        gs.repair(self.root, when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "queued", "answered", when=self.when, now=self.clock())
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")
        self.chain_parses()

    def test_a_plan_file_at_position_zero_is_not_a_divergence(self):
        """The crash window of plan approval: the file is still `plan` at position 0 and no repair line is written for it."""
        goal = self.g_approved()
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, state="plan", reason="", seq=0))
        before = gs.repairs_logged(self.root)
        gs.repair(self.root, when=self.when, now=self.clock())
        self.assertEqual(gs.repairs_logged(self.root), before)
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["state"], "plan")

    def test_a_file_at_logbook_position_zero_is_left_alone(self):
        """No state entry exists yet (position 0), so there is nothing the logbook could win with; tests and the plan window rely on it."""
        goal = self.g_approved()
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, state="merged", reason="merged"))
        before = gs.repairs_logged(self.root)
        self.assertEqual(gs.repair(self.root, when=self.when, now=self.clock()), [])
        self.assertEqual(gs.repairs_logged(self.root), before)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "merged")


if __name__ == "__main__":
    unittest.main()
