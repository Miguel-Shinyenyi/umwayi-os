"""G-0571 (guide review G-0382, points 2 and 6): the wish for the root ends after RUN_WANT_MAX_S; the combine step of a goal is refused
while another step holds the goal branch lock; it restacks before it combines; the goal loop still ends on the kill switch."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from umwayi import goalcombine, goalloop, goalrun as gr, goalstate as gs, kill


class WishTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".umwayi").mkdir()
        self.want = self.root / gr.RUN_WANT_REL

    def other_wish(self, since):
        self.want.write_text(f"1 {int(since)}", encoding="ascii")

    def test_a_wish_older_than_its_longest_time_holds_nothing_though_the_file_is_fresh(self):
        import time
        now = time.time()
        self.other_wish(now - gr.RUN_WANT_MAX_S - 5)
        self.assertFalse(gr.run_wanted(self.root, now=now))
        self.other_wish(now - gr.RUN_WANT_MAX_S + 60)
        self.assertTrue(gr.run_wanted(self.root, now=now))

    def test_the_loop_that_wishes_again_and_again_stops_renewing_after_the_longest_time(self):
        now = 1_000_000.0
        gr.want_run(self.root, now=now)
        first = self.want.read_text(encoding="ascii")
        gr.want_run(self.root, now=now + 60)  # inside the time: renewed, the first time stays
        self.assertEqual(self.want.read_text(encoding="ascii"), first)
        os.utime(self.want, (now + 590, now + 590))
        gr.want_run(self.root, now=now + 599)
        os.utime(self.want, (now + 599, now + 599))
        mark = os.stat(self.want).st_mtime
        gr.want_run(self.root, now=now + gr.RUN_WANT_MAX_S + 10)  # too old: the file is not written again
        self.assertEqual(os.stat(self.want).st_mtime, mark)
        # it goes stale, and the next wish starts a new period
        later = now + gr.RUN_WANT_MAX_S + 10 + gr.RUN_WANT_S + 1
        gr.want_run(self.root, now=later)
        self.assertEqual(self.want.read_text(encoding="ascii").split()[1], str(int(later)))

    def test_a_wish_written_by_the_old_format_still_counts_until_it_is_stale(self):
        self.want.write_text("1", encoding="ascii")
        self.assertTrue(gr.run_wanted(self.root))


class PublishLockTests(rs.RunCase):
    def publish(self, goal, **kw):
        with mock.patch.object(goalcombine, "ready_to_combine", return_value=(True, ["T-01", "T-02"])), \
                mock.patch("umwayi.goalgit.real_root", return_value=str(self.root)):
            return goalcombine.publish(self.root, goal, "o/n", when=self.when, main_tip="a" * 40, **kw)

    def test_publish_says_busy_and_does_not_combine_while_another_step_holds_the_goal_branch_lock(self):
        goal = self.approved(2)
        from umwayi import goalgate
        with mock.patch.object(goalgate, "restack") as restack, mock.patch.object(goalgate, "combine") as combine:
            with gr.goal_branch_lock(self.root, goal):
                word, number, tasks = self.publish(goal)
            restack.assert_not_called()
            combine.assert_not_called()
        self.assertEqual((word, number, tasks), ("busy", None, ["T-01", "T-02"]))

    def test_the_lock_of_another_goal_does_not_hold_this_publish(self):
        one, two = self.approved(2), self.approved(2)
        from umwayi import goalgate
        with mock.patch.object(goalgate, "restack", return_value=("ok", [])), \
                mock.patch.object(goalgate, "combine", return_value=("origin", "origin")) as combine:
            with gr.goal_branch_lock(self.root, two):
                self.publish(one)
            combine.assert_called_once()

    def test_publish_restacks_before_it_combines_and_the_recheck_runs_with_the_lock_let_go(self):
        goal = self.approved(2)
        from umwayi import goalgate
        order, free = [], []
        with mock.patch.object(goalgate, "restack", side_effect=lambda *a, **k: order.append("restack") or ("ok", [])), \
                mock.patch.object(goalgate, "combine", side_effect=lambda *a, **k: order.append("combine") or ("ok", "b" * 40)), \
                mock.patch.object(goalcombine, "recheck_loop", side_effect=lambda *a, **k: (free.append(self.branch_lock_free(goal)),
                                                                                           ("error", "stop"))[1]):
            word, _n, _t = self.publish(goal)
        self.assertEqual(order, ["restack", "combine"])
        self.assertEqual((word, free), ("stop", [True]))  # a fix try of the recheck takes this lock itself

    def branch_lock_free(self, goal):
        try:
            with gr.goal_branch_lock(self.root, goal):
                return True
        except gs.GoalLockBusy:
            return False

    def test_a_restack_conflict_returns_the_gate_word_naming_the_task_and_the_combine_does_not_run(self):
        goal = self.approved(2)
        from umwayi import goalgate
        with mock.patch.object(goalgate, "restack", return_value=("conflict", "T-02")), \
                mock.patch.object(goalgate, "combine") as combine:
            word, number, tasks = self.publish(goal)
        combine.assert_not_called()
        self.assertEqual((word, number, tasks), ("gate", None, ("T-02",)))


class KillSwitchTests(rs.RunCase):
    def test_the_goal_loop_ends_on_the_kill_switch_whatever_a_fix_try_wants(self):
        # G-0568 took the `fix_wanted` branch out of the driver's slice; the loops still end on the kill switch (goalloop._halt, exit 3)
        ctx = goalloop.gl.make_ctx(self.root, out=lambda *_a: None, err=lambda *_a: None)
        self.assertIsNone(goalloop._halt(ctx, goalloop.ALL))
        kill.turn_on(self.root, self.when)
        code, line = goalloop._halt(ctx, goalloop.ALL)
        self.assertEqual(code, goalloop.ASK)
        self.assertIn("Nothing more starts", line)
        src = Path(goalloop.__file__).with_name("..").resolve().joinpath("deploy", "driver.py").read_text(encoding="utf-8")
        self.assertNotIn('why = "fix_wanted"', src)


if __name__ == "__main__":
    unittest.main()
