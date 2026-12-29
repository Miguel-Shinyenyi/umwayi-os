"""N-43 (audit 5, B1): a task parked as `pr_closed` is closed as merged only when its work is really on main: every listed file has, on main's tip,
the same git blob as on the closed task branch (or the task's record says already_done). A name on main is no proof for a file the task edits.
Real git in a fixture root; no network, no helper."""
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from deploy import panelstep
from tests.test_n40_closed_pr_parked import PR, TASK, Lane
from umwayi import goal as gl, goalpacket as gp, goalpr, goalstate as gs, needsyou, panelbackup, gapfeed

FILES = ("umwayi/piece1.py", "tests/goal/test_piece1.py")


class ContentProof(Lane):
    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(self.root), *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def write(self, name, text):
        p = Path(self.root) / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        self.git("add", "-f", name)

    def build(self, main_files, branch_files):
        """main holds `main_files` (name: text); the closed task branch holds those plus `branch_files` changed or added."""
        goal = self.parked()
        self.git("init", "-q", "-b", "main")
        for n, t in main_files.items():
            self.write(n, t)
        self.git("commit", "-q", "-m", "base", "--allow-empty")
        self.git("checkout", "-q", "-b", gp.branch_name(goal, TASK))
        for n, t in branch_files.items():
            self.write(n, t)
        self.git("commit", "-q", "-m", "work", "--allow-empty")
        self.git("checkout", "-q", "main")
        return goal

    def run_step(self, goal):
        said = []
        with mock.patch.object(panelbackup, "shadow_on", return_value=True), mock.patch.object(needsyou, "enabled", return_value=True), \
                mock.patch.object(gapfeed, "shadow_on_root", return_value=True), mock.patch.object(goalpr, "own_number", return_value=PR), \
                mock.patch.object(panelstep, "record_merged", side_effect=lambda r, g, t, sha, out: self.move(g, t, "merged", "observed", commit=sha) and True):
            panelstep._CLOSED_SAID.clear()
            got = panelstep.shadow_fix(str(self.root), goal, TASK, voted=False, auto=True, when=self.when, out=said.append)
        return got, said

    def test_an_edited_file_that_exists_on_main_with_older_content_is_not_merged(self):
        goal = self.build({f: "old\n" for f in FILES}, {f: "new\n" for f in FILES})
        got, said = self.run_step(goal)
        self.assertNotEqual(got[0], "answered_yes", got)  # old code: every name is on main, so the task was recorded merged
        self.assertEqual(self.state(goal, TASK), "needs owner")
        self.assertTrue(any("handed to goal creation" in s or "waits for a free gap row" in s for s in said), said)

    def test_the_same_content_on_main_and_the_branch_closes_it_as_merged(self):
        goal = self.build({f: "old\n" for f in FILES}, {f: "same\n" for f in FILES})  # N44: the branch changed them
        for f in FILES:  # main got the same content by another commit (a squash merge)
            self.write(f, "same\n")
        self.git("commit", "-q", "-m", "squash")
        got, said = self.run_step(goal)
        self.assertEqual(got[0], "answered_yes")
        self.assertEqual(self.state(goal, TASK), "merged")
        self.assertIn("the work it lists is on main", said[0])

    def test_a_new_file_the_branch_adds_and_main_lacks_is_handed_to_goal_creation(self):
        goal = self.build({FILES[0]: "same\n"}, {FILES[0]: "same\n", FILES[1]: "added\n"})
        got, said = self.run_step(goal)
        self.assertIn(got[0], ("handed", "waits"), got)
        self.assertEqual(self.state(goal, TASK), "needs owner")

    def test_a_missing_branch_is_not_satisfied(self):
        goal = self.build({f: "same\n" for f in FILES}, {f: "same\n" for f in FILES})
        self.git("branch", "-D", gp.branch_name(goal, TASK))
        got, _ = self.run_step(goal)
        self.assertNotEqual(got[0], "answered_yes")
        self.assertEqual(self.state(goal, TASK), "needs owner")

    def test_the_record_saying_already_done_closes_it_by_name(self):
        goal = self.build({f: "old\n" for f in FILES}, {f: "new\n" for f in FILES})
        tv = mock.Mock()
        tv.tasks = {TASK: mock.Mock(cause="already_done")}
        with mock.patch.object(gs, "view", return_value={goal: tv}):
            got, _ = self.run_step(goal)
        self.assertEqual(got[0], "answered_yes")


if __name__ == "__main__":
    unittest.main()
