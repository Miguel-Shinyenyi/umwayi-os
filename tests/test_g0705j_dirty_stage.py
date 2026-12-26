"""E36-10 (e2e36 lines 1186, 1413, 1424: `Worktree of task T-01 ... is not clean ... (kind: modified)` at the start of a fix try, then
`T-01.outside-2.patch`): which stage leaves a dirty task worktree between two tries. Each stage of one try runs on a real git worktree
(fake helpers) and `git status` is read after it. Then the fix try names the stage that left the files."""
from __future__ import annotations

import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1


class DirtyAfterStage(FixCase):
    def status(self, goal):
        return rs.git(self.port.worktree_path(self.root, goal, T1), "status", "--porcelain")

    def test_a_builder_that_ends_before_its_commit_leaves_its_files_in_the_tree(self):
        # G-0706e (E36-10b): a file in the task's scope is now kept in one WIP commit (tests/test_g0706e_wip_commit.py); a file outside the
        # scope is never committed, so this one still leaves the tree dirty and the fix try still names the stage.
        goal = self.approved(n=1)
        steps = [{"write": "docs/elsewhere.md", "text": "x = 1\n"}, {"exit": 1}]  # killed, limit or timeout before `git commit`
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason), ("failed", "builder"))
        self.assertEqual(self.status(goal), "?? docs/elsewhere.md")

    def test_a_tester_that_fails_the_task_leaves_the_tree_clean(self):
        goal = self.failed_task()  # builder committed, tester said fail
        self.assertEqual(self.status(goal), "")

    def test_the_fix_try_names_the_builder_step_as_the_writer(self):
        goal = self.approved(n=1)
        steps = [{"write": "docs/elsewhere.md", "text": "x = 1\n"}, {"exit": 1}]  # G-0706e: outside the scope, so not committed
        self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.out.clear()
        self.run_fix_try_once(goal)
        text = "\n".join(self.out)
        self.assertIn("is not clean", text)
        self.assertRegex(text, rf"Goal {goal} task {T1}: the changes in T-01\.outside\.patch were left by the builder step of the earlier failed try \(reason builder\)\.")

    def run_fix_try_once(self, goal):
        from umwayi import goalrun as gr
        self.make_env([{"steps": rs.builder_steps(), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        return gr.run_fix_try(self.env, goal, T1)


if __name__ == "__main__":
    unittest.main()
