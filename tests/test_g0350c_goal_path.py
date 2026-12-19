"""G-0350 lane C: the goal path on Modal. The push and the fetch reach the GitHub token of the Secret."""
import unittest

from umwayi import goalgit as gg


class TokenReachesTheCredentialHelper(unittest.TestCase):
    ENV = {"PATH": "/usr/bin", "HOME": "/home/p", "GH_TOKEN": "t1", "GITHUB_TOKEN": "t2", "AWS_SECRET": "z"}

    def test_a_push_gets_the_two_names_gh_reads(self):
        env = gg.spawn_env(True, self.ENV)
        self.assertEqual(env["GH_TOKEN"], "t1")
        self.assertEqual(env["GITHUB_TOKEN"], "t2")
        self.assertNotIn("AWS_SECRET", env)

    def test_every_other_git_call_gets_no_token(self):
        env = gg.spawn_env(False, self.ENV)
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)

    def test_an_empty_or_odd_value_is_dropped(self):
        env = gg.spawn_env(True, {"PATH": "/usr/bin", "HOME": "/home/p", "GH_TOKEN": "", "GITHUB_TOKEN": "a\nb"})
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)

    def test_no_token_set_changes_nothing(self):
        env = gg.spawn_env(True, {"PATH": "/usr/bin", "HOME": "/home/p"})
        self.assertEqual(set(env), set(gg.spawn_env(False, {"PATH": "/usr/bin"})) | {"HOME"})


if __name__ == "__main__":
    unittest.main()
