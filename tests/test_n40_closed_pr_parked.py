"""N-40 (owner: "this is a bug, this PR was closed ages ago"): a task parked as `needs owner` (pr_closed) was left with the owner for ever in
shadow mode, and every slice said `stays with the owner: the owner decides. No judge was asked`. Fakes only: no network, no helper.

1. The panel step first checks main: every file the task lists is there, so the task is recorded merged.
2. Else it is a gap row for goal creation, once (the same title never twice), with one line.
3. A stopped goal or an owner stop is never handled. Outside shadow mode nothing changes.
"""
import types
import unittest
from unittest import mock

from deploy import notify, panelstep
from tests.goal.goalsupport import GoalCase
from umwayi import gapfeed, goal as gl, goalci, goalpacket as gp, goalpr, goalstate as gs, needsyou, panelbackup, taskqueue

TASK = "T-01"
PR = 595


class Lane(GoalCase):
    def parked(self):
        goal = self.approved(1)
        branch = gp.branch_name(goal, TASK)
        self.move(goal, TASK, "running", "start")
        self.move(goal, TASK, "in review", "checked", branch=branch, tip="b" * 40)
        ctx = types.SimpleNamespace(root=self.root, when=self.when, now=self.clock())
        with mock.patch.object(goalpr, "pr_state", return_value="CLOSED"):
            goalci.note_closed_without_merge(ctx, lambda *_: None, "o/r", [(goal, TASK, PR, branch)], set())
        t = gs.read_task(self.root, goal, TASK)
        self.assertEqual((t["state"], t["reason"]), ("needs owner", "pr_closed"))
        return goal

    def step(self, goal, shadow=True, files_on_main=None, said=None):
        said = [] if said is None else said
        with mock.patch.object(panelbackup, "shadow_on", return_value=shadow), mock.patch.object(needsyou, "enabled", return_value=True), \
                mock.patch.object(gapfeed, "shadow_on_root", return_value=shadow), \
                mock.patch.object(goal_files(), "_task_work_on_main", return_value=files_on_main), \
                mock.patch.object(goalpr, "own_number", return_value=PR), \
                mock.patch.object(panelstep, "record_merged", side_effect=lambda r, g, t, sha, out: self.move(g, t, "merged", "observed", commit=sha) and True):
            getattr(panelstep, "_CLOSED_SAID", set()).clear()
            got = panelstep.shadow_fix(str(self.root), goal, TASK, voted=False, auto=True, when=self.when, out=said.append)
        return got, said

    def rows(self):
        return [r for r in taskqueue.list_rows(self.root) if "parked as pr_closed" in (r.title or "")]


def goal_files():
    return gl


class ClosedPrParked(Lane):
    def test_a_closed_pr_task_is_a_gap_row_once_and_says_so(self):
        goal = self.parked()
        got, said = self.step(goal)
        self.assertIn(got[0], ("handed", "waits"), got)  # old code: None, so the driver printed `stays with the owner: the owner decides`
        self.assertTrue(any(s.startswith(f"Closed PR #{PR}: goal {goal} task {TASK} is handed to goal creation") or
                            s.startswith(f"Closed PR #{PR}: goal {goal} task {TASK} waits for a free gap row") for s in said), said)
        self.assertEqual(len([r for r in self.rows() if "parked as pr_closed" in r.title]), 1)
        got2, said2 = self.step(goal)  # the next pass: the same row, no second row, one line for each process
        self.assertEqual(len([r for r in self.rows() if "parked as pr_closed" in r.title]), 1)
        self.assertEqual(got2[0], got[0])
        self.assertEqual(self.state(goal, TASK), "needs owner")

    def test_files_on_main_close_the_task_as_merged(self):
        goal = self.parked()
        got, said = self.step(goal, files_on_main="c" * 40)
        self.assertEqual(self.state(goal, TASK), "merged")
        self.assertEqual(got[0], "answered_yes")
        self.assertEqual([r for r in self.rows() if "parked as pr_closed" in r.title], [])
        self.assertEqual(said, [f"Closed PR #{PR}: goal {goal} task {TASK} is closed as merged, the work it lists is on main (commit {'c' * 12})."])

    def test_a_stopped_goal_is_not_handled(self):
        goal = self.parked()
        with mock.patch.object(gs, "read_goal", return_value={"stopped": "owner"}):
            got, said = self.step(goal)
        self.assertIsNone(got)
        self.assertEqual(said, [])
        self.assertEqual([r for r in self.rows() if "parked as pr_closed" in r.title], [])

    def test_outside_shadow_mode_nothing_changes(self):
        goal = self.parked()
        got, said = self.step(goal, shadow=False)
        self.assertIsNone(got)
        self.assertEqual(self.state(goal, TASK), "needs owner")

    def test_a_task_parked_without_a_cause_fact_is_still_a_shadow_cause(self):
        with mock.patch.object(gapfeed, "shadow_on_root", return_value=True):
            self.assertTrue(gapfeed.shadow_cause(self.root, "G-1", "T-01", "pr_closed"))
        with mock.patch.object(gapfeed, "shadow_on_root", return_value=False):
            self.assertFalse(gapfeed.shadow_cause(self.root, "G-1", "T-01", "pr_closed"))

    def test_the_closed_pull_request_line_names_the_handling(self):
        from deploy import driver
        d = driver.Driver.__new__(driver.Driver)
        d.root, said = self.root, []
        d.out, d._said_once = said.append, lambda k: True
        d.merge_pulls = lambda state, n=None: {("G-1", "T-01"): 595, ("G-1", "T-02"): 596}
        d.pr_batch = lambda: types.SimpleNamespace(state=lambda root, n: "CLOSED")
        with mock.patch.object(panelstep, "reason_of", side_effect=lambda r, g, t: "pr_closed" if t == "T-01" else "fix_cap"):
            d.live_pulls(None, say=True)
        self.assertEqual(said, ["Panel: pull request #595 is closed, so it is passed over; goal G-1 task T-01 is handled as a closed pull request.",
                                "Panel: pull request #596 is closed, so it is passed over; its task waits for the loop."])

    def test_the_notice_and_the_cause_table_route_it_in_shadow_mode_only(self):
        self.assertIn("pr_closed", notify.SHADOW_ROUTED)
        self.assertEqual(gapfeed.SHADOW_CAUSES["pull_request_closed"], "pr_closed")
        self.assertEqual(needsyou.who("pull_request_closed"), needsyou.OWNER)  # outside shadow mode it is the owner's, as before
        self.assertIn("pull_request_closed", needsyou.SHADOW_ROUTED)


if __name__ == "__main__":
    unittest.main()
