"""G-0499 (guide review G-0369, points 5 and 7): a slow_start mark never leaves fewer than two judges and at most two helpers are
out for it; the slice end line counts judge runs; a loop restart prints its count and obeys the day budget. Fakes only."""
import unittest
from unittest import mock

from deploy import driver, judgelimit, judgelog
from tests import test_g0486_slow_start as slow
from tests import test_g0496_loop_restart as restart
from umwayi import roleseats


class SlowCapTests(slow.SlowStartTests):
    """The cases of G-0486 run again here with fake marks and a fake list of free helpers."""
    free = ("a", "b", "c", "u-droid")

    def setUp(self):
        super().setUp()
        judgelog.reset_counts()
        p = mock.patch.object(roleseats, "eligible", lambda root, kind, environ=None: [n for n in self.free if n not in roleseats.out_today(root)])
        p.start()
        self.addCleanup(p.stop)

    def slow_run(self, name):
        self.log().run(self.root, name, slow.PROMPT, user_text=False)

    def test_constants(self):
        self.assertEqual((judgelog.MAX_SLOW_OUT, judgelog.MIN_JUDGES), (2, 2))

    def test_a_mark_that_leaves_two_free_judges_is_written(self):
        self.slow_run("u-droid")
        self.assertIn("u-droid", judgelimit.out_today(self.root))
        self.assertIn("u-droid", judgelog.slow_marked(self.root))
        self.assertIn("Panel judge u-droid: slow_start, marked out for one hour.", self.out)

    def test_a_mark_that_would_leave_fewer_than_two_is_not_written_but_counts_for_the_vote(self):
        type(self).free = ("a", "u-droid", "b")  # without u-droid two are left: fine
        self.slow_run("u-droid")
        self.assertIn("u-droid", judgelimit.out_today(self.root))
        type(self).free = ("a", "u-droid")  # one other judge only: not marked
        self.addCleanup(setattr, type(self), "free", ("a", "b", "c", "u-droid"))
        self.out.clear()
        self.slow_run("a")
        self.assertIn("Panel judge a: slow_start, not marked out (fewer than two judges would be left)", self.out)
        self.assertNotIn("a", judgelimit.out_today(self.root))
        self.assertEqual(judgelog.COUNTS["slow_start"], 2)

    def test_at_most_two_helpers_are_out_for_slow_start(self):
        for name in ("a", "b", "c"):
            self.slow_run(name)
        self.assertEqual(judgelog.slow_marked(self.root), {"a", "b"})
        self.assertIn("Panel judge c: slow_start, not marked out (two helpers are out for slow_start already)", self.out)
        self.assertNotIn("c", judgelimit.out_today(self.root))

    def test_a_usage_limit_out_is_not_a_slow_start_out(self):
        judgelimit.mark(self.root, "a")
        self.assertEqual(judgelog.slow_marked(self.root), set())
        self.assertIn("a", judgelimit.out_today(self.root))

    def test_the_end_line_counts_runs_slow_start_and_timeout(self):
        self.slow_run("a")
        self.assertEqual(judgelog.counts_line(), "Judge runs: 1, slow_start: 1, timeout: 0")
        judgelog.reset_counts()
        self.assertEqual(judgelog.counts_line(), "Judge runs: 0, slow_start: 0, timeout: 0")


class SlowCapTimeoutCount(slow.SlowStartTests):
    output = b"working..."

    def test_a_timeout_with_output_is_counted_as_timeout(self):
        judgelog.reset_counts()
        self.log().run(self.root, "u-droid", slow.PROMPT, user_text=False)
        self.assertEqual(judgelog.counts_line(), "Judge runs: 1, slow_start: 0, timeout: 1")


def _quiet_inherited(cls, base):
    """The inherited tests run in their own modules; only the new ones of this class run here."""
    for name in dir(base):
        if name.startswith("test_") and name not in cls.__dict__:
            setattr(cls, name, None)


_quiet_inherited(SlowCapTests, slow.SlowStartTests)
_quiet_inherited(SlowCapTimeoutCount, slow.SlowStartTests)


class RestartBudgetTests(restart.LoopRestartTests):
    def spent_after_first_panel(self, interrupt, spend_uu):
        d = self.build(interrupt, 160)
        inner = d.judge_new
        calls = []

        def judge():
            inner()
            if not calls:
                calls.append(1)
                self.spend(spend_uu)
        p = mock.patch.object(d, "judge_new", judge)
        p.start()
        self.addCleanup(p.stop)
        return d

    def interrupt(self):
        seen = []

        def go(ran_s):
            if not seen and ran_s >= 600:
                seen.append(1)
                return True
            return False
        return go

    def test_the_slice_line_counts_the_restarts(self):
        d = self.build(lambda ran_s: ran_s >= 5, 1)
        d.run()
        lines = [x for x in self.out if x.startswith("Slice: loop ")]
        self.assertEqual(len(lines), 1 + driver.MAX_LOOP_RESTARTS, self.out)
        for n, line in enumerate(lines):
            self.assertRegex(line, r"^Slice: loop \d+ s, panel \d+ s, loop restarts %d$" % n)
        self.assertEqual(len([x for x in self.out if x.startswith("Judge runs: ")]), len(lines))

    def test_capped_mode_and_a_spent_day_start_no_restart(self):
        d = self.spent_after_first_panel(self.interrupt(), 60)  # the project's cap is 50 UU
        with mock.patch.object(driver.budget, "open_mode", lambda root, day: False):
            d.run()
        self.assertEqual((len(self.spawned), self.again()), (1, []), self.out)
        self.assertIn(driver.LINE_LOOP_NO_AGAIN, self.out)

    def test_open_mode_restarts_over_the_cap(self):
        d = self.spent_after_first_panel(self.interrupt(), 60)
        with mock.patch.object(driver.budget, "open_mode", lambda root, day: True), \
                mock.patch.object(driver.budget, "open_mode_read", lambda root, day: True):  # G-0593: over_cap reads the mode with open_mode_read
            d.run()
        self.assertEqual(len(self.again()), 1, self.out)

    def test_the_hard_stop_does_not_block_a_restart(self):
        from deploy import autocount
        d = self.build(self.interrupt(), 160)
        root = d.root
        for _ in range(autocount.HARD_PER_DAY):
            autocount.count_one(root, d.today())
        d.run()
        self.assertEqual(len(self.again()), 1, self.out)


_quiet_inherited(RestartBudgetTests, restart.LoopRestartTests)

if __name__ == "__main__":
    unittest.main()
