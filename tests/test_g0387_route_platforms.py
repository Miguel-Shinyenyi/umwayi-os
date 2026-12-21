"""G-0387 (the owner, 2026-12-21): a route CLI is an agent platform, like OpenCode and Muse. Stage 1: copilot is built, every other CLI of
the route table is declared and refused with a fixed word, auggie and qwen (no session shape) with `not built yet (no session shape)`.

Fakes only: no real CLI is started and no model is called, except one tiny shell script named `copilot` on a private PATH for the checks."""
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from umwayi import agents, clisession, helpersession, panel, routeplatform, routetable

UUID1 = "0f8fad5b-d9cb-469f-a165-70867728950e"


def setUpModule():  # G-0390 (Q-1146): per agent is the default; these tests describe the shared design, so they run with shared_sessions on
    import os as _os
    from unittest import mock as _mock
    patcher = _mock.patch.dict(_os.environ, {"UMWAYI_SHARED_SESSIONS": "1"})
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def _jsonl(*items):
    return "\n".join(json.dumps(i) for i in items) + "\n"


def copilot_output(session=UUID1, reply="ok", echo=""):
    return _jsonl({"type": "session.start", "data": {"sessionId": session}},
                  {"type": "user.message", "data": {"content": echo}},
                  {"type": "assistant.message", "data": {"content": reply}})


class TableTests(unittest.TestCase):
    def test_every_declared_cli_is_a_platform_and_ollama_is_not(self):
        for name in routeplatform.declared():
            self.assertIn(name, agents.PLATFORMS)
            self.assertEqual(agents.PLATFORMS[name].commands, (routetable.get(name).command,))
            self.assertEqual(agents.PLATFORMS[name].transports, ("cli",))
        self.assertNotIn("ollama", routeplatform.declared())
        self.assertNotIn("ollama-modal", routeplatform.declared())

    def test_five_are_built_and_auggie_and_qwen_have_no_shape(self):  # G-0388: codex, droid, vibe and antigravity passed their smoke too
        self.assertEqual(routeplatform.BUILT, ("copilot", "codex", "droid", "vibe", "antigravity"))
        for name in routeplatform.declared():
            self.assertEqual(routeplatform.has_shape(name), name not in ("auggie", "qwen"), name)
        self.assertEqual(routeplatform.refusal_word("auggie"), "not built yet (no session shape)")
        self.assertEqual(routeplatform.refusal_word("qwen"), "not built yet (no session shape)")
        # G-0398 (Q-1163): amp, kimi and gemini cannot run on the free rule: declared, refused with their own fixed words
        self.assertEqual(routeplatform.refusal_word("gemini"), "not usable on the free rule (client retired for individuals)")
        self.assertEqual(routeplatform.refusal_word("amp"), "not usable on the free rule (needs paid credits)")
        self.assertEqual(routeplatform.refusal_word("kimi"), "not usable on the free rule (no read only turn)")
        self.assertIn("no session shape", routeplatform.refusal("qwen"))
        self.assertNotIn("no session shape", routeplatform.refusal("gemini"))

    def test_antigravity_uses_the_agy_shape(self):
        self.assertTrue(routeplatform.has_shape("antigravity"))

    def test_the_four_old_platforms_stay(self):
        for name in ("claude-code", "kiro", "opencode", "muse"):
            self.assertIn(name, agents.PLATFORMS)


class RowTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.work = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.work, ignore_errors=True))

    def parse(self, rows):
        text = "agents:\n" + "".join(f"  - name: {n}\n    platform: {p}\n    command: {c}\n    workdir: {self.work}\n{extra}"
                                     for n, p, c, extra in rows)
        return agents.check_text(text, agents._root(self.root))

    def test_a_copilot_row_and_a_writes_row_validate(self):
        got, problems = self.parse([("u-copilot", "copilot", "copilot", ""), ("u-copilot-build", "copilot", "copilot", "    writes: true\n")])
        self.assertEqual(problems, [])
        self.assertFalse(got[0].writes)
        self.assertTrue(got[1].writes)

    def test_a_key_of_another_platform_is_refused_for_copilot(self):
        for extra in ("    provider: x\n", "    max_turns: 3\n", "    model: m\n"):
            _, problems = self.parse([("u-copilot", "copilot", "copilot", extra)])
            self.assertTrue(problems, extra)

    def test_writes_stays_refused_for_claude_code(self):
        _, problems = self.parse([("c", "claude-code", "claude", "    writes: true\n")])
        self.assertTrue(problems)

    def test_the_command_must_be_the_route_program(self):
        _, problems = self.parse([("u-copilot", "copilot", "codex", "")])
        self.assertTrue(problems)

    def test_a_cli_with_no_shape_has_a_row_but_cannot_start_and_a_trial_one_can(self):
        got, problems = self.parse([("x", "grok", "grok", ""), ("y", "auggie", "auggie", "")])
        self.assertEqual(problems, [])
        argv = agents.build_argv(got[0], agents.RUN, "/x/grok", Path(self.root), "python3", prompt="hello")[0]  # G-0391: trial starts
        self.assertEqual(argv[-1], "hello")
        with self.assertRaises(agents.UsageError) as e2:
            agents.build_argv(got[1], agents.RUN, "/x/auggie", Path(self.root), "python3", prompt="hello")
        self.assertIn("no session shape", str(e2.exception))


