"""G-0398 (Q-1156, Q-1160, Q-1161, Q-1162, Q-1163, Q-1164): the CLI makes the session id and umwayi grabs it, to resume the
session for later work. These tests use temporary folders and fake outputs. No account and no real CLI exist here.

The output shapes below are the real ones from the Mac test of 2026-12-21 (ids replaced by made up ones)."""
from __future__ import annotations

import json
import tempfile
import unittest
import uuid
from pathlib import Path

from deploy import container, shadow
from umwayi import agents, clisession, helpersession, muse, routeplatform

UUID = "0f3a5b7c-1d2e-4f60-8a9b-c0d1e2f30415"
HERMES = "local-" + "ab12" * 16
VIBE = ("Keychain: using the stored key\n[\n  {\n    \"role\": \"assistant\",\n    \"content\": \"ready\"\n  }\n]\n"
        "{\"sessionId\": \"%s\"}\n" % UUID)


class IdReaderTests(unittest.TestCase):
    def test_hermes_prints_its_id_in_a_resume_line(self):
        text = "ready\n\nhermes --resume %s\n" % HERMES
        self.assertEqual(clisession.read_id("hermes", text), HERMES)

    def test_a_hermes_id_is_local_and_64_hex_and_nothing_else(self):
        self.assertTrue(clisession.valid_id(HERMES, "hermes"))
        self.assertFalse(clisession.valid_id("local-" + "zz" * 32, "hermes"))
        self.assertFalse(clisession.valid_id("local-" + "ab" * 8, "hermes"))
        self.assertFalse(clisession.valid_id(HERMES + "; rm", "hermes"))

    def test_vibe_prints_a_pretty_array_after_a_plain_line(self):
        text = ("Keychain: using the stored key\n[\n  {\n    \"role\": \"assistant\",\n    \"content\": \"ready\"\n  },\n"
                "  {\n    \"sessionId\": \"%s\"\n  }\n]\n" % UUID)
        self.assertEqual(clisession.read_id("vibe", text), UUID)

    def test_muse_names_its_session_in_the_event_stream(self):
        done = {"stream": {"kind": "session", "id": UUID}, "payload_type": "run.terminal.completed", "payload": {"text": "ready"}}
        text = json.dumps({"stream": {"kind": "other", "id": "x"}}) + "\n" + json.dumps(done) + "\n"
        self.assertEqual(muse.session_id(text), UUID)
        self.assertIsNone(muse.session_id("ready\n"))
        self.assertIsNone(muse.session_id(json.dumps({"stream": {"kind": "session", "id": "not a uuid; rm"}})))


class ClaudeIdTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / ".claude" / "projects" / "-root"
        self.folder.mkdir(parents=True)

    def plant(self, sid=None):
        sid = sid or str(uuid.uuid4())
        (self.folder / (sid + ".jsonl")).write_text("{}\n")
        return sid

    def test_exactly_one_new_file_names_the_session_the_cli_made(self):
        self.plant()
        before = helpersession.claude_session_names(self.home)
        made = self.plant()
        self.assertEqual(helpersession.new_claude_id(before, self.home), made)

    def test_no_new_file_or_two_new_files_name_nothing(self):
        before = helpersession.claude_session_names(self.home)
        self.assertIsNone(helpersession.new_claude_id(before, self.home))
        self.plant()
        self.plant()
        self.assertIsNone(helpersession.new_claude_id(before, self.home))

    def test_only_names_are_read_never_the_content(self):
        self.plant()
        names = helpersession.claude_session_names(self.home)
        self.assertTrue(all(isinstance(n, str) and len(n) == 36 for n in names))


class FlagTests(unittest.TestCase):
    def test_a_first_start_names_no_id_for_claude_and_muse(self):
        self.assertEqual(helpersession.flags("claude-code", UUID, False), [])
        self.assertEqual(helpersession.flags("muse", UUID, False), [])

    def test_a_resume_names_the_id_the_cli_made(self):
        self.assertEqual(helpersession.flags("claude-code", UUID, True), ["--resume", UUID])
        self.assertEqual(helpersession.flags("muse", UUID, True), ["--session-id", UUID])

    def test_the_two_own_id_platforms(self):
        self.assertEqual(helpersession.OWN_ID_PLATFORMS, ("claude-code", "muse"))


class StartTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def use(self, name, platform):
        return helpersession.use(self.root, name, platform, wait_s=0, environ={})

    def test_a_record_with_no_id_of_the_cli_creates_again(self):
        with self.use("m", "muse") as first:
            first.note_start(cwd="agent")
        with self.use("m", "muse") as second:
            self.assertFalse(second.resume)
            self.assertEqual(second.flags, [])

    def test_a_muse_session_made_in_the_probe_folder_is_not_resumed_by_an_agent_run(self):
        with self.use("m", "muse") as first:
            first.note_start(cli_id=UUID, cwd="probe")
        with self.use("m", "muse") as second:
            self.assertTrue(second.made_elsewhere())
            second.create_here()
            self.assertFalse(second.resume)
            self.assertEqual(second.flags, [])

    def test_a_muse_session_made_in_the_agent_folder_resumes(self):
        with self.use("m", "muse") as first:
            first.note_start(cli_id=UUID, cwd="agent")
        with self.use("m", "muse") as second:
            self.assertFalse(second.made_elsewhere())
            self.assertTrue(second.resume)
            self.assertEqual(second.flags, ["--session-id", UUID])

    def test_the_no_id_line_is_fixed_words(self):
        self.assertEqual(helpersession.LINE_NO_ID % "c", "Session: c printed no id, the next start creates a session again.")


class CodexTests(unittest.TestCase):
    def test_a_codex_reader_resumes_with_the_thread_id_and_no_sandbox_word(self):
        argv = routeplatform.exec_argv("codex", "/x/codex", "P", UUID, True, write=False)
        self.assertEqual(argv, ["/x/codex", "exec", "resume", "-c", 'approval_policy="never"', "--skip-git-repo-check", "--json", UUID, "P"])

    def test_a_codex_builder_always_starts_a_fresh_thread_with_the_write_sandbox(self):
        argv = routeplatform.exec_argv("codex", "/x/codex", "P", UUID, True, write=True)
        self.assertNotIn("resume", argv)
        self.assertEqual(argv[-3:], ["-s", "workspace-write", "P"])

    def test_codex_can_sit_in_the_panel_and_hermes_cannot(self):
        self.assertIn("codex", shadow.JUDGE_RESUME_PLATFORMS)
        self.assertIn("antigravity", shadow.JUDGE_RESUME_PLATFORMS)
        self.assertIn("vibe", shadow.JUDGE_RESUME_PLATFORMS)
        self.assertNotIn("hermes", shadow.JUDGE_RESUME_PLATFORMS)
        for gone in ("amp", "kimi", "gemini"):
            self.assertNotIn(gone, shadow.JUDGE_RESUME_PLATFORMS)


class FreeRuleTests(unittest.TestCase):
    def test_amp_kimi_and_gemini_are_declared_and_refused_with_their_reason(self):
        for cli, why in (("amp", "needs paid credits"), ("kimi", "no read only turn"), ("gemini", "client retired for individuals")):
            self.assertIn(cli, routeplatform.declared())
            self.assertEqual(routeplatform.status(cli), "refused")
            self.assertFalse(routeplatform.is_startable(cli))
            self.assertEqual(routeplatform.refusal_word(cli), "not usable on the free rule (%s)" % why)
            self.assertIn("Nothing was started.", routeplatform.refusal(cli))
            with self.assertRaises(ValueError):
                routeplatform.exec_argv(cli, "/x/" + cli, "P", write=True)

    def test_the_trial_table_is_three(self):
        self.assertEqual(routeplatform.TRIAL, ("cursor", "grok", "hermes", "bedrock", "bedrock-aider"))  # G-0548: Bedrock joined; G-0557: the Aider route


class AnthropicStripTests(unittest.TestCase):
    """Q-1162: an invalid ANTHROPIC_API_KEY (or any API, gateway or cloud switch) in the environment overrides the Claude login.
    Every Claude start path drops them, even when the value is not a real key."""

    NAMES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX",
             "CLAUDE_CODE_USE_FOUNDRY")

    def environ(self):
        env = {name: "not-a-real-value" for name in self.NAMES}
        env.update({"PATH": "/bin", "HOME": "/home/x", "CLAUDE_CODE_OAUTH_TOKEN": "subscription"})
        return env

    def test_the_gate_and_run_environment_has_none_of_them(self):
        got = agents.claude_env(self.environ())
        for name in self.NAMES:
            self.assertNotIn(name, got)
        self.assertEqual(got["PATH"], "/bin")

    def test_the_probe_environment_has_none_of_them_and_only_the_one_token_name(self):
        got = container.platform_env("claude", "/home/x", "/tmp/x", self.environ())
        for name in self.NAMES:
            self.assertNotIn(name, got)
        self.assertEqual(got["CLAUDE_CODE_OAUTH_TOKEN"], "subscription")

    def test_the_probe_environment_of_another_cli_has_no_token_either(self):
        got = container.platform_env("muse", "/home/x", "/tmp/x", self.environ())
        for name in self.NAMES + ("CLAUDE_CODE_OAUTH_TOKEN",):
            self.assertNotIn(name, got)


if __name__ == "__main__":
    unittest.main()
