"""G-0059 build 4 (docs/seatbelt-signin-design.md): only a Seatbelt start of a Claude Code agent with `token_env` and `confine: true` passes the
owner's token variable, by name, into the child's environment. Seatbelt refuses every start until CHECKED_ON_MAC is set, so nothing passes it today.

The tests use a planted fake value. No token is created, read or asked for, and no helper is started."""
import os
import re
import sys
import unittest
from unittest import mock

from umwayi import agents, seatbelt

NAME = "CLAUDE_CODE_OAUTH_TOKEN"
PLANTED = "sk-ant-oat01-PLANTED-FAKE-VALUE"


def agent(**kw):
    d = {"name": "c", "platform": "claude-code", "confine": True, "token_env": NAME, "env_keep": ()}
    d.update(kw)
    return type("A", (), d)()


class TokenPassTests(unittest.TestCase):
    def test_a_seatbelt_start_of_a_token_agent_passes_the_variable(self):
        self.assertEqual(agents.token_pass({NAME: PLANTED}, agent(), True), {NAME: PLANTED})

    def test_nothing_passes_in_every_other_case(self):
        cases = [
            ("not a Seatbelt start", {}, False),
            ("no token_env", {"token_env": None}, True),
            ("another name", {"token_env": "ANTHROPIC_API_KEY"}, True),
            ("confine false", {"confine": False}, True),
            ("kiro", {"platform": "kiro"}, True),
            ("muse", {"platform": "muse"}, True),
        ]
        for label, kw, seat in cases:
            with self.subTest(case=label):
                self.assertEqual(agents.token_pass({NAME: PLANTED, "ANTHROPIC_API_KEY": PLANTED}, agent(**kw), seat), {})

    def test_an_unset_or_empty_variable_passes_nothing(self):
        self.assertEqual(agents.token_pass({}, agent(), True), {})
        self.assertEqual(agents.token_pass({NAME: ""}, agent(), True), {})

    def test_seat_must_be_true_not_truthy(self):
        self.assertFalse(agents.token_wanted(agent(), "yes"))

    def test_no_seatbelt_start_here_with_the_switch_off_or_off_a_mac(self):  # planted fault: the switch still gates the token
        with mock.patch.object(seatbelt, "CHECKED_ON_MAC", False):
            self.assertFalse(agents.seatbelt_start_here())
        with mock.patch.object(sys, "platform", "linux"):
            self.assertFalse(agents.seatbelt_start_here())

    def test_the_other_environments_still_never_carry_it(self):
        with mock.patch.dict(os.environ, {NAME: PLANTED, "PATH": "/usr/bin"}):
            self.assertNotIn(NAME, agents.enforced_env(os.environ, agent()))
            self.assertNotIn(NAME, agents.claude_env(os.environ))
            self.assertIsNotNone(agents.keep_problem(NAME))

    def test_the_refusal_words_hold_no_value(self):
        self.assertEqual(agents.TOKEN_UNSET, "not signed in (token_env is set in agents.yaml but the variable is not set)")
        self.assertNotIn("=", agents.TOKEN_UNSET)


class WiringTests(unittest.TestCase):
    """The three places a token may enter a child environment, read from the source, so a fourth cannot appear unseen."""
    src = open(agents.__file__, encoding="utf-8").read()

    def test_token_pass_is_called_only_by_the_gate_and_the_start(self):
        # G-0402: the cooperative container path has its own function, counted in tests/test_g0402_modal_claude_token.py
        self.assertEqual(len(re.findall(r"(?<![a-z_])token_pass\(", self.src)), 3)  # its definition, the gate environment, the start environment
        self.assertEqual(self.src.count("cooperative_token_pass("), 3)  # its definition, the gate environment, the start environment
        self.assertIn("env.update(token_pass(os.environ, agent, token_seat))", self.src)
        self.assertIn("env.update(token_pass(os.environ, self.agent, True))", self.src)

    def test_the_start_passes_it_only_on_a_seatbelt_start(self):
        self.assertIn("self.token_seat = token_wanted(self.agent, seat)", self.src)
        self.assertIn('if getattr(self, "token_seat", False):', self.src)

    def test_the_gate_refuses_an_unset_variable_before_the_login_check(self):
        i = self.src.index("done(\"login\", False, TOKEN_UNSET)")
        j = self.src.index('[found, "auth", "status", "--json"]')
        self.assertLess(i, j)


if __name__ == "__main__":
    unittest.main()
