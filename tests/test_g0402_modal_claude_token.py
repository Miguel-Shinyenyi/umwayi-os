"""G-0402 (PR 536): the cooperative container token path.

The owner's word, 2026-12-21: "Do you approve me building this credential change into PR 536, and adding token_env:
CLAUDE_CODE_OAUTH_TOKEN to the Claude rows of agents.yaml? YES".

Run 8 on Modal: the project user held the token and `claude auth status` there said signed in, yet the gate said `not signed in`,
because `claude_env` removes the token and only a Seatbelt start (a Mac) passed it. The Modal slice now sets the fixed word
`UMWAYI_COOPERATIVE_CONTAINER=1` for the admin's project. On Linux, a Claude Code agent that names `token_env` takes that one
variable, by name, with no `confine: true`. Every test here uses a planted fake value; no token is read and no helper is started."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import agents, confine

NAME = "CLAUDE_CODE_OAUTH_TOKEN"
PLANTED = "FAKE-TOKEN-VALUE-ONE"
MARK = agents.COOPERATIVE_ENV


def agent(**kw):
    d = {"name": "c", "platform": "claude-code", "confine": False, "token_env": NAME, "env_keep": ()}
    d.update(kw)
    return type("A", (), d)()


def on_linux():
    return mock.patch.object(sys, "platform", "linux")


class MarkerTests(unittest.TestCase):
    def test_the_marker_is_the_word_one_on_linux_only(self):
        with on_linux():
            self.assertTrue(agents.cooperative_container({MARK: "1"}))
            for bad in ("", "0", "true", "yes", "11", " 1"):
                self.assertFalse(agents.cooperative_container({MARK: bad}), bad)
            self.assertFalse(agents.cooperative_container({}))
            self.assertFalse(agents.cooperative_container(None))
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertFalse(agents.cooperative_container({MARK: "1"}))  # a Mac never takes this path

    def test_the_name_of_the_marker_holds_no_secret_word(self):
        self.assertEqual(MARK, "UMWAYI_COOPERATIVE_CONTAINER")
        for word in ("TOKEN", "KEY", "SECRET", "PASSWORD", "CREDENTIAL"):
            self.assertNotIn(word, MARK)


class PassTests(unittest.TestCase):
    def setUp(self):
        p = on_linux()
        p.start()
        self.addCleanup(p.stop)

    def test_the_token_passes_by_name_for_a_claude_agent_with_token_env(self):
        self.assertEqual(agents.cooperative_token_pass({MARK: "1", NAME: PLANTED}, agent()), {NAME: PLANTED})

    def test_nothing_passes_without_the_marker(self):
        self.assertEqual(agents.cooperative_token_pass({NAME: PLANTED}, agent()), {})
        self.assertEqual(agents.cooperative_token_pass({MARK: "0", NAME: PLANTED}, agent()), {})

    def test_nothing_passes_in_every_other_case_even_with_the_marker(self):
        cases = [
            ("no token_env", {"token_env": None}),
            ("another name", {"token_env": "ANTHROPIC_API_KEY"}),
            ("kiro", {"platform": "kiro"}),
            ("muse", {"platform": "muse"}),
            ("opencode", {"platform": "opencode"}),
            ("copilot", {"platform": "copilot"}),
        ]
        environ = {MARK: "1", NAME: PLANTED, "ANTHROPIC_API_KEY": PLANTED}
        for label, kw in cases:
            with self.subTest(case=label):
                self.assertEqual(agents.cooperative_token_pass(environ, agent(**kw)), {})

    def test_an_unset_or_empty_variable_passes_nothing(self):
        self.assertEqual(agents.cooperative_token_pass({MARK: "1"}, agent()), {})
        self.assertEqual(agents.cooperative_token_pass({MARK: "1", NAME: ""}, agent()), {})

    def test_the_child_gains_exactly_one_name_beyond_claude_env(self):
        environ = {MARK: "1", NAME: PLANTED, "ANTHROPIC_API_KEY": PLANTED, "ANTHROPIC_AUTH_TOKEN": PLANTED, "GH_TOKEN": PLANTED,
                   "PATH": "/usr/bin", "HOME": "/home/x"}
        base = agents.claude_env(environ)
        child = dict(base)
        child.update(agents.cooperative_token_pass(environ, agent()))
        self.assertEqual(set(child) - set(base), {NAME})
        for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GH_TOKEN"):
            self.assertNotIn(name, child)

    def test_the_seatbelt_rule_is_unchanged(self):
        confined = agent(confine=True)
        self.assertEqual(agents.token_pass({NAME: PLANTED}, confined, True), {NAME: PLANTED})
        self.assertEqual(agents.token_pass({NAME: PLANTED, MARK: "1"}, agent(), False), {})  # the marker does not feed the old function
        self.assertFalse(agents.token_wanted(agent(), True))  # no confine: the Seatbelt start still refuses it

    def test_the_fixed_line_holds_the_agent_name_and_no_value(self):
        line = agents.cooperative_line("u-guide2")
        self.assertEqual(line, "Gate: claude token passed by name for u-guide2 (cooperative container)")
        self.assertNotIn(PLANTED, line)


HEAD = "agents:\n  - name: c\n    platform: claude-code\n    command: claude\n    workdir: {work}\n"


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="g0402-"))
        self.work = Path(tempfile.mkdtemp(prefix="g0402w-"))  # the work folder is never inside the root
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(shutil.rmtree, self.work, True)

    def check(self, extra, head=HEAD, environ=None, platform="linux"):
        text = (head + extra).replace("{work}", str(self.work))
        with mock.patch.object(sys, "platform", platform), mock.patch.dict(os.environ, environ or {}, clear=False):
            for key in (MARK,):
                if environ is None or key not in environ:
                    os.environ.pop(key, None)
            return agents.check_text(text, self.root)

    def test_token_env_without_confine_is_refused_without_the_marker(self):
        loaded, problems = self.check(f"    token_env: {NAME}\n")
        self.assertIsNone(loaded)
        self.assertIn("confine", " ".join(p.message for p in problems))

    def test_token_env_without_confine_is_accepted_with_the_marker_on_linux(self):
        loaded, problems = self.check(f"    token_env: {NAME}\n", environ={MARK: "1"})
        self.assertFalse(problems, [p.message for p in problems])
        self.assertEqual(agents.find(loaded, "c").token_env, NAME)

    def test_the_marker_does_not_help_on_a_mac(self):
        loaded, problems = self.check(f"    token_env: {NAME}\n", environ={MARK: "1"}, platform="darwin")
        self.assertIsNone(loaded)
        self.assertIn("confine", " ".join(p.message for p in problems))

    def test_every_other_token_refusal_holds_with_the_marker(self):
        for bad in ("ANTHROPIC_API_KEY", "sk-ant-planted", "OTHER"):
            loaded, problems = self.check(f"    token_env: {bad}\n", environ={MARK: "1"})
            self.assertIsNone(loaded, bad)
            self.assertIn("token_env", " ".join(p.message for p in problems), bad)
        kiro = HEAD.replace("claude-code", "kiro").replace("command: claude", "command: kiro-cli")
        loaded, problems = self.check(f"    token_env: {NAME}\n", head=kiro, environ={MARK: "1"})
        self.assertIsNone(loaded)
        self.assertIn("only for platform claude-code", " ".join(p.message for p in problems))

    def test_the_old_confined_form_still_loads_everywhere(self):
        loaded, problems = self.check(f"    confine: true\n    token_env: {NAME}\n")
        self.assertFalse(problems)


AUTH_OAUTH = json.dumps({"loggedIn": True, "authMethod": "oauth_token", "apiProvider": "firstParty"}).encode()
AUTH_NONE = json.dumps({"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"}).encode()


class GateTests(unittest.TestCase):
    """The gate with a fake child runner: `auth status` answers signed in only when the token is in the child's environment."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="g0402g-"))
        self.work = Path(tempfile.mkdtemp(prefix="g0402gw-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.addCleanup(shutil.rmtree, self.work, True)
        self.seen = []

        def fake_run(argv, stdin, timeout, cwd, env=None, **kw):
            self.seen.append((list(argv), dict(env or {})))
            if "-v" in argv or "--version" in argv:
                return 0, b"2.1.346 (Claude Code)\n"
            if "auth" in argv:
                return (0, AUTH_OAUTH) if NAME in (env or {}) else (1, AUTH_NONE)
            return agents.SELFTEST_EXIT, b""
        p = mock.patch.object(agents, "_run_child", fake_run)
        p.start()
        self.addCleanup(p.stop)
        w = mock.patch.object(agents.shutil, "which", lambda c, *a, **k: "/usr/local/bin/claude")
        w.start()
        self.addCleanup(w.stop)
        f = mock.patch.object(agents, "_assert_allowed", lambda argv, **k: argv)
        f.start()
        self.addCleanup(f.stop)

    def gate(self, environ, token_env=NAME):
        ag = agent(name="u-guide2", workdir=str(self.work), token_env=token_env)
        ag.command, ag.transport, ag.kiro_agent = "claude", "cli", None
        env = {"PATH": "/usr/bin", "HOME": str(self.root)}
        env.update(environ)
        with on_linux(), mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(agents, "scrub_applies", lambda *a, **k: False):
            return agents.gate_checks(ag, self.root, mode=agents.RUN)

    def login(self, gate):
        return [c for c in gate.checks if c.name == "login"][0]

    def test_with_the_marker_and_the_token_the_login_check_passes_and_names_the_agent_only(self):
        gate = self.gate({MARK: "1", NAME: PLANTED})
        check = self.login(gate)
        self.assertTrue(check.ok, check.detail)
        self.assertIn(agents.cooperative_line("u-guide2"), check.detail)
        self.assertNotIn(PLANTED, check.detail)
        auth_env = [e for a, e in self.seen if "auth" in a][0]
        self.assertEqual(auth_env.get(NAME), PLANTED)
        self.assertNotIn("ANTHROPIC_API_KEY", auth_env)

    def test_without_the_marker_the_gate_is_as_before_and_says_not_signed_in(self):
        gate = self.gate({NAME: PLANTED})
        check = self.login(gate)
        self.assertFalse(check.ok)
        self.assertIn("not signed in", check.detail)
        auth_env = [e for a, e in self.seen if "auth" in a][0]
        self.assertNotIn(NAME, auth_env)

    def test_with_the_marker_but_no_variable_the_fixed_unset_word_is_the_answer(self):
        gate = self.gate({MARK: "1"})
        check = self.login(gate)
        self.assertFalse(check.ok)
        self.assertEqual(check.detail, agents.TOKEN_UNSET)

    def test_an_agent_without_token_env_gets_no_token_even_with_the_marker(self):
        gate = self.gate({MARK: "1", NAME: PLANTED}, token_env=None)
        self.assertFalse(self.login(gate).ok)
        auth_env = [e for a, e in self.seen if "auth" in a][0]
        self.assertNotIn(NAME, auth_env)


class ContainerTests(unittest.TestCase):
    def project(self, owner):
        return type("P", (), {"home": "/home/umwayi-self", "user": "umwayi-self", "owner": owner})()

    def test_the_slice_sets_the_marker_only_for_the_admins_project(self):
        from deploy import container
        admin = {container.ADMIN_OWNER_ENV: "owner-a", NAME: PLANTED}
        env = container.child_environ(self.project("owner-a"), admin)
        self.assertEqual(env.get(MARK), "1")
        self.assertEqual(env.get(NAME), PLANTED)  # the variable and the marker travel together
        other = container.child_environ(self.project("owner-b"), admin)
        self.assertNotIn(MARK, other)
        self.assertNotIn(NAME, other)
        none = container.child_environ(self.project("owner-a"), {NAME: PLANTED})
        self.assertNotIn(MARK, none)  # no admin named: fails closed

    def test_the_start_code_passes_the_token_only_through_the_fixed_helper(self):
        src = (Path(__file__).resolve().parent.parent / "umwayi" / "agents.py").read_text(encoding="utf-8")
        self.assertIn("cooperative_token_pass(os.environ, self.agent)", src)
        self.assertIn("cooperative_token_pass(os.environ, agent)", src)


if __name__ == "__main__":
    unittest.main()
