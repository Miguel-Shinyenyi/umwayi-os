"""G-0059 build 3 (docs/seatbelt-signin-design.md): the login check accepts the owner's token login, only for an agent with `token_env`.

The accepted shape is the one the owner measured on 2026-12-07 with his own token (fresh config folder, the five fields only, never the token):
exit 0, loggedIn true, authMethod oauth_token, apiProvider firstParty, no apiKeySource, no subscriptionType. Every other agent still refuses it.
No token is created, read or asked for, and no helper is started: the answers are planted JSON.
"""
import json
import unittest
from unittest import mock

from umwayi import agents

from tests.agents.support import REPO, SECRET

EMAIL = "owner@example.invalid"
MEASURED = {"loggedIn": True, "authMethod": "oauth_token", "apiProvider": "firstParty", "email": EMAIL, "orgId": SECRET}


def j(obj) -> bytes:
    return json.dumps(obj).encode("utf-8")


def measured(**kw) -> dict:
    d = dict(MEASURED)
    for k, v in kw.items():
        if v is None:
            d.pop(k, None)
        else:
            d[k] = v
    return d


class TokenLoginUnitTests(unittest.TestCase):
    def test_the_measured_token_login_passes_only_with_token_login(self):
        self.assertEqual(agents.login_check(0, j(MEASURED), True),
                         (True, agents.TOKEN_LOGIN_DETAIL, agents.TOKEN_LOGIN_PLAN))
        ok, detail, plan = agents.login_check(0, j(MEASURED))
        self.assertFalse(ok)
        self.assertIsNone(plan)
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN pays", detail)

    def test_without_api_provider_it_still_passes(self):
        self.assertTrue(agents.login_check(0, j(measured(apiProvider=None)), True)[0])

    def test_everything_else_is_refused_even_with_token_login(self):
        cases = [
            ("not signed in, exit 1", 1, j({"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"}), "not signed in"),
            ("loggedIn false", 0, j(measured(loggedIn=False)), "not signed in"),
            ("loggedIn missing", 0, j(measured(loggedIn=None)), "could not be confirmed"),
            ("an exit code that is not 0", 1, j(MEASURED), "could not be confirmed"),
            ("an API key source next to the token", 0, j(measured(apiKeySource="ANTHROPIC_API_KEY")), "an API key"),
            ("a null key source", 0, j(measured() | {"apiKeySource": None}), "could not be confirmed"),
            ("a cloud provider", 0, j(measured(apiProvider="bedrock")), "a cloud provider or gateway pays"),
            ("a null provider", 0, j(measured() | {"apiProvider": None}), "could not be confirmed"),
            ("an API key method", 0, j(measured(authMethod="api_key")), "an API key pays"),
            ("an unknown method", 0, j(measured(authMethod="oauth-token")), "could not be confirmed"),
            ("no answer", None, b"", "no answer within 15 s"),
            ("not JSON", 0, b"token " + SECRET.encode(), "could not be confirmed"),
        ]
        for label, code, out, words in cases:
            with self.subTest(case=label):
                ok, detail, plan = agents.login_check(code, out, True)
                self.assertFalse(ok)
                self.assertIsNone(plan)
                self.assertIn(words, detail)
                for planted in (EMAIL, SECRET):
                    self.assertNotIn(planted, detail)

    def test_a_subscription_still_passes_for_a_token_agent(self):
        sub = {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max"}
        self.assertEqual(agents.login_check(0, j(sub), True), (True, "Claude subscription (plan: max)", "max"))

    def test_the_fixed_words_hold_no_value(self):
        self.assertEqual(agents.TOKEN_LOGIN_PLAN, "owner token")
        for text in (agents.TOKEN_LOGIN_DETAIL, agents.TOKEN_LOGIN_PLAN):
            self.assertNotIn("sk-", text)
            self.assertNotIn(EMAIL, text)


class LoginGateWiringTests(unittest.TestCase):
    def test_the_gate_passes_the_flag_to_the_check(self):
        for flag, expect in ((True, True), (False, False)):
            with self.subTest(token_login=flag), mock.patch.object(agents, "_run_child", return_value=(0, j(MEASURED))):
                gate, seen = agents.Gate(), []
                ok = agents._login_gate(["claude", "auth", "status", "--json"], "/tmp", {}, gate,
                                        lambda name, passed, detail: seen.append((name, passed, detail)) or passed, flag)
                self.assertIs(ok, expect)
                self.assertEqual(gate.plan, agents.TOKEN_LOGIN_PLAN if expect else None)
                self.assertNotIn(EMAIL, seen[0][2])

    def test_every_claude_login_gate_call_names_token_env(self):
        src = (REPO / "umwayi" / "agents.py").read_text(encoding="utf-8")
        calls = src.count("_login_gate(") - src.count("def _login_gate(") - src.count("_kiro_login_gate(")
        self.assertEqual(calls, 3)
        # Four: the three gate calls plus the login_check call of agents.gate_login_refused (N52), which also names token_env. Each one names it.
        self.assertEqual(src.count("token_env is not None)"), 4)


if __name__ == "__main__":
    unittest.main()
