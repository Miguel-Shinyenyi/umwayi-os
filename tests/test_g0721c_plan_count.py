"""G-0721c (e2e48 `3 of at most 3 ready ... held by queued tasks`, e2e47 vote_time skips): (1) a goal that waits on files counts no queued task, as
`_runnable_goal_count` already skips it; (2) the wait between plan attempts ends at once when the ready count drops; (3) the queue step names why it
skipped a row: `pull_first` or `vote_time`, and a row passed over for a pull request is asked first in the next round. Fakes only."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import panelstep, shadow
from tests import test_deploy_driver as base
from umwayi import goalloop


class QueuedCount(unittest.TestCase):
    def count(self, stuck):
        gs = mock.Mock(list_goals=lambda r: ["G-1", "G-2"])
        gr = mock.Mock(start_past=lambda r, g, t: (True, None))
        task = {"state": "queued", "id": "T-01"}
        with mock.patch.multiple(goalloop, gs=gs, gr=gr), \
                mock.patch.object(goalloop, "_file_stuck", return_value=stuck), \
                mock.patch.object(goalloop, "_tasks_of_open_goal", return_value=[task]), \
                mock.patch.object(goalloop, "_over_budget", return_value=None):
            return goalloop._queued_count(SimpleNamespace(root="/x"))

    def test_a_file_stuck_goal_counts_no_queued_task(self):  # old code: 2
        self.assertEqual(self.count({"G-1": ("T-01", "G-9", "T-01", ["a.py"])}), 1)

    def test_nothing_stuck_counts_each_queued_goal(self):
        self.assertEqual(self.count({}), 2)


class Backoff(unittest.TestCase):
    def test_a_lower_ready_count_ends_the_wait(self):
        st = goalloop._State()
        st.ready_at_plan = 3
        with mock.patch.object(goalloop, "_ready_total", return_value=2):
            self.assertTrue(goalloop._backoff_over(SimpleNamespace(root="/x"), st))

    def test_the_same_count_or_no_attempt_keeps_the_wait(self):
        st = goalloop._State()
        with mock.patch.object(goalloop, "_ready_total", return_value=2):
            self.assertFalse(goalloop._backoff_over(SimpleNamespace(root="/x"), st))
            st.ready_at_plan = 2
            self.assertFalse(goalloop._backoff_over(SimpleNamespace(root="/x"), st))

    def test_keep_ready_asks_again_when_a_slot_freed(self):  # old code: "skipped" until 10 passes were over
        st = goalloop._State()
        st.planned, st.plan_passes, st.ready_at_plan = True, 1, 3
        ctx = SimpleNamespace(root="/x")
        with mock.patch.object(goalloop, "lane", return_value=goalloop.PLAN_LANE), \
                mock.patch.object(goalloop.gl, "free_held_rows"), mock.patch.object(goalloop, "_build_left", return_value=None), \
                mock.patch.object(goalloop, "_owner_waiting_goals", return_value=set()), \
                mock.patch.object(goalloop, "_gap_row_next", return_value=False), \
                mock.patch.object(goalloop, "_plan_give_up", return_value=False), \
                mock.patch.object(goalloop, "_ready_total", return_value=2), \
                mock.patch.object(goalloop, "_wants_plan", return_value=None) as wants:
            self.assertEqual(goalloop._keep_ready(ctx, "all", st), "nothing")
        wants.assert_called_once()


class QueueWord(base.Case):
    def rows(self, n):
        return [mock.Mock(id=f"Q-{i}", title="t", recommendation="r") for i in range(n)]

    def run_step(self, gate, root="/r"):
        said = []
        with mock.patch.object(panelstep.queuedecide, "enabled", return_value=True), \
                mock.patch.object(panelstep.queuedecide, "owner_lines", return_value=[]), \
                mock.patch.object(panelstep.queuedecide, "candidates", return_value=self.rows(5)), \
                mock.patch.object(panelstep.shadow, "judges_for", side_effect=panelstep.panel.PanelError("x")), \
                mock.patch.object(panelstep.queuedecide, "LINE_OWNER", "%s %s"):
            panelstep.queue_decisions(root, "b", ["a"], auto=True, allowed=lambda r: True, time_ok=gate, out=lambda t: None,
                                      skipped=lambda i, w: said.append((i, w)))
        return said

    def test_a_pull_request_names_pull_first(self):
        gate = mock.Mock(side_effect=[False] * 9)
        gate.why = lambda: "pull_first"
        self.assertEqual(self.run_step(gate), [("Q-3", "pull_first"), ("Q-4", "pull_first")])

    def test_the_time_share_names_vote_time(self):
        self.assertEqual(self.run_step(lambda: False), [("Q-3", "vote_time"), ("Q-4", "vote_time")])  # a gate with no why keeps the old word

    def test_the_driver_gate_says_which_condition_failed(self):
        d = self.driver(base.PROJECT)
        gate = d.queue_time_gate()
        with mock.patch.object(d, "vote_time_ok", return_value=True), mock.patch.object(d, "pull_waits_in_lane", return_value=True):
            self.assertFalse(gate())
            self.assertEqual(gate.why(), "pull_first")
        with mock.patch.object(d, "vote_time_ok", return_value=False), mock.patch.object(d, "pull_waits_in_lane", return_value=True):
            self.assertFalse(gate())
            self.assertEqual(gate.why(), "vote_time")
        with mock.patch.object(d, "vote_time_ok", return_value=True), mock.patch.object(d, "pull_waits_in_lane", return_value=False):
            self.assertTrue(gate())

    def test_rows_passed_over_for_a_pull_request_are_asked_first_in_shadow_mode(self):
        gate = mock.Mock(side_effect=[False] * 9)
        gate.why = lambda: "pull_first"
        with tempfile.TemporaryDirectory() as root, mock.patch.object(panelstep.panelbackup, "shadow_on", return_value=True):
            self.run_step(gate, root)
            kept = shadow.deferred(root)
            self.assertEqual({k: v for k, v in kept.items() if v == "pull_first"}, {"Q-3": "pull_first", "Q-4": "pull_first"})


if __name__ == "__main__":
    unittest.main()
