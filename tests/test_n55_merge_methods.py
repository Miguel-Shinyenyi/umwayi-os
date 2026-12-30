"""n55 N2 (auditor 7): a closed pull request is recorded as merged only with proof, whichever merge method closed it. Real git in a fixture root, one
test for each method: squash, rebase, MERGE COMMIT (what the umwayi merge step uses: `gh pr merge --merge`, deploy/panelstep.py `_gh_merge`), a fast forward
and a branch that never merged. Old code: a merge commit left the branch tip an ancestor of main, the merge base was the tip itself and
`branch_changed_file` was False, so a really merged task went to a gap row."""
import unittest

from tests.test_n43_closed_pr_content import FILES, ContentProof
from tests.test_n40_closed_pr_parked import TASK
from umwayi import goalgit as gg, goalpacket as gp


class MergeMethods(ContentProof):
    def setup_branch(self):
        goal = self.build({f: "old\n" for f in FILES}, {f: "new\n" for f in FILES})
        self.branch = gp.branch_name(goal, TASK)
        self.write("other.txt", "main moved on\n")  # main moves, so a merge is a real merge and a rebase has a new base
        self.git("commit", "-q", "-m", "main moved")
        return goal

    def finish(self, goal, merged):
        got, said = self.run_step(goal)
        if merged:
            self.assertEqual(got[0], "answered_yes", (got, said))
            self.assertEqual(self.state(goal, TASK), "merged")
        else:
            self.assertNotEqual(got[0], "answered_yes", (got, said))
            self.assertEqual(self.state(goal, TASK), "needs owner")

    def test_a_squash_merge_is_proved(self):
        goal = self.setup_branch()
        self.git("merge", "-q", "--squash", self.branch)
        self.git("commit", "-q", "-m", "squash (#1)")
        self.finish(goal, True)

    def test_a_rebase_merge_is_proved(self):
        goal = self.setup_branch()
        self.git("cherry-pick", self.branch)  # the same change, a new commit on main: the branch tip is not an ancestor
        self.assertNotEqual(self.git("rev-parse", "main"), self.git("rev-parse", self.branch))
        self.finish(goal, True)

    def test_a_merge_commit_is_proved(self):
        goal = self.setup_branch()
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #1", self.branch)
        self.git("merge-base", "--is-ancestor", self.branch, "main")  # the tip is an ancestor of main
        self.assertEqual(self.git("merge-base", "main", self.branch), self.git("rev-parse", self.branch), "the case of the auditor")
        self.finish(goal, True)  # old code: False for the changed file, so the task went to a gap row

    def test_a_merge_commit_after_main_was_merged_into_the_branch_is_proved(self):
        goal = self.setup_branch()
        self.git("checkout", "-q", self.branch)
        self.git("merge", "-q", "--no-ff", "-m", "Merge main into the branch", "main")
        self.git("checkout", "-q", "main")
        self.write("later.txt", "later\n")
        self.git("commit", "-q", "-m", "later")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #1", self.branch)
        self.finish(goal, True)

    def test_a_merge_commit_of_a_branch_that_never_touched_the_files_is_not_proved(self):
        goal = self.build({f: "same\n" for f in FILES}, {"unrelated.txt": "x\n"})
        branch = gp.branch_name(goal, TASK)
        self.write("other.txt", "main moved on\n")
        self.git("commit", "-q", "-m", "main moved")
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #1", branch)
        self.finish(goal, False)

    def test_a_fast_forward_has_no_merge_commit_and_goes_to_a_gap_row(self):
        goal = self.build({f: "old\n" for f in FILES}, {f: "new\n" for f in FILES})
        self.git("merge", "-q", "--ff-only", gp.branch_name(goal, TASK))
        self.finish(goal, False)

    def test_a_branch_that_never_merged_is_not_proved(self):
        goal = self.setup_branch()
        self.finish(goal, False)

    def test_the_helper_reads(self):
        goal = self.setup_branch()
        self.git("merge", "-q", "--no-ff", "-m", "Merge pull request #1", self.branch)
        sha = self.git("rev-parse", "main")
        self.assertTrue(gg.branch_changed_file(self.root, self.branch, sha, FILES[0]))
        self.assertFalse(gg.branch_changed_file(self.root, self.branch, sha, "other.txt"))
        self.assertFalse(gg.branch_changed_file(self.root, self.branch, sha, "../x"))
        self.assertFalse(gg.branch_changed_file(self.root, "no-such-branch", sha, FILES[0]))
        self.assertTrue(goal)


if __name__ == "__main__":
    unittest.main()
