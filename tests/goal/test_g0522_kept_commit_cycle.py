"""G-0522 (e2e 16, G-M0024 T-01): a task with a kept commit on its own branch, a gone worktree and a merge tool that exits 3
bounced for four loop passes (stale, queued again, leftover, cleared, stale). It must go on from the kept commit to the checks,
or park once with a fixed line and a cause word. Real git, real worktrees; only the merge tool is a double."""

import dataclasses
import os
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_supervisor_merge_main import MergeToolCase
from umwayi import gapfeed, goal as gl, goalgit as gg, goalloop as lp, goalpacket as gp, goalrun as gr, goalstate as gs
from umwayi import needsyou

T1 = "T-01"


class CycleCase(MergeToolCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(gapfeed, "say", lambda line: None)
        p.start()
        self.addCleanup(p.stop)
        g = mock.patch.object(gl, "_guard", lambda ctx: None)
        g.start()
        self.addCleanup(g.stop)
        self.said = []

    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def ctx(self, merge=None):
        env_kw = dict(clock=self.clock, mono=self.clock, sleep=self.sleep, spawn=self.children.spawn, busy_wait=1.0)
        if merge is not None:
            env_kw["merge_main"] = merge
        return gl.Ctx(self.root, int(self.clock()), self.said.append, self.said.append, tty=lambda: False,
                      gate=self.env.gate, env_kw=env_kw)

    def stale_with_commit(self, merge, gone=True):
        """The builder ran and committed, the merge tool failed: needs owner (stale). The worktree is then gone."""
        self.add_tool()
        goal = self.approved(1)
        out = self.run_task(goal, T1, [{"steps": rs.builder_steps(), "spend": 10}], merge_main=merge)
        self.assertEqual(self.task_state(goal), ("needs owner", "stale"), out)
        if gone:
            rs.git(self.root, "worktree", "remove", "--force", self.wt(goal))
            rs.git(self.root, "worktree", "prune")
            self.assertFalse(os.path.lexists(self.wt(goal)))
        return goal

    def loop_pass(self, goal, merge, scripts=()):
        """One loop pass: the stale requeue, the leftover clear, then the start. Returns the state after it."""
        self.make_env(scripts)
        ctx = self.ctx(merge)
        st = mock.Mock()
        st.note = lambda c, line: self.said.append(line)
        lp._requeue_stale(ctx, st)
        lp._clear_leftover(ctx, st)
        if self.task_state(goal)[0] == "queued":
            with mock.patch.object(gr, "has_merge_tool", lambda wt: True), mock.patch.object(gr, "_tool_on", lambda r, n: True):
                gl.run(ctx, goal)
        return self.task_state(goal)


class CycleTests(CycleCase):
    def branch_tip(self, goal):
        return rs.git(self.root, "rev-parse", "refs/heads/" + gp.branch_name(goal, T1)).strip()

    def builders(self):
        return sum(1 for argv, _cwd in self.children.calls if argv[5] == "claude-build")

    def test_a_kept_commit_with_a_gone_worktree_goes_on_to_review_after_a_hiccup(self):
        codes = iter([2, 2, 0])
        goal = self.stale_with_commit(lambda wt, env: next(codes))
        tip = self.branch_tip(goal)
        merge = lambda wt, env: 0  # noqa: E731
        state = self.loop_pass(goal, merge, [{"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}])
        self.assertEqual(state, ("in review", "checked"), self.said)
        self.assertEqual(self.builders(), 0, "the kept commit is not built again")
        self.assertIn(tip, rs.git(self.root, "rev-list", gp.branch_name(goal, T1)).split(), "the kept commit is on the branch")
        self.assertFalse([s for s in self.said if "left over" in s], self.said)

    def test_a_merge_tool_that_exits_3_parks_the_task_once_with_the_cause(self):
        calls = []

        def merge(wt, env):
            calls.append(wt)
            return 3
        goal = self.stale_with_commit(merge)
        tip = self.branch_tip(goal)
        self.assertEqual(len(calls), 2, "the first run and the one retry")
        for _ in range(6):
            self.assertEqual(self.loop_pass(goal, merge), ("needs owner", "stale"))
        self.assertEqual(len(calls), 2, "the loop does not run the tool again for the same branch")
        self.assertEqual(gr.merge_failed_cause(self.root, goal, T1), "other")
        self.assertEqual(self.branch_tip(goal), tip, "the branch with the kept commit is never touched")
        self.assertEqual(len([s for s in self.said if "queued again" in s]), 0, self.said)

    def test_the_cause_line_is_said_once_and_names_the_tool_line(self):
        goal = self.approved(1)
        self.add_tool()
        lines = []
        self.make_env([{"steps": rs.builder_steps(), "spend": 10}], out=lines.append)
        real = gr._merge_main

        def merge(wt, env):  # the real tool, started in the tree, which now holds a stray file: exit 3, tree has changes
            with open(os.path.join(wt, "stray.txt"), "w", encoding="utf-8") as f:
                f.write("x\n")
            return real(wt, env)
        self.env.merge_main = merge
        gr.run_task(self.env, goal, T1)
        self.assertEqual(self.task_state(goal), ("needs owner", "stale"))
        self.assertEqual(gr.merge_failed_cause(self.root, goal, T1), "root_dirty")
        [one] = [ln for ln in lines if "cause root_dirty" in ln]
        self.assertIn("exit 3, cause root_dirty: Ask me first: the tree has changes", one)
        self.assertNotIn("stray.txt", one, "no file name of the tool's later lines")

    def test_a_moved_branch_clears_the_memo_and_the_loop_queues_the_task_again(self):
        goal = self.stale_with_commit(lambda wt, env: 3)
        self.assertEqual(gr.merge_failed_cause(self.root, goal, T1), "other")
        rs.git(self.root, "worktree", "add", self.wt(goal), gp.branch_name(goal, T1))
        rs.git(self.wt(goal), "commit", "-q", "--allow-empty", "-m", "the owner merged main by hand")
        self.assertEqual(gr.merge_failed_cause(self.root, goal, T1), "")
        rs.git(self.root, "worktree", "remove", "--force", self.wt(goal))
        self.make_env([])
        st = mock.Mock()
        st.note = lambda c, line: self.said.append(line)
        lp._requeue_stale(self.ctx(), st)
        self.assertEqual(self.task_state(goal), ("queued", "root_current"))

    def test_the_owner_s_yes_still_starts_it(self):
        calls = []
        goal = self.stale_with_commit(lambda wt, env: calls.append(wt) or 3)
        self.make_env([{"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}])
        self.assertEqual(gl.answer(dataclasses.replace(self.ctx(), tty=lambda: True), goal, T1, "yes"), 0, self.said)
        self.assertEqual(self.task_state(goal), ("queued", "answered"))
        self.loop_pass(goal, lambda wt, env: 0, [{"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}])
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.said)

    def test_the_causes(self):
        self.assertEqual(gr.merge_cause(b"Ask me first: the tree has changes, so a merge could not be undone. Nothing was changed.\n  a.py\n")[0],
                         "root_dirty")
        text = b"refused docs/x.md: conflict, not a generated file\nAsk me first: these paths conflict and a command cannot judge them. The merge was aborted.\n"
        cause, line = gr.merge_cause(text)
        self.assertEqual(cause, "merge_conflict")
        self.assertTrue(line.startswith("Ask me first: these paths conflict"), line)
        self.assertEqual(gr.merge_cause(b"")[0:2], ("other", ""))
        self.assertEqual(gr.merge_cause(b"Ask me first: node is not installed")[0], "other")


if __name__ == "__main__":
    unittest.main()