class ArgvTests(unittest.TestCase):
    def test_a_reader_gets_the_deny_words_and_the_prompt_last(self):
        argv = routeplatform.exec_argv("copilot", "/x/copilot", "PROMPT")
        self.assertEqual(argv[0], "/x/copilot")
        self.assertEqual(argv[-2:], ["-p", "PROMPT"])
        for word in ("--deny-tool=write", "--deny-tool=shell", "--no-ask-user", "--no-auto-update", "--no-color"):
            self.assertIn(word, argv)
        self.assertNotIn("--allow-tool=write", argv)
        self.assertNotIn("--resume", argv)
        self.assertEqual(argv[argv.index("--output-format") + 1], "json")

    def test_a_builder_gets_the_write_words_and_never_the_allow_all_words(self):
        argv = routeplatform.exec_argv("copilot", "/x/copilot", "PROMPT", write=True)
        self.assertIn("--allow-tool=write", argv)
        self.assertIn("--allow-tool=shell", argv)
        self.assertIn("--deny-tool=shell(git push)", argv)
        self.assertNotIn("--deny-tool=write", argv)
        for word in argv:
            self.assertNotIn(word, ("--yolo", "--allow-all", "--allow-all-tools", "--allow-all-paths"))

    def test_resume_adds_the_id_only_when_it_is_a_whole_uuid(self):
        argv = routeplatform.exec_argv("copilot", "/x/copilot", "P", UUID1, True)
        self.assertEqual(argv[argv.index("--resume") + 1], UUID1)
        self.assertNotIn("--resume", routeplatform.exec_argv("copilot", "/x/copilot", "P", UUID1, False))
        self.assertNotIn("--resume", routeplatform.exec_argv("copilot", "/x/copilot", "P", "not-an-id", True))
        self.assertNotIn("--resume", routeplatform.exec_argv("copilot", "/x/copilot", "P", None, True))

    def test_an_unbuilt_cli_raises(self):
        with self.assertRaises(ValueError):
            routeplatform.exec_argv("auggie", "/x/auggie", "P")  # G-0391: gemini is TRIAL and starts; auggie has no session shape

    def test_build_argv_uses_the_session_record_id_to_resume(self):
        agent = agents.Agent("u-copilot", "copilot", "copilot", "cli", "/tmp")
        resumed = mock.Mock(resume=True, record={"cli_id": UUID1})
        argv, stdin = agents.build_argv(agent, agents.RUN, "/x/copilot", Path("/tmp"), "python3", prompt="Hi", session=resumed)
        self.assertIsNone(stdin)
        self.assertIn("--resume", argv)
        self.assertEqual(argv[argv.index("--resume") + 1], UUID1)
        self.assertEqual(argv[-1], "Hi")
        fresh = mock.Mock(resume=False, record=None)
        argv2, _ = agents.build_argv(agent, agents.RUN, "/x/copilot", Path("/tmp"), "python3", prompt="Hi", session=fresh)
        self.assertNotIn("--resume", argv2)
        argv3, _ = agents.build_argv(agent, agents.RUN, "/x/copilot", Path("/tmp"), "python3", prompt="Hi")
        self.assertNotIn("--resume", argv3)

    def test_writes_only_with_the_row_flag(self):
        reader = agents.Agent("u-copilot", "copilot", "copilot", "cli", "/tmp")
        builder = agents.Agent("u-copilot-build", "copilot", "copilot", "cli", "/tmp", writes=True)
        a, _ = agents.build_argv(reader, agents.RUN, "/x/copilot", Path("/tmp"), "python3", prompt="P")
        b, _ = agents.build_argv(builder, agents.RUN, "/x/copilot", Path("/tmp"), "python3", prompt="P")
        self.assertIn("--deny-tool=write", a)
        self.assertIn("--allow-tool=write", b)

    def test_no_chat_login_model_or_effort(self):
        agent = agents.Agent("u-copilot", "copilot", "copilot", "cli", "/tmp")
        for mode, kw in ((agents.CHAT, {}), (agents.LOGIN, {}), (agents.RUN, {"model": "m"}), (agents.RUN, {"effort": "low"})):
            with self.assertRaises(agents.UsageError):
                agents.build_argv(agent, mode, "/x/copilot", Path("/tmp"), "python3", prompt="P", **kw)


