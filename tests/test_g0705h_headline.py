"""G-0705h (Modal run e2e37, E37-02 = E36-16 again): `Gap not queued ... 0 of 5 gap rows are open (held by none)` and `waits for a free gap row (0 of 5
open, held by none)` printed beside a refusal. PR 574 made `is_full` False with no holder; the refusal came from `gapfeed.older_waiter` (head of
line blocking): an older wait that is never taken again, with fewer than PASSES_BEFORE_PARK passes, held the line for every newer wait.
Real code in a planted root (the Deadlock fixture); only the clock and the task read of the waiter are stood in. Each test fails on the old code."""
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from umwayi import gapfeed, goal as gl

T0 = 1_800_000_000
ALIVE = {"state": "failed"}


class Headline(Deadlock):
    def stuck_head(self, passes=3, at=1000):
        """The e2e37 shape: G-M0129 failed_builder, taken `passes` times long ago, never taken again."""
        with mock.patch.object(gapfeed.time, "time", return_value=at):
            for _ in range(passes):
                gapfeed.take(self.root, "G-M0129", "T-01", "failed_builder", gapfeed.FULL)

    def feed_new(self):
        said = []
        with mock.patch("umwayi.goalstate.read_task", return_value=ALIVE), mock.patch.object(gapfeed, "say", said.append):
            row = gapfeed.feed_failed(self.root, "G-M0089", "T-01", "builder", False, self.when)
        return row, said

    def test_a_head_that_is_never_taken_again_does_not_block_the_line(self):
        self.stuck_head()
        self.assertEqual(gapfeed.open_count(self.root), 0)
        row, said = self.feed_new()
        self.assertIsNotNone(row, said)
        self.assertEqual([x for x in said if "held by none" in x and "not queued" in x], [])

    def test_a_head_taken_a_moment_ago_still_goes_first_and_the_refusal_names_it(self):
        self.stuck_head()
        with mock.patch.object(gapfeed.time, "time", return_value=T0):
            gapfeed.take(self.root, "G-M0129", "T-01", "failed_builder", gapfeed.FULL)
        with mock.patch.object(gapfeed.time, "time", return_value=T0 + 5):
            row, said = self.feed_new()
            self.assertIsNone(row)
            with mock.patch("umwayi.goalstate.read_task", return_value=ALIVE):
                self.assertEqual(gapfeed.behind(self.root, "G-M0089", "T-01", "failed_builder"), "G-M0129 T-01 (failed_builder)")
                line = gl.failed_wait(self.root, "G-M0089", "T-01", "failed", "builder")
        self.assertEqual(said, ["Gap not queued for goal G-M0089 task T-01 (reason failed_builder): waits behind older G-M0129 T-01 (failed_builder), "
                                "which is fed first; it is skipped when it is not taken again for %d s." % gapfeed.WAIT_STALE_S])
        self.assertEqual(line, "waits behind older G-M0129 T-01 (failed_builder), which is fed first")

    def test_the_line_never_says_held_by_none_beside_a_refusal(self):
        self.stuck_head()
        with mock.patch.object(gapfeed.time, "time", return_value=T0):
            gapfeed.take(self.root, "G-M0129", "T-01", "failed_builder", gapfeed.FULL)
            row, said = self.feed_new()
            self.assertIsNone(row)
            with mock.patch("umwayi.goalstate.read_task", return_value=ALIVE):
                line = gl.failed_wait(self.root, "G-M0089", "T-01", "failed", "builder")
        self.assertNotIn("held by none", " ".join(said) + (line or ""))
