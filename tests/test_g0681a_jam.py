"""G-0681a (e2e33: eight task worktrees blocked every fix try and plan, one cleanup gave back one tree, a panel yes on a leftover
added 120 UU and the rerun died after 10 s). Real git in a planted temp root, fakes for the rest. Reproduced first: the old
`reclaim_worktrees` frees only clean trees at the branch tip, so every case below it leaves the cap met."""
import atexit
import os
import shutil
import tempfile
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal import test_worktree_cleanup as wc
from umwayi import goal as gl, goalgit as gg, goalrun as gr, goalstate as gs
from umwayi.goalloop import ALL  # noqa: F401  (the loop module imports; its fix start is read below)

TMP_ROOT = tempfile.mkdtemp(prefix="g0681a-")  # N-27: a real root, so no run history or lock file lands in the current folder
atexit.register(shutil.rmtree, TMP_ROOT, True)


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
        self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "given back")])
        self.assertIn(self.branch(goal), self.branches())

    def test_an_in_review_tree_is_given_back_when_clean(self):
        goal = self.idle("in review", "checked")
        self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "given back")])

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
        from tests.test_g0679c_close import _Ctx, _Lock
        ctx = _Ctx()
        with mock.patch.multiple(gl, _need_goal=mock.DEFAULT, _need_task=mock.DEFAULT, _exists=mock.DEFAULT, _fix_needs_failed=mock.DEFAULT,
                                 _guard=mock.DEFAULT, _tamper_check=mock.DEFAULT, _housekeeping=mock.DEFAULT), \
                mock.patch.object(gl, "_fix_results", side_effect=lambda *a: ["failed"]), \
                mock.patch.object(gl.gr, "task_try_locks", return_value=_Lock()), \
                mock.patch.object(gl.gr, "waited_goal_lock", return_value=_Lock()), \
                mock.patch.object(gl.gr, "run_fix_try", return_value=gr.Outcome(3, "failed", "builder", "worktree_cap")):
            with self.assertRaises(gl.AskFirst) as e:
                gl.fix_run(ctx, "G-0001", "T-01")
        self.assertNotIn("starts again after the cleanup", str(e.exception))
        self.assertIn("none could be given back", str(e.exception))


class LoopBackoffTests(unittest.TestCase):
    """The loop sweeps before it announces a fix try, and a full root that nothing can free backs off and says it once."""

    def run_loop(self, full, freed):
        from umwayi import goalloop as lp
        said, notes = [], []
        ctx = mock.Mock(root=TMP_ROOT)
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


