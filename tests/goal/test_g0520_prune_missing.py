"""G-0520 (owner yes, 2026-12-23): one `git worktree prune` for the task's own registration whose folder is gone, so a task that
waits with the reason `leftover` recovers by itself. Real git, real worktrees, no fake for git. Every other use of prune stays banned."""

import ast
import os
import shutil
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase
from umwayi import gapfeed, goal as gl, goalgit as gg, goalloop as lp, goalpacket as gp, goalstate as gs, logbook

T1, T2 = "T-01", "T-02"
LINE = "Worktree: the missing folder of task %s of goal %s was unregistered (one prune), the branch is kept."


class PruneCase(rs.RunCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(gapfeed, "say", lambda line: None)
        p.start()
        self.addCleanup(p.stop)

    def tree(self, goal, task, gone=True):
        branch, path = gp.branch_name(goal, task), gg.worktree_path(gg.real_root(self.root), goal, task)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        rs.git(self.root, "worktree", "add", "-b", branch, path, "main")
        if gone:
            shutil.rmtree(path)
        return path

    def park(self, goal, task=T1):
        gs.change_state(self.root, goal, task, "needs owner", "leftover", when=self.when, now=self.clock())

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

    def listed(self):
        return rs.git(self.root, "worktree", "list", "--porcelain")

    def branch_there(self, goal, task=T1):
        return bool(rs.git(self.root, "rev-parse", "--verify", gp.branch_name(goal, task)))

    def memo(self, goal, task=T1):
        return gs.goal_dir(self.root, goal) / f"{task}.prune-once.json"


class PruneTests(PruneCase):
    def test_a_missing_folder_is_unregistered_and_the_task_queued_again(self):
        goal = self.approved(n=1)
        path = self.tree(goal, T1)
        self.assertIn(path, self.listed())
        self.park(goal)
        said = self.clear()
        self.assertEqual(self.task_state(goal), ("queued", "answered"), said)
        self.assertNotIn(path, self.listed())
        self.assertTrue(self.branch_there(goal), "the branch stays")
        self.assertIn(LINE % (T1, goal), said)
        self.assertTrue(self.memo(goal).exists())
        self.assertTrue(any("pruned %s %s" % (goal, T1) in e.added for e in logbook.read_checked(self.root)))

    def test_another_missing_registration_is_not_touched_and_nothing_runs(self):
        goal = self.approved(n=2)
        mine, other = self.tree(goal, T1), self.tree(goal, T2)
        self.park(goal)
        argvs, real = [], gg._spawn

        def spy(argv, *a, **kw):
            argvs.append(list(argv))
            return real(argv, *a, **kw)

        with mock.patch.object(gg, "_spawn", spy):
            said = self.clear()
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))
        self.assertIn(mine, self.listed())
        self.assertIn(other, self.listed())
        self.assertFalse([a for a in argvs if "prune" in a], "no prune started")
        self.assertTrue(any("another registered folder is missing too" in s for s in said), said)
        self.assertFalse(self.memo(goal).exists(), "a refusal does not use the one prune")

    def test_a_present_folder_is_not_touched(self):
        goal = self.approved(n=1)
        path = self.tree(goal, T1, gone=False)
        self.assertEqual(gg.prune_missing(self.root, goal, T1), gg.Pruned(False, "present"))
        self.assertTrue(os.path.isdir(path))
        self.assertIn(path, self.listed())

    def test_an_unlisted_task_is_not_pruned(self):
        goal = self.approved(n=1)
        self.assertEqual(gg.prune_missing(self.root, goal, T1), gg.Pruned(False, "not listed"))

    def test_a_locked_worktree_is_not_touched(self):
        goal = self.approved(n=1)
        path = self.tree(goal, T1, gone=False)
        rs.git(self.root, "worktree", "lock", path)
        shutil.rmtree(path)
        self.park(goal)
        self.assertEqual(gg.prune_missing(self.root, goal, T1), gg.Pruned(False, "locked"))
        self.clear()
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))
        self.assertIn(path, self.listed())
        self.assertFalse(self.memo(goal).exists())

    def test_the_kill_switch_prunes_nothing(self):
        goal = self.approved(n=1)
        path = self.tree(goal, T1)
        self.park(goal)
        with mock.patch.object(lp.kill, "stopped", lambda state: True):
            self.clear()
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))
        self.assertIn(path, self.listed())

    def test_a_second_call_for_the_same_task_does_nothing(self):
        goal = self.approved(n=1)
        self.tree(goal, T1)
        self.park(goal)
        self.clear()
        self.assertEqual(self.task_state(goal), ("queued", "answered"))
        path = gg.worktree_path(gg.real_root(self.root), goal, T1)  # the tree is made again, then lost again
        rs.git(self.root, "worktree", "add", path, gp.branch_name(goal, T1))
        shutil.rmtree(path)
        gs.change_state(self.root, goal, T1, "needs owner", "leftover", when=self.when, now=self.clock())
        argvs, real = [], gg._spawn

        def spy(argv, *a, **kw):
            argvs.append(list(argv))
            return real(argv, *a, **kw)

        with mock.patch.object(gg, "_spawn", spy):
            self.clear()
        self.assertEqual(self.task_state(goal), ("needs owner", "leftover"))
        self.assertIn(path, self.listed())
        self.assertFalse([a for a in argvs if "prune" in a])


