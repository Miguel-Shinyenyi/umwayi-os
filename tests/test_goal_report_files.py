"""G-0099 T-01: the `Files changed` line of `goal report` is the number of files that differ between the base of the task
and its branch. It needs no worktree and no state, and says `not counted` when the branch is gone.

The commands run as in tests/goal/test_report.py: fake agents as real child processes, the system `git` in a temporary
repo.
"""

import os
import re
import shutil
import tempfile
import unittest

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalgit as gg
from umwayi import goalstate as gs


def scripts(goal, task="T-01", n=1, verdict="pass"):
    return [{"steps": rs.builder_steps(goal=goal, task=task, n=n), "spend": 5},
            {"steps": rs.tester_steps((verdict,)), "spend": 2}, {"steps": rs.check_steps(), "spend": 2}]


class FilesChangedTests(cs.CmdCase):
    def run_goal(self, goal, task="T-01", n=1):
        self.assertEqual(self.call("run", goal, scripts=scripts(goal, task, n)), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, task)["state"], "in review")

    def failed(self):
        goal = self.g_approved()
        self.assertEqual(self.call("run", goal, scripts=scripts(goal, verdict="fail")), 2, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "failed")
        return goal

    def counted(self, goal, task="T-01"):
        """The words after `Files changed:` in the section of `task` of a fresh report."""
        self.out.clear()
        self.assertEqual(self.call("report", goal), 0, self.err)
        section = "\n".join(self.out).split(f"## {task}: ")[1].split("\n## ")[0]
        [words] = re.findall(r"^- Files changed: (.*)$", section, re.M)
        return words

    def differing(self, base, goal, task="T-01"):
        return len(rs.git(self.root, "diff", "--name-only", base, gg.task_branch(goal, task)).splitlines())

    def worktree(self, goal, task="T-01"):
        return gg.worktree_path(gg.real_root(self.root), goal, task)

    def commit_on_branch(self, goal, name):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "tree")
        rs.git(self.root, "worktree", "add", "-q", path, gg.task_branch(goal, "T-01"))
        with open(os.path.join(path, name), "w", encoding="utf-8") as f:
            f.write("later\n")
        rs.git(path, "add", name)
        rs.git(path, "commit", "-q", "-m", "later")
        rs.git(self.root, "worktree", "remove", path)

    def test_a_task_in_review_with_its_worktree_removed_is_counted(self):
        goal = self.g_approved()
        self.run_goal(goal)
        self.assertFalse(os.path.exists(self.worktree(goal)))
        base = gs.read_task(self.root, goal, "T-01")["base"]
        self.assertEqual(self.differing(base, goal), 2)  # piece1.py and the status part
        self.assertEqual(self.counted(goal), "2")

    def test_a_commit_after_the_reviewed_tip_raises_the_number_by_one(self):
        goal = self.g_approved()
        self.run_goal(goal)
        before = int(self.counted(goal))
        self.commit_on_branch(goal, "later.txt")
        self.assertEqual(int(self.counted(goal)), before + 1)

    def test_a_merged_task_is_counted(self):
        goal = self.g_approved()
        self.run_goal(goal)
        rs.git(self.root, "merge", "-q", "--ff-only", gg.task_branch(goal, "T-01"))
        self.assertEqual(self.call("merged", goal, "T-01"), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "merged")
        self.assertEqual(self.counted(goal), "2")

    def test_a_failed_task_is_counted_with_and_without_its_worktree(self):
        goal = self.failed()
        self.assertEqual(self.counted(goal), "2")
        rs.git(self.root, "worktree", "remove", self.worktree(goal))
        self.assertEqual(self.counted(goal), "2")

    def test_a_fix_try_does_not_move_the_base_of_the_count(self):
        goal = self.failed()
        first = gs.read_task(self.root, goal, "T-01")["base"]
        fix = scripts(goal)
        fix[0] = {"steps": rs.builder_steps(goal=goal, files={"umwayi/piece1.py": "x = 2\n"}, status=None), "spend": 5}
        self.assertEqual(gl.fix_run(self.ctx(fix), goal, "T-01"), 0, self.err)
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["base"], first)  # the record now holds the try's start
        self.assertEqual(self.counted(goal), "2")

    def test_a_deleted_branch_is_not_counted_and_the_report_exits_0(self):
        goal = self.g_approved()
        self.run_goal(goal)
        rs.git(self.root, "branch", "-q", "-D", gg.task_branch(goal, "T-01"))
        self.assertEqual(self.counted(goal), "not counted")  # `counted` asserts the exit code 0

    def test_a_stacked_second_task_counts_only_its_own_files(self):
        goal = self.g_approved(2)
        self.run_goal(goal)
        self.run_goal(goal, "T-02", 2)
        base = gs.read_task(self.root, goal, "T-02")["base"]
        self.assertEqual(base, rs.git(self.root, "rev-parse", gg.task_branch(goal, "T-01")))
        self.assertEqual(self.differing("main", goal, "T-02"), 4)  # both tasks' files are on the branch
        self.assertEqual(self.counted(goal, "T-02"), "2")

    def test_a_task_that_never_started_is_not_counted(self):
        goal = self.g_approved()
        self.assertEqual(self.counted(goal), "not counted")


if __name__ == "__main__":
    unittest.main()
