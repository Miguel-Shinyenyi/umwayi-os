"""G-0024-T-01: no helper start inherits another service's credential (umwayi/agents.py OTHER_CREDENTIAL_ENV)."""

import unittest

from umwayi import agents

EXPECTED = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GITLAB_TOKEN",
            "NPM_TOKEN", "NODE_AUTH_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
            "AWS_BEARER_TOKEN_BEDROCK",  # G-0548
            "GOOGLE_APPLICATION_CREDENTIALS", "AZURE_CLIENT_SECRET", "OPENAI_API_KEY", "HF_TOKEN",
            "HUGGING_FACE_HUB_TOKEN", "MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET")


def parent_env() -> dict:
    """A parent environment with every other credential set, plus plain names that must survive."""
    env = {name: f"secret-{i}" for i, name in enumerate(agents.OTHER_CREDENTIAL_ENV)}
    env.update({"HOME": "/home/owner", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    return env


class OtherCredentialList(unittest.TestCase):
    def test_exact_names(self):
        self.assertEqual(len(EXPECTED), 18)
        self.assertEqual(len(set(agents.OTHER_CREDENTIAL_ENV)), len(agents.OTHER_CREDENTIAL_ENV))
        self.assertEqual(set(agents.OTHER_CREDENTIAL_ENV), set(EXPECTED))

    def test_registry_and_cloud_names(self):
        for name in ("NPM_TOKEN", "NODE_AUTH_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
                     "GOOGLE_APPLICATION_CREDENTIALS"):
            self.assertIn(name, agents.OTHER_CREDENTIAL_ENV)

    def test_provider_names(self):
        for name in ("AZURE_CLIENT_SECRET", "OPENAI_API_KEY", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "MODAL_TOKEN_ID",
                     "MODAL_TOKEN_SECRET"):
            self.assertIn(name, agents.OTHER_CREDENTIAL_ENV)


class EnvBuildersDropThem(unittest.TestCase):
    def check(self, builder):
        parent = parent_env()
        before = dict(parent)
        env = builder(parent)
        self.assertEqual(parent, before, "the parent environment must not change")
        leaked = sorted(set(env) & set(agents.OTHER_CREDENTIAL_ENV))
        self.assertEqual(leaked, [])
        for name in ("HOME", "PATH", "LANG"):
            self.assertEqual(env.get(name), parent[name])

    def test_claude_env(self):
        self.check(agents.claude_env)

    def test_kiro_env(self):
        self.check(agents.kiro_env)

    def test_muse_env(self):
        self.check(agents.muse_env)


class KeepProblemRefusesThem(unittest.TestCase):
    def test_each_name_refused(self):
        for name in agents.OTHER_CREDENTIAL_ENV:
            with self.subTest(name=name):
                self.assertIsNotNone(agents.keep_problem(name))

    def test_plain_name_still_allowed(self):
        self.assertIsNone(agents.keep_problem("MY_PROJECT_SETTING"))

    def test_enforced_env_never_passes_them(self):
        class A:
            platform = "claude-code"
            env_keep = agents.OTHER_CREDENTIAL_ENV
        env = agents.enforced_env(parent_env(), A())
        self.assertEqual(sorted(set(env) & set(agents.OTHER_CREDENTIAL_ENV)), [])


if __name__ == "__main__":
    unittest.main()
