"""G-0681a (e2e33: eight task worktrees blocked every fix try and plan, one cleanup gave back one tree, a panel yes on a leftover
added 120 UU and the rerun died after 10 s). Real git in a planted temp root, fakes for the rest. Reproduced first: the old
`reclaim_worktrees` frees only clean trees at the branch tip, so every case below it leaves the cap met."""
import os
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_worktree_cleanup as wc
from umwayi import goal as gl, goalgit as gg, goalrun as gr, goalstate as gs
from umwayi.goalloop import ALL  # noqa: F401  (the loop module imports; its fix start is read below)


class JamCase(wc.CleanupCase):
    def idle(self, state="failed", reason="scope"):
        goal = self.reviewed()
        self.bring_back(goal)
        self.set_state(goal, state, reason)
        return goal


class ReproducedTests(JamCase):
    def test_the_old_reclaim_gives_back_nothing_for_a_dirty_tree_and_the_cap_stays(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        with mock.patch.object(gg, "MAX_WORKTREES", 1):
            self.assertEqual(gr.reclaim_worktrees(self.root), [])  # what e2e33 saw
            self.assertTrue(gr.worktrees_full(self.root))


class SweepIdleTests(JamCase):
    def test_a_dirty_idle_tree_is_saved_beside_the_task_file_and_removed_and_the_branch_stays(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "saved")])
        self.assertFalse(self.wt(goal).exists())
        self.assertIn(self.branch(goal), self.branches())
        folder = gs.goal_dir(self.root, goal)
        self.assertTrue((folder / "T-01.outside" / "left.txt").exists() or any(p.name.startswith("T-01.outside") for p in folder.iterdir()))

    def test_the_saved_patch_applies_to_a_fresh_tree_and_the_untracked_file_is_kept(self):
        goal = self.idle()
        tracked = next(p for p in rs.git(self.wt(goal), "ls-files").splitlines() if p.endswith(".py"))
        with open(self.wt(goal) / tracked, "a", encoding="utf-8") as f:
            f.write("saved_line = 1\n")
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "saved")])
        folder = gs.goal_dir(self.root, goal)
        patch = next(folder.glob("T-01.outside*.patch"))
        self.assertEqual((patch.with_suffix("") / "left.txt").read_text(encoding="utf-8"), "work\n")
        gg.make_fix(self.root, self.branch(goal))  # a fresh tree on the task branch, as the next try makes it
        rs.git(self.wt(goal), "apply", "--check", str(patch))  # raises when the patch does not apply
        rs.git(self.wt(goal), "apply", str(patch))
        self.assertIn("saved_line = 1", (self.wt(goal) / tracked).read_text(encoding="utf-8"))

    def test_a_clean_tree_behind_the_tip_is_given_back_and_a_tree_not_held_by_the_branch_is_not(self):
        goal = self.idle()
        rs.git(self.wt(goal), "checkout", "-q", "--detach", "HEAD~1")  # behind: the branch holds this head
        self.assertEqual(gr.reclaim_worktrees(self.root), [])  # the old pin: not at the tip, left
        self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "clean")])
        self.assertIn(self.branch(goal), self.branches())

    def test_an_in_review_tree_is_given_back_when_clean(self):
        goal = self.idle("in review", "checked")
        self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "clean")])

    def test_a_running_task_and_a_held_task_lock_keep_their_trees(self):
        goal = self.idle("running", "start")
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        self.assertEqual(gr.sweep_idle(self.root), [])
        self.set_state(goal, "failed", "scope")
        with gs.task_lock(self.root, goal, "T-01"):
            self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertTrue(self.wt(goal).exists())

    def test_the_kill_switch_stops_the_sweep(self):
        goal = self.idle()
        with mock.patch.object(gr.kill, "stopped", return_value=True):
            self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertTrue(self.wt(goal).exists())

    def test_an_unlisted_folder_with_a_task_name_is_moved_and_never_deleted(self):
        root = self.worktree_root()
        root.mkdir(mode=0o700, exist_ok=True)
        (root / "g-0099-t-01").mkdir()
        (root / "g-0099-t-01" / "note.txt").write_text("keep\n", encoding="utf-8")
        (root / "stranger").mkdir()  # not a name of umwayi: stays
        self.assertEqual(gr.sweep_idle(self.root), [("G-0099", "T-01", "moved")])
        self.assertTrue((root / "stranger").exists())
        kept = root.parent / (root.name + "-kept")
        self.assertEqual((kept / "g-0099-t-01.1" / "note.txt").read_text(encoding="utf-8"), "keep\n")

    def test_the_clean_plan_tree_of_an_approved_goal_is_removed(self):
        goal = self.approved(1)
        gg.make_plan(self.root, goal, gg.read_base(self.root))
        plan = gg.worktree_path(gg.real_root(self.root), goal)
        self.assertTrue(os.path.exists(plan))
        self.assertEqual(gr.sweep_idle(self.root), [(goal, None, "plan")])
        self.assertFalse(os.path.exists(plan))

    def test_nothing_is_forced(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        seen, real = [], gg._spawn

        def spy(argv, home=False, **kw):
            seen.append(list(argv))
            return real(argv, home, **kw)

        with mock.patch.object(gg, "_spawn", spy):
            gr.sweep_idle(self.root)
        for argv in seen:
            self.assertNotIn("--force", argv)
            self.assertNotIn("-f", argv)


class StartsUseTheSweepTests(JamCase):
    def second(self):
        goal = self.approved(1)
        return goal, [{"steps": rs.builder_steps(goal, "T-01"), "spend": 3}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}]

    def test_a_build_that_meets_the_cap_with_a_dirty_idle_tree_saves_it_and_starts(self):
        old = self.idle()
        (self.wt(old) / "left.txt").write_text("work\n", encoding="utf-8")
        goal, scripts = self.second()
        with mock.patch.object(gg, "MAX_WORKTREES", 1):
            out = self.run_task(goal, "T-01", scripts)
        self.assertEqual(out.state, "in review", out)
        self.assertFalse(self.wt(old).exists())
        self.assertIn(self.branch(old), self.branches())
        self.assertTrue(any("were given back" in s or "given back" in s for s in self.out), self.out)

    def test_a_cap_held_by_a_running_task_still_ends_as_worktree_cap(self):
        old = self.idle()
        (self.wt(old) / "left.txt").write_text("work\n", encoding="utf-8")
        goal, scripts = self.second()
        with mock.patch.object(gg, "MAX_WORKTREES", 1), gs.task_lock(self.root, old, "T-01"):
            out = self.run_task(goal, "T-01", scripts)
        self.assertEqual((out.state, out.word), ("needs owner", "worktree_cap"), out)
        self.assertTrue(self.wt(old).exists())

    def past_the_start(self, goal, out):
        # the allowance a real answer grants is not planted here, so the run ends at the budget: the point is that it got past the worktree start
        self.assertNotIn(out.word, ("worktree_leftover", "worktree_cap"), out)
        self.assertFalse(self.wt(goal).exists() and rs.git(self.wt(goal), "status", "--porcelain").strip())
        self.assertTrue([b for b in self.branches().splitlines() if "kept" in b], self.branches())

    def test_a_panel_yes_on_a_leftover_clears_the_own_clean_tree_and_the_rerun_starts(self):
        goal = self.idle("needs owner", "leftover")
        self.set_state(goal, "queued", "answered")  # the answer queued it again; its tree is still there
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.past_the_start(goal, out)

    def test_a_panel_yes_on_a_leftover_with_changes_saves_them_and_the_rerun_starts(self):
        goal = self.idle("needs owner", "leftover")
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        self.set_state(goal, "queued", "answered")
        out = self.run_task(goal, "T-01", self.good_scripts())
        self.past_the_start(goal, out)
        self.assertTrue(any(p.name.startswith("T-01.outside") for p in gs.goal_dir(self.root, goal).iterdir()))


