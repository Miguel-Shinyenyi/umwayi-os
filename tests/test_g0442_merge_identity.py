"""G-0442 (Q-1204): the merge tool made its merge commit with no git identity and exited 2 at publish, where the environment has no global
git config and no address git can guess. Real git in a temporary folder, no network."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools import merge_main  # noqa: E402

NO_IDENTITY = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/nonexistent", "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.useConfigOnly",
               "GIT_CONFIG_VALUE_0": "true", "LC_ALL": "C"}


def sh(cwd, *args, env):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        sh(self.root, "init", "-q", "-b", "main", env=NO_IDENTITY)
        (Path(self.root) / "a.txt").write_text("a\n")
        sh(self.root, "add", "a.txt", env=NO_IDENTITY)

    def with_env(self, env):
        old = os.environ.copy()
        os.environ.clear()
        os.environ.update(env)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        return merge_main.Git(self.root)

    def test_without_an_identity_a_commit_of_the_tool_works(self):
        self.assertNotEqual(sh(self.root, "commit", "-q", "-m", "x", env=NO_IDENTITY).returncode, 0, "the fault is real here")
        git = self.with_env(NO_IDENTITY)
        r = git.run("commit", "-q", "-m", "x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(git.text("log", "-1", "--format=%an <%ae>")[1].strip(), "umwayi-os supervisor <umwayi-os@invalid>")

    def test_a_configured_identity_is_left_alone(self):
        env = {**NO_IDENTITY, "GIT_AUTHOR_NAME": "Own", "GIT_AUTHOR_EMAIL": "own@example.invalid",
               "GIT_COMMITTER_NAME": "Own", "GIT_COMMITTER_EMAIL": "own@example.invalid"}
        git = self.with_env(env)
        self.assertEqual(git.run("commit", "-q", "-m", "x").returncode, 0)
        self.assertEqual(git.text("log", "-1", "--format=%an")[1].strip(), "Own")


if __name__ == "__main__":
    unittest.main()
