"""G-0526 (Q-1237): a first build wrote files outside its packet and the commit kept them on the branch. The fix try that follows takes
exactly those paths out again with one new commit on top. Real git, real worktrees."""

import os
import subprocess
import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1, fix_builder
from umwayi import goalcommit, goalgit as gg, goalpacket as gp, goalrun as gr, goalstate as gs


class ScopeRevertTests(FixCase):
    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def branch(self, goal):
        return gp.branch_name(goal, T1)

    def tip_diff(self, goal):
        """name-status of main against the branch tip, as {path: code}."""
        out = rs.git(self.root, "diff", "--name-status", "--no-renames", "main", self.branch(goal))
        return {ln.split("\t")[1]: ln.split("\t")[0] for ln in out.splitlines() if ln}

    def stray_build(self):
        goal = self.approved(n=1)
        files = {"umwayi/piece1.py": "x = 1\n", "umwayi/other.py": "y = 1\n", "README.md": "changed\n"}
        steps = rs.builder_steps(files=files, extra=[{"git": ["rm", "-q", "umwayi/notes.md"]}])
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "file_outside_packet"), out)
        return goal

    def test_the_out_of_scope_paths_are_gone_from_the_branch_tip_and_the_in_scope_files_stay(self):
        goal = self.stray_build()
        before = self.tip_diff(goal)
        self.assertEqual({"umwayi/other.py": "A", "README.md": "M", "umwayi/notes.md": "D"}.items() <= before.items(), True, before)
        kept = rs.git(self.root, "rev-parse", self.branch(goal)).strip()
        o = self.passing_try(goal, 2)
        self.assertEqual((o.exit, o.state), (0, "in review"), o)
        after = self.tip_diff(goal)
        for gone in ("umwayi/other.py", "README.md", "umwayi/notes.md"):
            self.assertNotIn(gone, after)
        self.assertEqual(after["umwayi/piece1.py"], "A")
        self.assertTrue(any(p.startswith("docs-parts/status-log/") for p in after), after)
        self.assertEqual(set(after) - {"umwayi/piece1.py"}, {p for p in after if p.startswith("docs-parts/")}, "nothing else changed")
        history = rs.git(self.root, "rev-list", self.branch(goal)).split()
        self.assertIn(kept, history, "the kept commit is still in the history: no rewrite")
        self.assertTrue(os.path.exists(os.path.join(self.root, "umwayi", "notes.md")))

    def test_the_revert_is_one_commit_on_top_and_the_brief_names_the_paths(self):
        goal = self.stray_build()
        kept = rs.git(self.root, "rev-parse", self.branch(goal)).strip()
        self.out.clear()
        self.passing_try(goal, 2)
        parents = rs.git(self.root, "rev-list", "--parents", "-n", "1", self.branch(goal)).split()
        self.assertEqual(len(parents), 2)
        log = rs.git(self.root, "log", "--format=%H", f"{kept}..{self.branch(goal)}").split()
        self.assertEqual(len(log), 2, "the revert commit and the fix try's own commit")
        said = "\n".join(self.out)
        self.assertIn("took them out again", said)
        self.assertIn("umwayi/other.py", said)
        calls = [argv for argv, _cwd in self.children.calls]
        self.assertTrue(calls)
        self.assertFalse(gr.scope_out_path(self.root, goal, T1).exists(), "the memo is used once")

    def test_the_prompt_names_the_reverted_paths(self):
        goal = self.stray_build()
        pk = gp.packet_from_dict(gs.read_task(self.root, goal, T1)["packet"])
        fix = {"try_n": 1}
        text = gr.fix_builder_prompt(pk, fix, goal, T1, "umwayi/x", "2026-12-23", "0" * 16, reverted=["a.py", "b.py"])
        self.assertIn("took them out again: a.py, b.py", text)
        self.assertNotIn("took them out again", gr.fix_builder_prompt(pk, fix, goal, T1, "umwayi/x", "2026-12-23", "0" * 16))

    def test_a_memo_of_another_tip_changes_nothing(self):
        goal = self.stray_build()
        memo = gr.read_scope_out(self.root, goal, T1)
        self.assertIsNotNone(memo)
        rs.git(self.root, "worktree", "remove", "--force", self.wt(goal))
        rs.git(self.root, "worktree", "add", self.wt(goal), self.branch(goal))
        rs.git(self.wt(goal), "commit", "-q", "--allow-empty", "-m", "moved")
        self.passing_try(goal, 2)
        self.assertIn("umwayi/other.py", self.tip_diff(goal), "the branch moved, so nothing was reverted")
        self.assertFalse(gr.scope_out_path(self.root, goal, T1).exists())

    def test_the_new_list_and_its_refusals(self):
        argv = goalcommit.restore_argv("/w/t", "a" * 40, ["x/y.py"])
        self.assertEqual(argv[-5:], ["restore", "--worktree", "--source=" + "a" * 40, "--", "x/y.py"])
        for word in ("push", "--force", "-f", "reset", "checkout", "clean", "--hard"):
            self.assertNotIn(word, argv)
        for bad in (["../x"], ["/x"], [".git/config"], ["a\nb"], [], ["a//b"]):
            with self.assertRaises(ValueError, msg=bad):
                goalcommit.restore_argv("/w/t", "a" * 40, bad)
        with self.assertRaises(ValueError):
            goalcommit.restore_argv("/w/t", "main", ["x"])

    def test_a_revert_that_cannot_run_leaves_the_tree_as_found(self):
        goal = self.stray_build()
        head = rs.git(self.wt(goal), "rev-parse", "HEAD").strip()
        self.assertFalse(goalcommit.revert_paths(self.root, self.wt(goal), self.branch(goal), "b" * 40, [("M", "README.md")]))
        self.assertEqual(rs.git(self.wt(goal), "rev-parse", "HEAD").strip(), head)
        self.assertEqual(rs.git(self.wt(goal), "status", "--porcelain").strip(), "")


if __name__ == "__main__":
    unittest.main()
