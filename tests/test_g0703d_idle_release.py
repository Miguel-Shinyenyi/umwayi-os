"""Q-1445 (G-0703d): a `running` task with no live helper and no event for 10 minutes holds no file line. Real goalfiles and loop pick in a planted
root; only the clock of goalfiles is moved."""
from unittest import mock

from tests.test_g0564_cross_goal import GoalLoopCase
from umwayi import goalfiles, goalloop


class IdleRelease(GoalLoopCase):
    def pick(self):
        return goalloop._guarded_pick(self.ctx(), goalloop._State(), None, ())

    def running(self):
        first, second = self.g_ready(1), self.g_ready(1)  # the same plan files
        self.move(first, "T-01", "running", "start")
        return first, second

    def test_a_running_task_idle_for_ten_minutes_with_no_helper_releases_its_line(self):
        first, second = self.running()
        with mock.patch.object(goalfiles, "_clock", return_value=self.clock() + goalfiles.IDLE_RELEASE_S + 5):
            self.assertEqual([b for b in goalfiles.busy_files(self.root, None) if b[1] == first], [])  # old code: held
            self.assertEqual(self.pick(), (second, "T-01"))  # old code: None

    def test_nine_minutes_still_hold_the_line(self):
        first, second = self.running()
        with mock.patch.object(goalfiles, "_clock", return_value=self.clock() + goalfiles.IDLE_RELEASE_S - 60):
            self.assertTrue([b for b in goalfiles.busy_files(self.root, None) if b[1] == first])
            self.assertIsNone(self.pick())

    def test_a_live_helper_holds_the_line_however_long_it_is_quiet(self):
        first, second = self.running()
        with mock.patch.object(goalfiles, "_clock", return_value=self.clock() + 3600), mock.patch.object(goalfiles, "_pid_alive", return_value=True):
            from umwayi import goalstate as gs
            from umwayi import goallog
            w = goallog.Writer(gs.events_path(self.root, first, "T-01"), self.clock).open()
            w.append("started", {"role": "builder", "agent": "claude-build", "cap_uu": 30, "pid": 4242})
            self.assertTrue([b for b in goalfiles.busy_files(self.root, None) if b[1] == first])

    def test_a_task_in_review_is_not_released_by_time(self):
        first, second = self.g_ready(1), self.g_ready(1)
        self.to_review(first, "T-01")
        with mock.patch.object(goalfiles, "_clock", return_value=self.clock() + 7200):
            self.assertTrue([b for b in goalfiles.busy_files(self.root, None) if b[1] == first])
