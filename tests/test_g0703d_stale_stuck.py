"""Q-1440 (G-0703d, e2e36: G-M0087 and G-M0126 stayed `needs owner (stale)`): the loop does not queue a stale task again while the merge tool failed
for its branch (`goalrun.merge_failed_cause`), and in shadow mode nobody changes the branch. Such a wait is a gap row, so goal creation plans the
conflict. A stale wait without that memo stays the loop's retry. Real code in a planted root; only the branch tip read is stood in."""
import json
from unittest import mock

from deploy import panelstep
from tests.goal.goalsupport import GoalCase
from umwayi import gapfeed, goal as gl, goalrun as gr, taskqueue

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
CAUSE = (("cause", {"word": "main_behind_origin"}),)
TIP = "a" * 40


class StaleStuckTests(GoalCase):
    def parked(self, shadow=True, memo=True):
        if shadow:
            (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        goal = self.approved()
        if memo:
            gr.merge_failed_path(self.root, goal, "T-01").write_text(json.dumps({"head": TIP, "cause": "merge_conflict"}), encoding="utf-8")
        self.move(goal, "T-01", "needs owner", "stale", facts=CAUSE)
        return goal

    def rows(self):
        return [r for r in taskqueue.open_tasks(self.root) if r.kind == "task"]

    def test_a_stuck_stale_wait_is_a_gap_row_in_shadow_mode(self):
        with mock.patch.object(gr.GIT, "branch_tip", return_value=TIP):
            goal = self.parked()
            self.assertTrue(gapfeed.stale_stuck(self.root, goal, "T-01"))
            rows = self.rows()
            self.assertEqual(len(rows), 1)
            self.assertIn(f"{goal} T-01 parked as stale", rows[0].title)
            self.assertIsNotNone(gl.handled_gap(self.root, goal, "T-01", "stale"))

    def test_the_panel_step_hands_it_on(self):
        with mock.patch.object(gr.GIT, "branch_tip", return_value=TIP):
            goal = self.parked()
            got = panelstep.shadow_fix(str(self.root), goal, "T-01", voted=True, auto=True, when=self.when, out=lambda *a: None)
            self.assertEqual(got[0], "handed")
            self.assertEqual(len(self.rows()), 1)

    def test_a_stale_wait_with_no_memo_stays_the_loops_retry(self):
        with mock.patch.object(gr.GIT, "branch_tip", return_value=TIP):
            goal = self.parked(memo=False)
            self.assertFalse(gapfeed.stale_stuck(self.root, goal, "T-01"))
            self.assertEqual(self.rows(), [])

    def test_a_moved_branch_clears_the_memo_so_the_loop_retries(self):
        with mock.patch.object(gr.GIT, "branch_tip", return_value="b" * 40):
            goal = self.parked()
            self.assertFalse(gapfeed.stale_stuck(self.root, goal, "T-01"))

    def test_outside_shadow_mode_nothing_is_fed(self):
        with mock.patch.object(gr.GIT, "branch_tip", return_value=TIP):
            goal = self.parked(shadow=False)
            self.assertFalse(gapfeed.stale_stuck(self.root, goal, "T-01"))
            self.assertEqual(self.rows(), [])