class GoalIdTests(JamCase):
    def test_a_full_root_that_nothing_can_free_takes_no_goal_id(self):
        old = self.idle()
        ctx = mock.Mock(root=self.root)
        before = gs.next_goal_id(self.root)
        with mock.patch.object(gg, "MAX_WORKTREES", 1), gs.task_lock(self.root, old, "T-01"), \
                mock.patch.object(gl, "_guard"), mock.patch.object(gl.kill, "stopped", return_value=False):
            with self.assertRaises(gl.AskFirst) as e:
                gl.start(ctx, "do a thing", "u-guide", 10)
        self.assertIn("No goal was made", str(e.exception))
        self.assertEqual(gs.next_goal_id(self.root), before)


class LockReleaseTests(JamCase):
    def test_a_refused_start_lets_the_task_lock_go(self):
        goal = self.approved(1)
        with mock.patch.object(gg, "MAX_WORKTREES", 0):
            out = self.run_task(goal, "T-01", self.good_scripts())
        self.assertEqual(out.word, "worktree_cap", out)
        self.assertTrue(gs.task_free(self.root, goal, "T-01"))


class FixLineTests(unittest.TestCase):
    def test_the_cap_line_makes_no_promise_of_a_cleanup(self):
        import inspect
        src = inspect.getsource(gl.fix_run)
        self.assertNotIn("starts again after the cleanup", src)
        self.assertIn("none could be", src)


class LoopBackoffTests(unittest.TestCase):
    """The loop sweeps before it announces a fix try, and a full root that nothing can free backs off and says it once."""

    def run_loop(self, full, freed):
        from umwayi import goalloop as lp
        said, notes = [], []
        ctx = mock.Mock(root="r")
        ctx.say = said.append
        st = mock.Mock(held=set(), busy={}, passes=1, idle=False)
        st.note = lambda c, line: notes.append(line)
        st.note_once = lambda c, key, line: notes.append(line)
        task = {"id": "T-01", "state": "failed"}
        with mock.patch.object(lp, "_tasks_of_open_goal", return_value=[task]), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                mock.patch.object(lp, "_rules_refuse", return_value=None), mock.patch.object(lp, "_check_module_missing", return_value=None), \
                mock.patch.object(lp, "build_may_start", return_value=True), mock.patch.object(lp.gs, "task_free", return_value=True), \
                mock.patch.object(lp.gl, "_events", return_value=([], None)), mock.patch.object(lp.gl, "fix_run") as fix, \
                mock.patch.object(lp.gr, "worktrees_full", return_value=full), mock.patch.object(lp.gr, "free_worktrees", return_value=freed):
            got = lp._retry_failed(ctx, "G-0001", st)
        return got, said, notes, st, fix

    def test_a_full_root_nothing_can_free_starts_nothing_announces_nothing_and_backs_off(self):
        got, said, notes, st, fix = self.run_loop(True, [])
        self.assertTrue(got)
        fix.assert_not_called()
        self.assertEqual(said, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("none could be given back", notes[0])
        self.assertIn(("retry", "G-0001", "T-01", 0), st.busy)
        self.assertTrue(st.idle)

    def test_a_sweep_that_frees_a_slot_is_said_once_and_the_try_starts(self):
        got, said, notes, st, fix = self.run_loop(True, [("G-0002", "T-01")])
        fix.assert_called_once()
        self.assertTrue(any("given back" in n for n in notes), notes)
        self.assertTrue(any("starts by itself" in s for s in said), said)


if __name__ == "__main__":
    unittest.main()