class ReplyTests(unittest.TestCase):
    def test_the_reply_and_the_id_are_read_and_the_echo_never_counts(self):
        nonce = "0123456789abcdef"
        echo = f'End with exactly one line: {panel.TAG} {nonce} {{"verdict": "accept" or "reject"}}'
        verdict = f'{panel.TAG} {nonce} {{"verdict": "accept", "codes": ["ok"], "line": "fine"}}'
        out = copilot_output(reply="Looks right.\n" + verdict, echo=echo)
        self.assertEqual(routeplatform.session_id("copilot", out), UUID1)
        reply = routeplatform.reply_text("copilot", out)
        self.assertNotIn("End with exactly one line", reply)
        got = panel.parse_verdict(reply, nonce)
        self.assertIsInstance(got, panel.Verdict)
        self.assertEqual(got.verdict, "accept")

    def test_the_raw_json_with_the_echo_is_not_a_verdict_but_the_reply_is(self):
        nonce = "fedcba9876543210"
        echo = f'End with exactly one line: {panel.TAG} {nonce} {{"verdict": "accept"}}'
        out = copilot_output(reply="no verdict line here", echo=echo)
        self.assertNotIsInstance(panel.parse_verdict(routeplatform.reply_text("copilot", out), nonce), panel.Verdict)

    def test_no_reply_field_gives_none_and_a_bad_id_is_dropped(self):
        self.assertIsNone(routeplatform.reply_text("copilot", "plain text"))
        self.assertIsNone(routeplatform.reply_text("copilot", None))
        self.assertIsNone(routeplatform.session_id("copilot", copilot_output(session="not-an-id")))

    def test_a_limit_pattern_is_a_yes_or_no(self):
        self.assertTrue(routeplatform.limit_hit("copilot", "Error: premium request quota reached"))
        self.assertTrue(routeplatform.limit_hit("copilot", "429 Too Many Requests"))
        self.assertFalse(routeplatform.limit_hit("copilot", "all fine"))
        self.assertFalse(routeplatform.limit_hit("nope", "quota"))
        self.assertFalse(routeplatform.limit_hit("copilot", None))


