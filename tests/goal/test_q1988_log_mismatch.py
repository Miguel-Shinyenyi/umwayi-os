"""Q-1988 (e2e61, e2e62): a task file that says `running` while the logbook says `needs owner` must not get a state entry.

On Modal the e2e60 stop left the task file of G-M0219 T-01 at `running` and its logbook at `needs owner (fix_cap)`. The supervisor-lost
step then wrote `running to failed`, an entry the logbook cannot follow. `goalstate.parse_entries` is strict, so every read of the goals
failed from then on, no goal could be stopped and no refused plan was made again. Here the same state is built by hand."""
import unittest

from tests.goal import cmdsupport as cs
from umwayi import goalstate as gs
from umwayi import logbook


class MismatchTests(cs.CmdCase):
    def diverged(self):
        """A goal whose first task has the logbook state `needs owner` and the file state `running`."""
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, state="running", reason="start"))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "running")
        return goal

    def chain_parses(self):
        gs.parse_entries(logbook.read_checked(self.root))

    def test_logbook_task_state_names_the_newest_state_entry(self):
        goal = self.diverged()
        self.assertEqual(gs.logbook_task_state(self.root, goal, "T-01"), "needs owner")
        self.assertIsNone(gs.logbook_task_state(self.root, goal, "T-09"))

    def test_a_move_from_a_file_state_the_logbook_does_not_hold_is_refused_and_writes_nothing(self):
        goal = self.diverged()
        before = (self.root / "LOGBOOK.md").read_bytes()
        with self.assertRaises(gs.LogMismatch) as caught:
            gs.change_state(self.root, goal, "T-01", "failed", "empty", when=self.when, now=self.clock())
        self.assertIn("the task file of goal", str(caught.exception))
        self.assertIn("says running, the logbook says needs owner", str(caught.exception))
        self.assertEqual((self.root / "LOGBOOK.md").read_bytes(), before)
        self.chain_parses()

    def test_a_lost_task_whose_file_and_logbook_disagree_is_left_alone_and_named(self):
        goal = self.diverged()
        before = (self.root / "LOGBOOK.md").read_bytes()
        moved = gs.mark_lost(self.root, when=self.when, now=self.clock(), holding=True)
        self.assertEqual(moved, [])
        self.assertEqual([(g, t) for g, t, _words in gs.LOST_MISMATCH], [(goal, "T-01")])
        self.assertEqual((self.root / "LOGBOOK.md").read_bytes(), before)
        self.chain_parses()

    def test_a_lost_task_that_the_logbook_agrees_with_still_goes_back_to_queued(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock(), role="builder",
                        agent="claude-build", cap_uu=30, base="a" * 40)
        moved = gs.mark_lost(self.root, when=self.when, now=self.clock(), holding=True)
        self.assertEqual(moved, [(goal, "T-01")])
        self.assertEqual(gs.LOST_MISMATCH, [])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "queued")
        self.chain_parses()


if __name__ == "__main__":
    unittest.main()
