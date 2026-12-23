"""G-0518 (e2e 14 and 15): a worktree that holds only files of the loop's own is clean; a leftover that holds no work clears
by itself; a gap line names the real fix tries. Real git, real worktrees, no fake for git."""

import os
import shutil
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import gapfeed, goal as gl, goalfix as gf, goalgit as gg, goalloop as lp, goalpacket as gp, goalstate as gs
from umwayi import goalworktree, needsyou


def put(path, *rel, text="x\n"):
    full = os.path.join(path, *rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(text)
    return full


class FixStartTests(FixCase):
    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def one_try(self, goal):
        out = self.passing_try(goal, 1)
        return out.exit, out.state, out.word

    def test_a_clean_tree_starts_the_try(self):
        goal = self.failed_task()
        self.assertEqual(self.one_try(goal), (0, "in review", "in_review"))

    def test_caches_and_marks_of_the_loop_are_not_a_change(self):
        goal = self.failed_task()
        put(self.wt(goal), "umwayi", "__pycache__", "piece1.cpython-310.pyc")
        put(self.wt(goal), ".pytest_cache", "v", "cache", "lastfailed")
        put(self.wt(goal), ".umwayi", "mark")
        self.assertEqual(rs.git(self.wt(goal), "status", "--porcelain", "--untracked-files=all").count("??") > 0, True)
        self.assertEqual(self.one_try(goal), (0, "in review", "in_review"))

    def test_a_stray_file_still_refuses_and_stays(self):
        goal = self.failed_task()
        stray = put(self.wt(goal), "stray.txt")
        put(self.wt(goal), "umwayi", "__pycache__", "piece1.cpython-310.pyc")
        self.assertEqual(self.one_try(goal), (3, "failed", "worktree_not_clean"))
        self.assertTrue(os.path.exists(stray), "work that may exist only there is never deleted")

    def test_a_changed_tracked_file_still_refuses(self):
        goal = self.failed_task()
        with open(os.path.join(self.wt(goal), "umwayi", "piece1.py"), "a", encoding="utf-8") as f:
            f.write("y = 1\n")
        self.assertEqual(self.one_try(goal), (3, "failed", "worktree_not_clean"))

    def test_a_pyc_with_a_stray_file_is_not_only_noise(self):
        goal = self.failed_task()
        put(self.wt(goal), "stray.txt")
        entries = gg.status_entries(gg.run_git("status", self.root, worktree=self.wt(goal)).out)
        self.assertIsNone(gg.noise_only(entries))

    def test_a_gone_but_registered_folder_is_pruned_once_and_the_try_starts(self):  # G-0520
        goal = self.failed_task()
        shutil.rmtree(self.wt(goal))
        self.assertEqual(self.one_try(goal), (0, "in review", "in_review"))

    def test_remove_takes_a_tree_with_only_caches_and_keeps_a_tree_with_work(self):
        goal = self.failed_task()
        put(self.wt(goal), "umwayi", "__pycache__", "a.pyc")
        self.assertTrue(goalworktree.remove(self.root, goal, T1))
        self.assertFalse(os.path.lexists(self.wt(goal)))
        self.assertTrue(rs.git(self.root, "rev-parse", "--verify", gp.branch_name(goal, T1)), "the branch stays")

    def test_remove_keeps_a_tree_with_a_stray_file(self):
        goal = self.failed_task()
        stray = put(self.wt(goal), "stray.txt")
        self.assertFalse(goalworktree.remove(self.root, goal, T1))
        self.assertTrue(os.path.exists(stray))

    def test_noise_words(self):
        for good in ("__pycache__/x.pyc", "a/b/c.pyc", ".umwayi/mark", ".pytest_cache/v/x"):
            self.assertTrue(gg.is_noise(good), good)
        for bad in ("src/x.py", "../x.pyc", "/abs/x.pyc", "", "pyc"):
            self.assertFalse(gg.is_noise(bad), bad)


class LeftoverClearsTests(rs.RunCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(gapfeed, "say", lambda line: None)
        p.start()
        self.addCleanup(p.stop)

    def park(self, make_tree=True, dirty=None):
        goal = self.approved(n=1)
        t = gs.read_task(self.root, goal, T1)
        branch, path = gp.branch_name(goal, T1), gg.worktree_path(gg.real_root(self.root), goal, T1)
        if make_tree:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            rs.git(self.root, "worktree", "add", "-b", branch, path, "main")
            if dirty:
                put(path, dirty)
        gs.change_state(self.root, goal, T1, "needs owner", "leftover", when=self.when, now=self.clock())
        return goal, path

    def clear(self):
        said = []
        st = mock.Mock()
        st.note = lambda ctx, line: said.append(line)
        self.make_env([])
        ctx = gl.Ctx(self.root, int(self.clock()), said.append, said.append, tty=lambda: False,
                     gate=self.env.gate, env_kw=dict(clock=self.clock, mono=self.clock, sleep=self.sleep,
                                                     spawn=self.children.spawn, busy_wait=1.0))
        lp._clear_leftover(ctx, st)
        return said

    def test_a_clean_leftover_is_removed_and_the_task_is_queued_again(self):
        goal, path = self.park()
        said = self.clear()
        self.assertEqual(self.task_state(goal), ("queued", "answered"), said)
        self.assertFalse(os.path.lexists(path))
        self.assertTrue(rs.git(self.root, "rev-parse", "--verify", gp.branch_name(goal, T1)))
        self.assertEqual(needsyou.recheck_count(self.root, goal, T1, "leftover"), 1)

    def test_a_leftover_with_only_a_cache_is_cleared_too(self):
        goal, path = self.park(dirty="__pycache__/x.pyc")
        self.clear()
        self.assertEqual(self.task_state(goal), ("queued", "answered"))
        self.assertFalse(os.path.lexists(path))

    def test_a_leftover_with_work_stays_with_the_owner(self):
        goal, path = self.park(dirty="stray.txt")
        self.clear()
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))
        self.assertTrue(os.path.exists(os.path.join(path, "stray.txt")))

    def test_it_stops_after_the_rechecks(self):
        goal, path = self.park()
        for _ in range(needsyou.MAX_RECHECKS):
            needsyou.bump(self.root, goal, T1, "leftover")
        self.clear()
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))
        self.assertTrue(os.path.lexists(path))


class GapLineTests(FixCase):
    def test_the_gap_line_names_the_real_fix_tries(self):
        goal = self.failed_task()
        said = []
        with mock.patch.object(gapfeed, "say", said.append):
            row = gapfeed.feed_failed(self.root, goal, T1, "tests", False, self.when)
        self.assertIsNotNone(row)
        self.assertEqual(said, ["Gap queued: %s for goal %s task T-01 (reason failed_tests). Fix tries: 0 of %d failed."
                                % (row, goal, gf.MAX_TRIES)])


if __name__ == "__main__":
    unittest.main()