class FinishTests(unittest.TestCase):
    def run_of(self, output, platform="copilot"):
        run = agents._Run.__new__(agents._Run)
        run.mode = agents.RUN
        run.agent = agents.Agent("u-copilot", platform, platform, "cli", "/tmp")
        run.muse_output = bytearray(output.encode("utf-8"))
        return run

    def test_finish_writes_the_reply_alone_and_keeps_the_id(self):
        run = self.run_of(copilot_output(reply="the reply", echo="SECRET-ECHO"))
        buf = io.StringIO()
        with redirect_stdout(buf):
            run._route_finish()
        self.assertEqual(buf.getvalue(), "the reply\n")
        self.assertEqual(run.route_id, UUID1)
        self.assertFalse(run.route_limit)

    def test_finish_says_a_limit_and_writes_nothing_without_a_reply(self):
        run = self.run_of("Error: premium request quota reached\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            run._route_finish()
        self.assertEqual(buf.getvalue(), "")
        self.assertTrue(run.route_limit)
        self.assertIsNone(run.route_id)

    def test_a_muse_run_is_not_a_route_run(self):
        run = self.run_of("{}", platform="muse")
        run._route_finish()
        self.assertIsNone(run.route_id)


class EnvTests(unittest.TestCase):
    def test_route_env_drops_other_services_credentials_and_keeps_the_rest(self):
        env = {"PATH": "/bin", "HOME": "/h", "GH_TOKEN": "x", "GITHUB_TOKEN": "x", "SSH_AUTH_SOCK": "/s", "KIRO_API_KEY": "x",
               "ANTHROPIC_API_KEY": "x", "OPENAI_API_KEY": "x"}
        got = agents.route_env(env)
        self.assertEqual(sorted(got), ["HOME", "PATH"])


class ChecksTests(unittest.TestCase):
    def setUp(self):
        self.bin = Path(tempfile.mkdtemp())
        self.work = tempfile.mkdtemp()
        self.root = tempfile.mkdtemp()
        for p in (self.bin, Path(self.work), Path(self.root)):
            self.addCleanup(lambda p=p: __import__("shutil").rmtree(p, ignore_errors=True))

    def fake(self, name, text):
        p = self.bin / name
        p.write_text(f"#!{sys.executable}\n{text}\n", encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)

    def gate(self, platform, command):
        agent = agents.Agent("u-x", platform, command, "cli", self.work)
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            return agents.gate_checks(agent, self.root, mode=agents.RUN)

    def test_copilot_checks_pass_and_say_cooperative(self):
        self.fake("copilot", "print('GitHub Copilot CLI 1.0.128.')")
        gate = self.gate("copilot", "copilot")
        names = [(c.name, c.ok) for c in gate.checks]
        self.assertEqual(names, [("built", True), ("command", True), ("version", True), ("sign in", True), ("enforcement", True)])
        self.assertIn("cooperative", gate.checks[-1].detail)
        self.assertTrue(gate.gated)

    def test_an_unbuilt_cli_fails_the_built_check_with_the_fixed_word(self):
        gate = self.gate("grok", "grok")  # G-0391: a trial CLI passes the first check with its own words
        self.assertEqual((gate.checks[0].name, gate.checks[0].ok), ("built", True))
        self.assertIn("trial", gate.checks[0].detail)
        gate = self.gate("auggie", "auggie")
        self.assertFalse(gate.gated)
        self.assertEqual(gate.checks[0].detail, "not built yet (no session shape)")

    def test_a_missing_program_is_refused(self):
        gate = self.gate("copilot", "copilot")
        self.assertFalse(gate.gated)
        self.assertEqual(gate.checks[1].name, "command")


class SharedSessionTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        patcher = mock.patch.dict(os.environ, {}, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("UMWAYI_SESSIONS", None)

    def test_two_agent_names_of_copilot_share_one_record_name(self):
        self.assertEqual(helpersession.session_name("u-copilot", "copilot"), "shared-copilot")
        self.assertEqual(helpersession.session_name("u-copilot-build", "copilot"), "shared-copilot")
        self.assertIn("copilot", helpersession.SHARED_PLATFORMS)

    def test_the_second_agent_resumes_the_id_the_first_one_kept(self):
        with helpersession.use(self.root, "u-copilot", "copilot", wait_s=0) as first:
            self.assertFalse(first.resume)
            self.assertEqual(first.key, "shared-copilot")
            self.assertTrue(first.note_start(cli_id=UUID1))
        with helpersession.use(self.root, "u-copilot-build", "copilot", wait_s=0) as second:
            self.assertTrue(second.resume)
            self.assertEqual(second.key, "shared-copilot")
            self.assertEqual(second.record["cli_id"], UUID1)

    def test_a_busy_turn_waits_and_is_never_a_second_session(self):
        with helpersession.use(self.root, "u-copilot", "copilot", wait_s=0) as first:
            self.assertFalse(first.busy)
            with helpersession.use(self.root, "u-copilot-build", "copilot", wait_s=0) as second:
                self.assertTrue(second.busy)
                self.assertFalse(second.note_start(cli_id=UUID1))

    def test_the_role_line_names_the_agent_and_the_duty_in_every_turn(self):
        line = helpersession.role_line("u-copilot-build", "copilot")
        self.assertTrue(line.startswith("Role: u-copilot-build\n"))
        self.assertIn(helpersession.SCRIBE_LINE, line)

    def test_a_read_only_and_a_writes_turn_differ_in_flags_not_in_session(self):
        reader = agents.Agent("u-copilot", "copilot", "copilot", "cli", "/tmp")
        builder = agents.Agent("u-copilot-build", "copilot", "copilot", "cli", "/tmp", writes=True)
        sess = mock.Mock(resume=True, record={"cli_id": UUID1})
        a, _ = agents.build_argv(reader, agents.RUN, "/x/copilot", Path("/tmp"), "python3", prompt="P", session=sess)
        b, _ = agents.build_argv(builder, agents.RUN, "/x/copilot", Path("/tmp"), "python3", prompt="P", session=sess)
        self.assertEqual(a[a.index("--resume") + 1], b[b.index("--resume") + 1])
        self.assertNotEqual(a, b)


class OwnModelTests(unittest.TestCase):
    def test_a_built_route_platform_takes_no_model_or_effort_through_goal_approve(self):
        from umwayi import goal
        self.assertIn("copilot", goal.OWN_MODEL)


if __name__ == "__main__":
    unittest.main()
