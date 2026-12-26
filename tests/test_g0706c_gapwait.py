"""G-0706c (e2e37, E37-02 residual): `0 of 5 open, held by none` stood beside a refusal in the vote skip line (gapfeed.LINE_CANNOT_MOVE, driver),
in `Handled, no action for you` (panelstep.LINE_FULL), in `Blocked, the panel cannot free it` (panelstep.LINE_BLOCKED) and in the `_say_full_once`
fallback. The refusal came from the older wait (head of line), not from a full table. Real code in a planted root (the Waits fixture); only the clock
is stood in. Every test fails on the old code."""
from unittest import mock

from tests.test_g0556_gap_waits import Waits, fill
from deploy import panelstep
from umwayi import gapfeed, goalstate as gs

OLD, NEW = 1_800_000_000, 1_800_000_030


class Head(Waits):
    def two_waits(self):
        """The older wait is recorded first; the newer one is the goal under test. Both tasks still wait."""
        older = "G-M0129"  # the e2e37 head: its task still waits (only the read of its own record is planted)
        newer = self.parked(self.cap_goal, "exit_code", "exit_code")
        real = gs.read_task

        def read(root, goal, task):
            return {"state": "needs owner"} if goal == older else real(root, goal, task)
        patch = mock.patch("umwayi.goalstate.read_task", read)
        patch.start()
        self.addCleanup(patch.stop)
        serve = mock.patch.object(panelstep, "serve_waiters", lambda *a, **k: None)  # the older goal is a record only: the pass cannot feed it
        serve.start()
        self.addCleanup(serve.stop)
        with mock.patch.object(gapfeed.time, "time", return_value=OLD):
            gapfeed.take(self.root, older, "T-01", "fix_cap", gapfeed.FULL)
        with mock.patch.object(gapfeed.time, "time", return_value=NEW):
            gapfeed.take(self.root, newer, "T-01", "fix_cap", gapfeed.FULL)
        return older, newer

    def test_the_vote_skip_line_names_the_older_wait(self):
        older, newer = self.two_waits()
        with mock.patch.object(gapfeed.time, "time", return_value=NEW + 1):
            line = gapfeed.cannot_move_line(self.root, newer, "T-01")
        self.assertEqual(line, "Vote skipped: goal %s task T-01 waits behind older %s T-01 (fix_cap), which is fed first. "
                               "It is voted when that wait is fed or skipped." % (newer, older))

    def test_the_handled_and_blocked_lines_name_the_older_wait(self):
        older, newer = self.two_waits()
        with mock.patch.object(gapfeed.time, "time", return_value=NEW + 1):
            self.assertTrue(self.hand(newer))
        self.assertEqual(self.out, ["Handled, no action for you: goal %s task T-01 waits behind older %s T-01 (fix_cap), which is fed first" % (newer, older)])
        heard = []
        with mock.patch.object(gapfeed.time, "time", return_value=NEW + 2):
            for _ in range(gapfeed.MAX_FULL_PASSES + 1):
                self.hand(newer)
                heard += self.out
        blocked = [x for x in heard if x.startswith("Blocked, the panel cannot free it")]
        self.assertEqual(len(blocked), 1, heard)
        self.assertIn("waits behind older %s T-01 (fix_cap)" % older, blocked[0])

    def test_the_full_table_still_names_its_holders(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        fill(self.root, self.when)
        line = gapfeed.cannot_move_line(self.root, goal, "T-01")
        self.assertEqual(line, "Vote skipped: goal %s task T-01 waits for a free gap row (5 of 5 open, held by %s). "
                               "It is voted when a slot frees." % (goal, gapfeed.holders(self.root)))

    def test_no_line_says_held_by_none_when_nothing_refuses(self):
        goal = self.parked(self.cap_goal, "exit_code", "exit_code")
        self.assertEqual(gapfeed.holders(self.root), "none")
        self.assertEqual(gapfeed.wait_clause(self.root, goal, "T-01", "fix_cap"),
                         "waits for the next pass to take it (no gap row is held and no older wait is ahead)")
        self.assertNotIn("held by none", gapfeed.cannot_move_line(self.root, goal, "T-01"))
