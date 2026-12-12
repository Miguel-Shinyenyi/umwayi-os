"""deploy/safety.py (G-0256 T-06): the blocklist scan before a push, with a real git."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from deploy import safety

WORD = "Zentrobank"  # a made up name that stands for an employer
ENV = {safety.BLOCKLIST_ENV: f"{WORD}\n  Other Client Ltd \nab\n{WORD.lower()}"}
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@invalid",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
ZERO = "0" * 40


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "root"
        self.bare = Path(self.tmp.name) / "origin.git"
        self.git(None, "init", "-q", "--bare", "-b", "main", str(self.bare))
        self.git(None, "init", "-q", "-b", "main", str(self.root))
        self.git(self.root, "remote", "add", "origin", str(self.bare))
        self.commit("README.md", "hello\n", "first")
        self.git(self.root, "push", "-q", "origin", "main")
        self.git(self.root, "fetch", "-q", "origin")
        self.said = []

    def git(self, cwd, *args, env=None, check=True):
        p = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=dict(os.environ, **GIT_ENV, **(env or {})))
        if check and p.returncode != 0:
            raise AssertionError(p.stderr)
        return p

    def commit(self, name, text, message="work"):
        (self.root / name).write_text(text)
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-q", "-m", message)
        return self.git(self.root, "rev-parse", "HEAD").stdout.strip()

    def scan(self, local, remote, kind="hackathon", env=ENV):
        def git(args, cwd=None):
            p = self.git(self.root, *args, check=False)
            return p.returncode, p.stdout
        return safety.prepush(kind, [f"refs/heads/x {local} refs/heads/x {remote}"], env, git, self.said.append)


class WordTests(unittest.TestCase):
    def test_the_blocklist_is_trimmed_lowered_and_has_no_doubles_or_short_entries(self):
        self.assertEqual(safety.words(ENV), ["zentrobank", "other client ltd"])
        self.assertEqual(safety.words({}), [])
        self.assertEqual(safety.hits("we met ZENTROBANK and Other  Client Ltd", safety.words(ENV)), 1)


class ScanTests(Case):
    def test_a_clean_push_goes_and_a_push_with_a_listed_word_is_refused_without_saying_it(self):
        base = self.git(self.root, "rev-parse", "HEAD").stdout.strip()
        clean = self.commit("a.txt", "nothing to see\n")
        self.assertEqual(self.scan(clean, base), 0)
        for name, text, message in (("b.txt", f"client: {WORD.upper()}\n", "work"), ("c.txt", "fine\n", f"for {WORD}"),
                                    (f"{WORD}.txt", "fine\n", "work")):
            head = self.commit(name, text, message)
            self.assertEqual(self.scan(head, clean), 1, name)
            self.assertEqual(self.scan(head, ZERO), 1, name)  # as a new branch
            self.git(self.root, "reset", "-q", "--hard", clean)
        said = "\n".join(self.said)
        self.assertIn("entry of the blocklist", said)
        self.assertNotIn(WORD.lower(), said.lower())

    def test_a_removed_line_with_the_word_is_not_a_hit(self):
        with_word = self.commit("a.txt", f"{WORD}\n")
        without = self.commit("a.txt", "clean\n")
        self.assertEqual(self.scan(without, with_word), 0)

    def test_no_blocklist_refuses_a_hackathon_push_and_lets_the_self_project_go(self):
        head = self.git(self.root, "rev-parse", "HEAD").stdout.strip()
        self.assertEqual(self.scan(head, ZERO, env={}), 1)
        self.assertEqual(self.scan(head, ZERO, kind="self", env={}), 0)

    def test_what_cannot_be_read_is_refused_and_a_deleted_branch_is_let_go(self):
        self.assertEqual(self.scan("f" * 40, "e" * 40), 1)
        self.assertEqual(self.scan(ZERO, "e" * 40), 0)
        self.assertIsNone(safety.added_text("not-a-sha", ZERO))

    def test_the_installed_hook_stops_a_real_git_push(self):
        tool = str(Path(safety.__file__).resolve().parent.parent)
        self.assertTrue(safety.install_hook(self.root, "hackathon", tool, sys.executable, repo=str(self.bare)))
        self.commit("b.txt", f"about {WORD}\n")
        p = self.git(self.root, "push", "origin", "main", env=ENV, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("push refused", p.stderr)
        self.assertNotIn(WORD.lower(), p.stderr.lower())
        remote = self.git(None, "--git-dir", str(self.bare), "log", "--format=%s", "main").stdout
        self.assertNotIn("work", remote)
        self.git(self.root, "reset", "-q", "--hard", "HEAD~1")
        self.commit("c.txt", "clean\n")
        self.assertEqual(self.git(self.root, "push", "origin", "main", env=ENV, check=False).returncode, 0)

    def test_a_hook_is_not_written_with_a_path_that_a_shell_would_read(self):
        self.assertFalse(safety.install_hook(self.root, "hackathon", '/opt/x"; rm -rf /', repo="https://github.com/a/b"))
        self.assertFalse(safety.install_hook(self.root, "other", "/opt/x", repo="https://github.com/a/b"))
        self.assertFalse(safety.install_hook(self.root, "hackathon", "/opt/x", repo='https://github.com/a/b"; x'))
        self.assertFalse(safety.install_hook(self.root, "hackathon", "/opt/x"))  # no repo: no hook
        self.assertEqual(safety.main(["prepush"]), 1)

    def test_a_push_to_any_other_address_is_refused_with_the_fixed_word(self):
        tool = str(Path(safety.__file__).resolve().parent.parent)
        self.assertTrue(safety.install_hook(self.root, "self", tool, sys.executable, repo=str(self.bare)))
        elsewhere = Path(self.tmp.name) / "elsewhere.git"
        self.git(None, "init", "-q", "--bare", "-b", "main", str(elsewhere))
        self.commit("d.txt", "clean\n")
        p = self.git(self.root, "push", str(elsewhere), "main", check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("submit_refused", p.stderr)
        self.assertEqual(self.git(None, "--git-dir", str(elsewhere), "branch", "--list").stdout, "")
        self.assertEqual(self.git(self.root, "push", "origin", "main", check=False).returncode, 0)  # its own repo: fine


class OutsideTests(unittest.TestCase):
    def test_commands_that_send_work_out_of_the_repo_get_the_fixed_word(self):
        for argv in (["gh", "release", "create", "v1"], ["npm", "publish"], ["/usr/bin/twine", "upload", "dist/x"],
                     ["curl", "-X", "POST", "https://devpost.com/submit"], ["vercel", "--prod"], ["gh", "pr", "merge", "3"],
                     ["docker", "push", "x"], ["modal", "deploy", "app.py"], ["gh", "--repo", "a/b", "release", "list"]):
            self.assertEqual(safety.outside_action(argv), safety.SUBMIT_REFUSED, argv)
        for argv in (["git", "status"], ["gh", "pr", "create", "--draft"], ["npm", "test"], ["python3", "-m", "unittest"],
                     [], None, ["curl", "https://api.github.com/repos/a/b"]):
            self.assertIsNone(safety.outside_action(argv), argv)

    def test_the_same_repo_is_told_whatever_its_spelling(self):
        repo = "https://github.com/Someone/Toy"
        for url in (repo, repo + ".git", repo.lower() + "/", " " + repo):
            self.assertTrue(safety.same_repo(url, repo), url)
        for url in ("https://github.com/someone/toy2", "git@github.com:someone/toy.git", "", None):
            self.assertFalse(safety.same_repo(url, repo), url)
        self.assertFalse(safety.same_repo(repo, ""))


if __name__ == "__main__":
    unittest.main()
