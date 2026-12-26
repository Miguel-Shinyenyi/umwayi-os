"""E36-10b / Q-1494 (g0706e): a builder step that fails leaves its files in the task worktree. At the end of the try umwayi commits the
files that are in the task's scope as ONE WIP commit of its own supervisor identity, so the next try starts clean and no outside patch is
made. A file outside the scope, a protected file and an owner file are never committed. Real git, fake helpers."""
from __future__ import annotations

import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1


class WipCommit(FixCase):
    def failed_builder(self, steps):
        goal = self.approved(n=1)
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason), ("failed", "builder"))
        return goal

    def wt(self, goal):
        return self.port.worktree_path(self.root, goal, T1)

    def status(self, goal):
        return rs.git(self.wt(goal), "status", "--porcelain")

    def commits(self, goal):
        base = self.record(goal).get("base")
        return rs.git(self.wt(goal), "log", "--format=%an|%s", f"{base}..HEAD").splitlines()

    def test_the_tree_is_clean_after_a_failed_builder_step(self):
        goal = self.failed_builder([{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"exit": 1}])
        self.assertEqual(self.status(goal), "")

    def test_one_wip_commit_of_the_supervisor_holds_the_file(self):
        goal = self.failed_builder([{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"exit": 1}])
        rows = self.commits(goal)
        self.assertEqual(len(rows), 1)
        self.assertRegex(rows[0], r"^umwayi-os supervisor\|umwayi-os supervisor: WIP of a failed builder step on umwayi/")
        self.assertEqual(rs.git(self.wt(goal), "show", "--name-only", "--format=", "HEAD"), "umwayi/piece1.py")

    def test_the_recorded_tip_is_the_wip_commit(self):
        goal = self.failed_builder([{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"exit": 1}])
        self.assertEqual(self.record(goal).get("tip"), rs.git(self.wt(goal), "rev-parse", "HEAD"))

    def test_a_file_outside_the_scope_and_an_owner_file_stay_out_of_the_commit(self):
        goal = self.failed_builder([{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"write": "docs/elsewhere.md", "text": "no\n"},
                                    {"write": "rules.yaml", "text": "rules: []\n"}, {"exit": 1}])
        self.assertEqual(rs.git(self.wt(goal), "show", "--name-only", "--format=", "HEAD"), "umwayi/piece1.py")
        self.assertEqual(sorted(self.status(goal).splitlines()), ["?? docs/elsewhere.md", "M rules.yaml"])

    def test_nothing_in_scope_makes_no_commit(self):
        goal = self.failed_builder([{"write": "docs/elsewhere.md", "text": "no\n"}, {"exit": 1}])
        self.assertEqual(self.commits(goal), [])

    def test_the_next_fix_try_starts_clean_and_makes_no_outside_patch(self):
        goal = self.failed_builder([{"write": "umwayi/piece1.py", "text": "x = 1\n"}, {"exit": 1}])
        self.out.clear()
        from umwayi import goalrun as gr
        self.make_env([{"steps": rs.builder_steps(), "spend": 2}, {"steps": rs.tester_steps(), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}])
        gr.run_fix_try(self.env, goal, T1)
        text = "\n".join(self.out)
        self.assertNotIn("is not clean", text)
        self.assertFalse(list(self.root.rglob("*.outside*.patch")))


if __name__ == "__main__":
    unittest.main()