class RowsOfCycleEightTests(unittest.TestCase):
    def test_rb02_a_goal_at_the_fix_cap_gets_no_fix_try(self):
        # RB-02: halted means a failed task; the fix try is its remedy, so a halted goal with tries left is tried. At the cap it is not.
        from umwayi import goalfix, goalloop as lp
        ctx = mock.Mock(root=TMP_ROOT)
        st = mock.Mock(held=set(), busy={}, passes=1, idle=False)
        task = {"id": "T-01", "state": "failed"}
        with mock.patch.object(lp, "_tasks_of_open_goal", return_value=[task]), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                mock.patch.object(lp.gl, "_events", return_value=([], None)), mock.patch.object(goalfix, "failed_tries", return_value=goalfix.MAX_TRIES), \
                mock.patch.object(lp.gl, "fix_run") as fix:
            self.assertFalse(lp._retry_failed(ctx, "G-0001", st))
        fix.assert_not_called()

    def test_rb03_the_task_lock_names_its_holder_and_a_dead_pid_blocks_nothing(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            with gs.task_lock(d, "G-0001", "T-01"):
                self.assertEqual(gs.task_holder(d, "G-0001", "T-01"), (os.getpid(), True))
                with self.assertRaises(gs.GoalLockBusy) as e:
                    with gs.task_lock(d, "G-0001", "T-01"):
                        pass
                self.assertIn(f"(process {os.getpid()})", str(e.exception))
            self.assertTrue(gs.task_free(d, "G-0001", "T-01"))
            (Path(d) / gs.task_lock_rel("G-0001", "T-01")).write_text("999999999\n", encoding="ascii")  # a holder that is gone
            self.assertEqual(gs.task_holder(d, "G-0001", "T-01"), (999999999, False))
            self.assertTrue(gs.task_free(d, "G-0001", "T-01"), "a dead pid in the file never blocks a start")
            with gs.task_lock(d, "G-0001", "T-01"):
                pass

    def test_rc01_the_slice_end_names_each_cause_with_its_count(self):
        from umwayi import goalloop as lp
        text = lp.slice_end_text(0, 747, 9, 15, causes={"leftover": 7, "config": 2, "worktree_cap": 3}, shadow=True)
        self.assertIn("7 task(s) wait on leftover", text)
        self.assertIn("2 task(s) wait on config", text)
        self.assertIn("3 task(s) wait on worktree_cap", text)
        self.assertNotIn("wait for your answer", text)
        self.assertIn("15 wait for gap rows", text)
        asked = lp.slice_end_text(0, 747, 0, 0, causes={"ask": 2}, shadow=False)
        self.assertIn("2 task(s) wait for your answer at ask", asked)
        self.assertEqual(lp.slice_end_text(0, 747, 3, 2), "Slice end: no PR because: 3 task(s) wait for your answer at ask; 2 wait for gap rows")

    def test_rc01_the_causes_are_read_from_the_task_records(self):
        from umwayi import goalloop as lp
        tasks = {"T-01": {"dropped": False, "state": "needs owner", "reason": "leftover"},
                 "T-02": {"dropped": False, "state": "needs owner", "reason": "leftover"},
                 "T-03": {"dropped": False, "state": "needs owner", "reason": "ask"},
                 "T-04": {"dropped": False, "state": "queued", "reason": "x"}}
        with mock.patch.object(lp.gs, "list_goals", return_value=["G-0001"]), mock.patch.object(lp.gs, "read_goal", return_value={"stopped": False, "approved": True}), \
                mock.patch.object(lp.gs, "list_tasks", return_value=list(tasks)), mock.patch.object(lp.gs, "read_task", side_effect=lambda r, g, t: tasks[t]), \
                mock.patch.object(lp.gl, "handled_gap", return_value=None), mock.patch.object(lp.gl, "waiting_gap", return_value=None):
            self.assertEqual(lp.needs_causes(mock.Mock(root=TMP_ROOT)), ({"leftover": 2, "ask": 1}, 0))

    def test_rb09_waiting_for_a_merge_is_said_only_when_a_merge_is_waited_for(self):
        from umwayi import goalloop as lp
        with mock.patch.object(lp, "none_queued_line", return_value="NONE"):
            self.assertEqual(lp.no_start_line(None, ["w"], [], set()), "NONE")  # no pull request open: the real cause
            self.assertEqual(lp.no_start_line(None, ["w"], [("G-0001", "T-01")], set()), "Loop: no task can start now. Waiting for a merge.")
            self.assertEqual(lp.no_start_line(None, ["w"], [], {"G-0001"}), "Loop: no task can start now. Waiting for a merge.")
            self.assertEqual(lp.no_start_line(None, [], [("G-0001", "T-01")], set()), "NONE")

    def test_rb10_unrelated_goals_start_together_and_the_blocked_head_does_not_hold_them(self):
        from umwayi import goalloop as lp
        ctx = mock.Mock(root=TMP_ROOT)
        st = mock.Mock(skipped=set())
        picks = iter([("G-0001", "T-01"), ("G-0002", "T-01"), None])
        blocked = {"G-0001": "files"}
        with mock.patch.object(lp.gl, "_next_runnable", side_effect=lambda *a: next(picks)), \
                mock.patch.object(lp.goalfiles, "busy_files", return_value=[]), \
                mock.patch.object(lp, "_start_block", side_effect=lambda c, s, g, t, b: blocked.get(g)), mock.patch.object(lp, "_note_parallel"):
            self.assertEqual(lp._guarded_pick(ctx, st, None, ()), ("G-0002", "T-01"))  # the head waits, the unrelated goal goes

    def test_rb10_goals_with_disjoint_files_do_not_conflict(self):
        from umwayi import goalfiles
        busy = [("a.py", "G-0001", "T-01")]
        with mock.patch.object(goalfiles.gr, "plan_files", return_value={"b.py"}):
            self.assertIsNone(goalfiles.conflict("r", "G-0002", "T-01", busy))
        with mock.patch.object(goalfiles.gr, "plan_files", return_value={"a.py"}):
            self.assertEqual(goalfiles.conflict("r", "G-0002", "T-01", busy)[:2], ("G-0001", "T-01"))

    def test_rb11_one_file_list_and_a_halted_goal_holds_nothing(self):
        from types import SimpleNamespace as NS
        from umwayi import goalfiles, goalpacket as gp2
        views = {"G-0001": NS(approved=True, stopped=None, tasks={"T-01": NS(state="queued")}),
                 "G-0002": NS(approved=True, stopped=None, tasks={"T-01": NS(state="queued"), "T-02": NS(state="needs owner")})}
        table = {("G-0001", "T-01"): (["ui/page.py"], ["umwayi/core.py"]), ("G-0002", "T-01"): (["umwayi/core.py"], []), ("G-0002", "T-02"): (["z.py"], [])}
        with mock.patch.object(goalfiles.gr, "_read_task", lambda root, g, t: {"packet": (g, t)}), \
                mock.patch.object(gp2, "packet_from_dict", lambda raw: NS(files=table[raw][0], context=table[raw][1])):
            self.assertEqual(goalfiles.held_files("r", "G-0002", "T-01"), ["umwayi/core.py"])  # the list both rules read
            self.assertEqual(goalfiles.order_map("r", views), {}, "G-0002 is halted (needs owner): G-0001 does not wait for it")
            views["G-0002"].tasks["T-02"].state = "queued"
            self.assertEqual(goalfiles.order_map("r", views), {"G-0001": ("G-0002", ["umwayi/core.py"])})

    def test_rc13_no_fix_try_starts_with_under_the_floor_left(self):
        from umwayi import goalloop as lp
        said = []
        with mock.patch.object(lp, "_build_left", return_value=402), mock.patch.object(lp._DRAIN, "is_set", return_value=False):
            self.assertFalse(lp.build_may_start(said.append, "fix try"))
        self.assertEqual(said, ["Loop: no fix try starts, 402 s left, a build needs at least 420 s"])  # G-0694a: floor 420 s (was 900)
        with mock.patch.object(lp, "_build_left", return_value=421), mock.patch.object(lp._DRAIN, "is_set", return_value=False):
            self.assertTrue(lp.build_may_start(said.append, "fix try"))


if __name__ == "__main__":
    unittest.main()