class FixPathTests(FixCase):
    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def listed(self):
        return rs.git(self.root, "worktree", "list", "--porcelain")

    def test_case_d_recovers_and_the_fix_try_starts(self):
        goal = self.failed_task()
        path = self.wt(goal)
        shutil.rmtree(path)
        self.assertIn(path, self.listed())
        out = self.passing_try(goal, 1)
        self.assertEqual((out.exit, out.state), (0, "in review"))
        self.assertTrue(gs.goal_dir(self.root, goal).joinpath("T-01.prune-once.json").exists())
        self.assertTrue(any("pruned %s %s" % (goal, T1) in e.added for e in logbook.read_checked(self.root)))
        self.assertTrue(rs.git(self.root, "rev-parse", "--verify", gp.branch_name(goal, T1)))

    def test_a_second_missing_record_blocks_it(self):
        goal = self.failed_task()
        path = self.wt(goal)
        other = os.path.join(os.path.dirname(path), "g-9999-t-01")
        rs.git(self.root, "worktree", "add", "-b", "other-branch", other, "main")
        shutil.rmtree(other)
        shutil.rmtree(path)
        out = self.passing_try(goal, 1)
        self.assertEqual((out.exit, out.state, out.word), (3, "failed", "worktree_leftover"))
        self.assertIn(path, self.listed())
        self.assertIn(other, self.listed())

    def test_a_second_try_after_the_one_prune_gets_no_second_prune(self):
        goal = self.failed_task()
        self.memo = gs.goal_dir(self.root, goal) / "T-01.prune-once.json"
        self.memo.write_text('{"pruned": true}\n')
        shutil.rmtree(self.wt(goal))
        out = self.passing_try(goal, 1)
        self.assertEqual((out.exit, out.state, out.word), (3, "failed", "worktree_leftover"))


class BanTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[2]

    def test_the_allowed_prune_list_is_exact(self):
        self.assertEqual(gg.PRUNE_COMMANDS, {"worktree_prune": ("root", ("worktree", "prune"), True)})
        for table in (gg.COMMANDS, gg.FIX_COMMANDS, gg.PUBLISH_COMMANDS, gg.MAIN_COMMANDS, gg.MERGE_COMMIT_COMMANDS,
                      gg.STOPPED_COMMANDS, gg.RESUME_COMMANDS, gg.FIX_TEST_COMMANDS, gg.COMBINE_COMMANDS, gg.KEPT_COMMANDS):
            for name, (_k, words, _w) in table.items():
                self.assertNotIn("prune", words, name)
        self.assertEqual(gg.argv_for("worktree_prune", "/x")[-2:], ["worktree", "prune"])

    def test_only_goalgit_holds_the_word_and_only_prune_missing_runs_it(self):
        for folder in ("umwayi", "deploy", "tools"):
            for path in sorted((self.ROOT / folder).rglob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for n in ast.walk(tree):
                    if isinstance(n, ast.Constant) and n.value == "prune":
                        self.assertIn(path.name, ("goalgit.py", "prune.py"), f"{path}: the word prune")  # prune.py (G-0714e): the two fixed `docker ... prune` lists, not a git call
                    if isinstance(n, ast.Constant) and n.value == "worktree_prune":
                        self.assertEqual(path.name, "goalgit.py", f"{path}: worktree_prune")
        text = (self.ROOT / "umwayi" / "goalgit.py").read_text(encoding="utf-8")
        self.assertEqual(text.count('run_git("worktree_prune"'), 1)
        self.assertEqual(text.count('("worktree", "prune")'), 1)


if __name__ == "__main__":
    unittest.main()
