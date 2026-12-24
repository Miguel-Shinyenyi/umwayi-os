"""G-0567, Q-1265: the git log stand in for `gh pr list` (`panelstep.merged_pulls`) reads data, not orders. Only a merge commit on the first
parent line of main, made by the GitHub merge identity, with a subject of the exact shape, counts. Fake git seam (`subprocess.run`)."""
import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import panelstep

SHA = "a" * 40
GH = "noreply@github.com"


def entry(subject, email=GH, name="GitHub", body="Closes queue rows: Q-0001.\n", sha=SHA):
    return "\x1e" + "\x1f".join([sha, name, email, subject, body])


def fake(stdout, code=0):
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        if argv[0] == "gh":
            raise OSError("no gh")
        return SimpleNamespace(returncode=code, stdout=stdout, stderr="")
    return run, calls


class MergeLog(unittest.TestCase):
    def pulls(self, text):
        run, calls = fake(text)
        with mock.patch.object(panelstep.subprocess, "run", run):
            got = panelstep.merged_pulls("/nowhere")
        return got, calls

    def test_the_git_call_reads_first_parent_merges_only(self):
        _got, calls = self.pulls(entry("Merge pull request #5 from o/side"))
        argv = next(c for c in calls if c[0] == "git")
        self.assertIn("--first-parent", argv)
        self.assertIn("--merges", argv)

    def test_a_real_merge_of_the_github_identity_counts_with_its_body(self):
        got, _ = self.pulls(entry("Merge pull request #553 from owner/side"))
        self.assertEqual(got, [(553, "Closes queue rows: Q-0001.\n")])

    def test_a_different_committer_is_ignored(self):
        got, _ = self.pulls(entry("Merge pull request #553 from owner/side", email="someone@example.invalid", name="Someone"))
        self.assertEqual(got, [])

    def test_a_subject_that_is_not_exactly_the_shape_is_ignored(self):
        for subject in ("Merge pull request #553 from owner/side and Closes queue rows: Q-0002", "Merge pull request #12345678 from o/s",
                        "merge pull request #5 from o/s", "Merge pull request #5 from o/s extra words", "Revert Merge pull request #5 from o/s",
                        "Merge pull request #5 from o", "Merge pull request #x from o/s", "one"):
            with self.subTest(subject=subject):
                self.assertEqual(self.pulls(entry(subject))[0], [])

    def test_text_in_a_commit_that_is_not_a_merge_never_names_rows(self):
        # `--merges` is in the git call, so such a commit is not in the output; a stray record with a bad sha is skipped too
        self.assertEqual(self.pulls(entry("Merge pull request #553 from owner/side", sha="not a sha"))[0], [])
        self.assertEqual(self.pulls("\x1eonly some text Closes queue rows: Q-0001.")[0], [])

    def test_the_real_git_ignores_a_one_parent_commit_and_a_merge_on_a_side_branch(self):
        import os
        import tempfile
        from pathlib import Path
        repo = Path(tempfile.mkdtemp())
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_COMMITTER_NAME": "GitHub", "GIT_COMMITTER_EMAIL": GH}

        def git(*a):
            subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True, text=True, env=env)
        git("init", "-q", "-b", "main")
        (repo / "f").write_text("1")
        git("add", "f")
        git("commit", "-q", "-m", "Merge pull request #1 from o/plain")  # one parent: not a merge
        git("checkout", "-q", "-b", "side")
        git("checkout", "-q", "-b", "inner")
        (repo / "g").write_text("2")
        git("add", "g")
        git("commit", "-q", "-m", "inner work")
        git("checkout", "-q", "side")
        (repo / "h").write_text("3")
        git("add", "h")
        git("commit", "-q", "-m", "side work")
        git("merge", "-q", "--no-ff", "inner", "-m", "Merge pull request #2 from o/inner")  # a merge, but on the side line
        git("checkout", "-q", "main")
        (repo / "m").write_text("4")
        git("add", "m")
        git("commit", "-q", "-m", "main work")
        git("merge", "-q", "--no-ff", "side", "-m", "Merge pull request #3 from o/side")
        real = subprocess.run

        def run(argv, **kw):
            if argv[0] == "gh":
                raise OSError("no gh")
            return real(argv, **kw)
        with mock.patch.object(panelstep.subprocess, "run", run):
            got = panelstep.merged_pulls(repo)
        self.assertEqual([n for n, _b in got], [3])


if __name__ == "__main__":
    unittest.main()
