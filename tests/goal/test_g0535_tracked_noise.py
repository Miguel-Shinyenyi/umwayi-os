"""G-0535 (e2e 17, G-M0044 T-01): a task branch that tracks files of the loop's own (`root/.umwayi/panel-seat-count`) and a worktree where
they and a generated file were changed. The commit of the branch never stages them, the branch gets one clean up commit once per tip, the
changed files do not park the fix try. Real git, real worktrees."""

import os
import subprocess
import unittest

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, T1
from umwayi import goalcommit, goalgit as gg, goalpacket as gp, goalrun as gr

NOISE = ("root/.umwayi/panel-seat-count", "root/.umwayi/role-rotation.json")


class TrackedNoiseTests(FixCase):
    def wt(self, goal):
        return gg.worktree_path(gg.real_root(self.root), goal, T1)

    def branch(self, goal):
        return gp.branch_name(goal, T1)

    def tip_files(self, goal):
        return set(rs.git(self.root, "ls-tree", "-r", "--name-only", self.branch(goal)).split())

    def write(self, wt, rel, text):
        full = os.path.join(wt, *rel.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)

    def failed_branch(self):
        goal = self.approved(n=1)
        steps = rs.builder_steps(files={"umwayi/piece1.py": "x = 1\n", "umwayi/other.py": "y = 1\n"})
        out = self.run_task(goal, T1, [{"steps": steps, "spend": 2}])
        self.assertEqual((out.state, out.reason), ("failed", "scope"), out)
        return goal

    def track_noise(self, goal):
        wt = self.wt(goal)
        for rel in NOISE:
            self.write(wt, rel, "1\n")
            rs.git(wt, "add", "-f", "--", rel)
        rs.git(wt, "commit", "-q", "-m", "old branch tracks loop state")

    def test_the_supervisor_commit_never_stages_noise(self):
        goal = self.failed_branch()
        wt = self.wt(goal)
        self.track_noise(goal)
        self.write(wt, NOISE[0], "2\n")  # a tracked file, changed
        self.write(wt, ".umwayi/mark.json", "{}\n")  # untracked
        self.write(wt, "umwayi/real.py", "z = 1\n")
        before = rs.git(wt, "rev-parse", "HEAD").strip()
        self.assertTrue(goalcommit.commit_worktree(self.root, wt, self.branch(goal)))
        changed = rs.git(wt, "diff", "--name-only", before, "HEAD").split()
        self.assertEqual(changed, ["umwayi/real.py"])
        with open(os.path.join(wt, *NOISE[0].split("/"))) as f:
            self.assertEqual(f.read(), "1\n", "restored from HEAD")
        self.assertNotIn(".umwayi/mark.json", rs.git(wt, "ls-tree", "-r", "--name-only", "HEAD").split())

    def test_a_branch_that_tracks_noise_is_cleaned_once(self):
        goal = self.failed_branch()
        self.track_noise(goal)
        self.assertTrue(set(NOISE) <= self.tip_files(goal))
        self.write(self.wt(goal), NOISE[1], "changed\n")  # a later run changed it: kind modified
        kept = rs.git(self.root, "rev-parse", self.branch(goal)).strip()
        self.out.clear()
        o = self.passing_try(goal, 2)
        self.assertEqual((o.exit, o.state), (0, "in review"), o)
        files = self.tip_files(goal)
        self.assertFalse(set(NOISE) & files, files)
        self.assertIn("umwayi/piece1.py", files)
        self.assertIn("umwayi/other.py", files, "real files are untouched")
        said = "\n".join(self.out)
        self.assertEqual(said.count("files of umwayi's own"), 1, said)
        history = rs.git(self.root, "rev-list", self.branch(goal)).split()
        self.assertIn(kept, history, "no rewrite")

    def test_a_changed_generated_file_does_not_park_the_try(self):
        goal = self.failed_branch()
        wt = self.wt(goal)
        self.assertIn("docs/status-log.md", self.tip_files(goal))
        self.write(wt, "docs/status-log.md", "rebuilt by a run\n")
        o = self.passing_try(goal, 2)
        self.assertEqual((o.exit, o.state), (0, "in review"), o)
        self.assertEqual(rs.git(self.root, "show", self.branch(goal) + ":docs/status-log.md").strip() != "rebuilt by a run", True)

    def test_real_changes_still_refuse(self):
        goal = self.failed_branch()
        self.write(self.wt(goal), "umwayi/piece1.py", "edited by hand\n")
        self.assertFalse(goalcommit.tidy_noise(self.root, self.wt(goal), generated=True))
        with open(os.path.join(self.wt(goal), "umwayi", "piece1.py")) as f:
            self.assertEqual(f.read(), "edited by hand\n")


if __name__ == "__main__":
    unittest.main()
