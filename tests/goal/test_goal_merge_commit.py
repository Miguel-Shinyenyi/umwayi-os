"""G-M0011 T-01: the merge commit finder in goalgit.

`goalgit.merge_commit` reads local main only: it returns the one commit whose subject ends with the pull request
number in parentheses, and nothing when none or more than one matches.
"""

import os
import tempfile
import unittest
from pathlib import Path

from tests.goal import fakeroot
from tests.goal.fakeroot import FakeGit
from umwayi import goalgit as gg


class MergeCommitTests(unittest.TestCase):
    def setUp(self):
        fakeroot.needs_git()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(os.path.realpath(self._tmp.name))
        self.repo = FakeGit(self.base)
        self.n = 0

    def commit(self, subject):
        self.n += 1
        return self.repo.commit(f"file{self.n}.txt", "x\n", subject)

    def test_a_squash_commit_ending_in_the_number_is_found_as_a_full_hash(self):
        sha = self.commit("Add the feature (#42)")
        self.assertEqual(len(sha), 40)
        found = gg.merge_commit(self.repo.path, 42)
        self.assertEqual(found, sha)
        self.assertEqual(len(found), 40)
        self.assertRegex(found, r"^[0-9a-f]{40}$")

    def test_only_the_exact_parenthesized_suffix_matches(self):
        self.commit("Add the feature (#43)")
        for subject in ("Add (#42) later", "Add (#142)", "Add (#420)", "Add (#42).", "Add #42", "Add (42)"):
            self.commit(subject)
        self.assertIsNone(gg.merge_commit(self.repo.path, 42))
        sha = self.commit("Exact match (#42)")
        self.assertEqual(gg.merge_commit(self.repo.path, 42), sha)

    def test_no_match_returns_none(self):
        self.commit("Something else")
        self.commit("Another change (#41)")
        self.assertIsNone(gg.merge_commit(self.repo.path, 42))

    def test_two_matches_return_none(self):
        self.commit("First (#42)")
        self.commit("Second (#42)")
        self.assertIsNone(gg.merge_commit(self.repo.path, 42))

    def test_different_numbers_find_their_own_commits(self):
        first = self.commit("One (#7)")
        second = self.commit("Two (#8)")
        self.assertEqual(gg.merge_commit(self.repo.path, 7), first)
        self.assertEqual(gg.merge_commit(self.repo.path, 8), second)

    def test_a_commit_only_on_another_branch_is_not_on_main(self):
        self.commit("On main (#41)")
        fakeroot.git(self.repo.path, "checkout", "-q", "-b", "side")
        self.commit("On side (#42)")
        fakeroot.git(self.repo.path, "checkout", "-q", "main")
        self.assertIsNone(gg.merge_commit(self.repo.path, 42))

    def test_a_number_only_in_the_body_does_not_match(self):
        fakeroot.git(self.repo.path, "commit", "-q", "--allow-empty", "-m", "Title without number",
                     "-m", "Body ends (#42)")
        self.assertIsNone(gg.merge_commit(self.repo.path, 42))

    def test_bad_number_is_refused(self):
        for bad in (0, -1, True, "42", None, 4.2):
            with self.subTest(number=bad):
                with self.assertRaises(ValueError):
                    gg.merge_commit(self.repo.path, bad)

    def state(self):
        root = self.repo.path
        refs = fakeroot.git(root, "for-each-ref", "--format=%(refname) %(objectname)")
        main = fakeroot.git(root, "rev-parse", "refs/heads/main")
        head = fakeroot.git(root, "rev-parse", "HEAD")
        wts = fakeroot.git(root, "worktree", "list", "--porcelain")
        status = fakeroot.git(root, "status", "--porcelain=v1", "--untracked-files=all")
        files = {}
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if ".git" in rel.parts or not path.is_file():
                continue
            files[str(rel)] = path.read_bytes()
        return refs, main, head, wts, status, files

    def test_finder_leaves_main_branches_and_worktrees_unchanged(self):
        match = self.commit("Squash merge (#42)")
        fakeroot.git(self.repo.path, "branch", "keep")
        linked = self.base / "linked-worktree"
        fakeroot.git(self.repo.path, "worktree", "add", "-q", "-b", "side", str(linked), "main")
        (linked / "untracked.txt").write_text("keep me\n", encoding="utf-8")
        before = self.state()
        before_linked = sorted((str(p.relative_to(linked)), p.read_bytes())
                               for p in linked.rglob("*") if p.is_file())
        self.assertEqual(gg.merge_commit(self.repo.path, 42), match)
        after_linked = sorted((str(p.relative_to(linked)), p.read_bytes())
                              for p in linked.rglob("*") if p.is_file())
        self.assertEqual(self.state(), before)
        self.assertEqual(after_linked, before_linked)


if __name__ == "__main__":
    unittest.main()
