"""N52 (e2e58): the Claude sign in probe and the gate agree, a gate that says not signed in marks the agent at once, the draw names it,
vibe `Session is already open` is no usage limit, and the Judge supply line says who could join.

Every test plants fake agents and a fake `auth status` (no helper is started, no token is read; the values are planted words)."""
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, judgesupply
from umwayi import agents, helpersession, needsyou, roleseats, verdictwhy

NAME = "CLAUDE_CODE_OAUTH_TOKEN"
MARK = agents.COOPERATIVE_ENV
PLANTED = "FAKE-TOKEN-VALUE-N52"
SIGNED = json.dumps({"loggedIn": True, "authMethod": "oauth_token", "apiProvider": "firstParty"}).encode()
NOT_SIGNED = json.dumps({"loggedIn": False, "authMethod": "none", "apiProvider": "firstParty"}).encode()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="n52-")
        self.work = tempfile.mkdtemp(prefix="n52w-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.addCleanup(shutil.rmtree, self.work, True)
        self.root = Path(self.home) / "root"
        self.root.mkdir()

    def plant(self, rows):
        text = "agents:\n"
        for name, token in rows:
            text += f"  - name: {name}\n    platform: claude-code\n    command: claude\n    workdir: {self.work}\n"
            text += f"    token_env: {NAME}\n" if token else ""
        (self.root / "agents.yaml").write_text(text, encoding="utf-8")


def fake_run(argv, stdin, timeout, cwd, env=None, **kw):
    if "auth" in argv:  # the real CLI: signed in only where the token is
        return (0, SIGNED) if NAME in (env or {}) else (1, NOT_SIGNED)
    return 0, b"2.1.346 (Claude Code)\n"


class GateAgreesTests(Fixture):
    def refused(self, environ):
        with mock.patch.object(agents, "_run_child", fake_run), mock.patch.object(agents.shutil, "which", lambda *a, **k: "/usr/local/bin/claude"), \
                mock.patch.object(agents, "_assert_allowed", lambda argv, **k: argv), mock.patch.object(sys, "platform", "linux"), \
                mock.patch.dict(os.environ, environ, clear=True), mock.patch.object(agents, "scrub_applies", lambda *a, **k: False):
            return agents.gate_login_refused(self.root)

    def test_a_row_without_token_env_is_refused_where_the_probe_with_the_token_passes(self):
        self.plant([("u-guide", False), ("u-tok", True)])
        names, checked = self.refused({MARK: "1", NAME: PLANTED, "PATH": "/usr/bin"})
        self.assertEqual((names, checked), (["u-guide"], 2))

    def test_every_row_with_the_token_passes(self):
        self.plant([("u-guide", True), ("u-tok", True)])
        self.assertEqual(self.refused({MARK: "1", NAME: PLANTED, "PATH": "/usr/bin"}), ([], 2))

    def test_an_unreadable_agents_file_refuses_nothing(self):
        self.assertEqual(self.refused({"PATH": "/usr/bin"}), ([], 0))


class Project:
    id, user, owner = "toy", "umwayi-toy", None

    def __init__(self, home):
        self.home = home
        self.enabled = True


def probe_with(refused):
    def probe(cli):
        return None
    probe.gate_refused = {"claude": refused}
    probe.causes = {}
    return probe


class MarkTests(Fixture):
    def marks(self, refused, names):
        loaded = [types.SimpleNamespace(name=n, platform="claude-code", provider=None) for n in names]
        out = []
        got = container.signin_marks(Project(self.home), {"claude": True}, out.append, load=lambda: loaded, probe=probe_with(refused), now=1000)
        return got, out

    def test_the_probe_says_what_the_gate_says_and_every_agent_is_marked_before_the_first_ask(self):
        got, out = self.marks(["u-guide", "u-guide2"], ["u-guide", "u-guide2"])
        self.assertEqual(got, ["claude"])
        self.assertIn("project toy: Sign-in check: claude not signed in", out)
        self.assertTrue(any(needsyou.LOGIN_LINE in x for x in out))
        self.assertEqual(roleseats.not_ready(str(self.root), now=1001, home=self.home), {"u-guide": "sign_in", "u-guide2": "sign_in"})

    def test_one_refused_row_marks_that_row_only_and_the_cli_stays_signed_in(self):
        got, out = self.marks(["u-guide"], ["u-guide", "u-tok"])
        self.assertEqual(got, [])
        self.assertIn("project toy: Sign-in check: claude signed in", out)
        self.assertEqual(roleseats.not_ready(str(self.root), now=1001, home=self.home), {"u-guide": "sign_in"})

    def test_a_probe_and_gate_that_agree_clear_an_old_mark(self):
        roleseats.mark_not_ready(str(self.root), "u-guide", "sign_in", now=900, home=self.home)
        self.marks([], ["u-guide"])
        self.assertEqual(roleseats.not_ready(str(self.root), now=1001, home=self.home), {})


class GateRefusalTests(Fixture):
    LINES = ["ok: version: 2.1.346 (at least 2.1.295)", "no: login: not signed in. Sign in to Claude Code first"]

    def test_a_refusal_at_the_login_check_marks_the_agent_and_says_one_line_once(self):
        self.plant([("u-guide", False)])
        self.assertTrue(needsyou.login_refused_in(self.LINES))
        self.assertFalse(needsyou.login_refused_in(["no: version: too old"]))
        first = needsyou.note_login_refusal(str(self.root), "u-guide", "claude-code", now=1000)
        self.assertEqual(first, needsyou.LOGIN_LINE)
        self.assertIn("python3 -m deploy.signin_assist", first)
        self.assertEqual(needsyou.note_login_refusal(str(self.root), "u-guide", "claude-code", now=1001), "")  # the second pass says nothing
        self.assertEqual(roleseats.not_ready(str(self.root), now=1002).get("u-guide"), "sign_in")

    def test_another_platform_gets_no_mark_and_no_line(self):
        self.assertEqual(needsyou.note_login_refusal(str(self.root), "u-codex", "codex", now=1000), "")
        self.assertEqual(roleseats.not_ready(str(self.root), now=1001), {})

    def test_the_owner_list_has_one_row_while_the_mark_lives(self):
        self.plant([("u-guide", False)])
        self.assertEqual(needsyou.login_lines(str(self.root), now=1000), [])
        needsyou.note_login_refusal(str(self.root), "u-guide", "claude-code", now=1000)
        self.assertEqual(needsyou.login_lines(str(self.root), now=1001), [needsyou.LOGIN_LINE])

    def test_the_guide_draw_names_the_agent_not_signed_in(self):
        self.plant([("u-guide", False)])
        needsyou.note_login_refusal(str(self.root), "u-guide", "claude-code", now=1000)
        line = roleseats.pool_line(str(self.root), "guide", now=1001)
        self.assertIn("not_signed_in 1", line)
        self.assertIn("u-guide not_signed_in", line)


class StepGateTests(Fixture):
    def test_the_gate_step_marks_the_agent_and_says_the_owner_line_once(self):
        from umwayi import goalrun
        self.plant([("u-guide", False)])
        said = []
        run = types.SimpleNamespace(root=str(self.root), env=types.SimpleNamespace(now=lambda: 1000), say=said.append)
        result = types.SimpleNamespace(lines=GateRefusalTests.LINES)
        goalrun._note_login_refusal(run, "u-guide", result)
        goalrun._note_login_refusal(run, "u-guide", result)
        self.assertEqual(said, [needsyou.LOGIN_LINE])
        self.assertEqual(roleseats.not_ready(str(self.root), now=1001).get("u-guide"), "sign_in")


class SessionBusyTests(unittest.TestCase):
    TEXT = ("Agent u-vibe exited with code 2 (exit 2).\nBudget: run 865e reserved 600 UU, declared 10 UU. Fast failure cut: raw 100 UU\n"
            "Reading API keys from the system keyring\nError: Session is already open: abc")

    def test_session_is_already_open_is_session_busy_and_not_a_limit(self):
        self.assertEqual(verdictwhy.refusal(self.TEXT), {"klass": "refused", "words": "session_busy", "until": None})
        self.assertEqual(verdictwhy.refusal(self.TEXT.replace("Error: Session is already open: abc", ""))["words"], "limit")  # the old reading of the Budget line

    def test_a_busy_session_moves_the_record_to_a_new_generation(self):
        home = tempfile.mkdtemp(prefix="n52s-")
        self.addCleanup(shutil.rmtree, home, True)
        with mock.patch.object(helpersession, "read_record", lambda root, key: {"generation": 2, "count": 5, "project": "p"}), \
                mock.patch.object(helpersession, "_write_record", lambda root, key, rec: rec.update(done=True) or True) as w:
            said = helpersession.repair_corrupt(home, "u-vibe", "vibe", busy=True)
        self.assertEqual(said, helpersession.LINE_BUSY % helpersession.session_name("u-vibe", "vibe"))


class SupplyTests(unittest.TestCase):
    def test_the_short_line_names_the_bedrock_rows_that_could_join(self):
        out = {"u-bedrock-a": "not_in_roster (cli_off)", "u-bedrock-b": "not_in_roster (not_in_pool)", "u-codex": "usage_limit"}
        text = judgesupply._could_join(out)
        self.assertIn("u-bedrock-a (cli_off), u-bedrock-b (not_in_pool)", text)
        self.assertNotIn("u-codex", text)
        self.assertEqual(judgesupply._could_join({"u-codex": "usage_limit"}), "")
        many = {f"u-bedrock-{i}": "not_in_roster (cli_off)" for i in range(9)}
        self.assertIn("and 3 more", judgesupply._could_join(many))


if __name__ == "__main__":
    unittest.main()
