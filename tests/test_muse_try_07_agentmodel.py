"""Muse try 7, the model field (2026-12-16): a Muse or Claude Code agent may name its model in agents.yaml.

A Muse default vanished and every Muse start failed, so the owner's file now chooses the model: `model` is allowed
for platform muse (one token, no slash) and for platform claude-code (the `agent run --model` shape), refused for the
rest. A Muse run passes it as `--model` before the prompt; a Claude Code run passes it the way `--model` does, and an
explicit `--model` wins. A Muse run that fails saying the model does not exist or the account lacks access is reported
with the fixed `model_gone` line. OpenCode keeps its provider/model-id form. Standard library and umwayi only, plus
the layer 10 case for the live runs.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.agents.support import AgentCase  # noqa: E402
from umwayi import agents, muse  # noqa: E402
from umwayi.agents import Agent  # noqa: E402
from umwayi.errors import UsageError  # noqa: E402

MUSE_MODEL = "muse-spark-1.3"
MUSE_MSG = "model must be 1 to 80 letters, digits, '.', '-' or '_' and must not start with '-'"
CLAUDE_MSG = "model must be 1 to 64 characters from letters, digits and . _ : / - and must not start with '-'"


def root_with_work():
    """(root, workdir): two folders side by side, for the pure validator tests."""
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-agentmodel-")
    base = Path(tmp.name)
    (base / "root").mkdir()
    (base / "work").mkdir()
    return tmp, base / "root", base / "work"


def check(text, root, work):
    return agents.check_text("agents:\n" + text.replace("{w}", str(work)), root)


MUSE_AGENT = "  - name: m\n    platform: muse\n    command: muse\n    workdir: {w}\n    max_turns: 7\n"
CLAUDE_AGENT = ("  - name: c\n    platform: claude-code\n    command: claude\n    workdir: {w}\n    max_turns: 20\n")


class MuseValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_a_muse_model_is_accepted_and_recorded(self):
        found, problems = check(MUSE_AGENT + f"    model: {MUSE_MODEL}\n", self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].model, MUSE_MODEL)

    def test_a_muse_model_of_80_characters_is_allowed(self):
        found, problems = check(MUSE_AGENT + "    model: " + "m" * 80 + "\n", self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].model, "m" * 80)

    def test_a_missing_model_means_none_and_no_problem(self):
        found, problems = check(MUSE_AGENT, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIsNone(found[0].model)

    def test_bad_muse_models_are_refused_with_the_field_message(self):
        for bad in ('"a b"', "a/b", "''", "--x", "x" * 81, "5", "[m]", "true", "a:b", "m,x"):
            with self.subTest(model=bad):
                found, problems = check(MUSE_AGENT + f"    model: {bad}\n", self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(len(problems), 1, problems)
                self.assertEqual(problems[0].render(), f"line 7: agent 1: {MUSE_MSG}")
                self.assertNotIn("a b", problems[0].render())

    def test_provider_is_still_only_for_opencode(self):
        found, problems = check(MUSE_AGENT + "    provider: ollama\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(), "line 7: agent 1: provider is only for platform opencode")


class ClaudeValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_a_claude_model_is_accepted_and_recorded(self):
        for good in ("claude-sonnet-5", "org/x:y-z_1.2", "m" * 64):
            with self.subTest(model=good):
                found, problems = check(CLAUDE_AGENT + f"    model: {good}\n", self.root, self.work)
                self.assertEqual(problems, [])
                self.assertEqual(found[0].model, good)

    def test_a_missing_model_means_none_and_no_problem(self):
        found, problems = check(CLAUDE_AGENT, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIsNone(found[0].model)

    def test_bad_claude_models_are_refused_with_the_field_message(self):
        for bad in ('"a b"', "-x", "x" * 65, "''", "bypassPermissions", "5", "[m]"):
            with self.subTest(model=bad):
                found, problems = check(CLAUDE_AGENT + f"    model: {bad}\n", self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(len(problems), 1, problems)
                self.assertEqual(problems[0].render(), f"line 7: agent 1: {CLAUDE_MSG}")

    def test_provider_is_still_only_for_opencode(self):
        found, problems = check(CLAUDE_AGENT + "    provider: ollama\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(), "line 7: agent 1: provider is only for platform opencode")


class OtherPlatformsTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_a_model_for_kiro_is_refused(self):
        text = "  - name: k\n    platform: kiro\n    command: kiro-cli\n    workdir: {w}\n    model: ollama/x\n"
        found, problems = check(text, self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(),
                         "line 6: agent 1: model is only for platform opencode, muse or claude-code")

    def test_opencode_keeps_its_provider_model_id_form(self):
        base = "  - name: o\n    platform: opencode\n    command: opencode\n    workdir: {w}\n"
        found, problems = check(base + "    provider: ollama\n    model: ollama/qwen3-coder\n", self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual((found[0].provider, found[0].model), ("ollama", "ollama/qwen3-coder"))
        found, problems = check(base + "    provider: ollama\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertIn("needs model", problems[0].render())
        found, problems = check(base + "    provider: ollama\n    model: ollama\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertIn("model must be provider/model-id", problems[0].render())

    def test_an_opencode_run_still_starts_plain_acp(self):
        a = Agent(name="o", platform="opencode", command="opencode", transport="acp", workdir="/w",
                  provider="ollama", model="ollama/qwen3-coder")
        argv, stdin = agents.build_argv(a, agents.RUN, "/bin/opencode", REPO, sys.executable, prompt="Hi")
        self.assertEqual(argv, ["/bin/opencode", "acp"])
        self.assertIsNone(stdin)


class ExecArgvTests(unittest.TestCase):
    def test_a_model_is_added_before_the_prompt_which_stays_last(self):
        self.assertEqual(muse.exec_argv(7, "hello there", "/usr/bin/muse", model=MUSE_MODEL),
                         ["/usr/bin/muse", "exec", "--max-model-steps", "7", "--contributor-mode", "off", "--json",
                          "--disable-shell", "--disable-write", "--disable-web-tools",
                          "--model", MUSE_MODEL, "hello there"])

    def test_a_writing_run_keeps_its_flags_and_gains_the_model(self):
        self.assertEqual(muse.exec_argv(7, "hi", "muse", write=True, model=MUSE_MODEL),
                         ["muse", "exec", "--max-model-steps", "7", "--contributor-mode", "off", "--json",
                          "--trust-workspace", "--disable-web-tools", "--model", MUSE_MODEL, "hi"])

    def test_without_a_model_the_list_is_byte_for_byte_todays(self):
        self.assertEqual(muse.exec_argv(7, "hello there", "/usr/bin/muse"),
                         ["/usr/bin/muse", "exec", "--max-model-steps", "7", "--contributor-mode", "off", "--json",
                          "--disable-shell", "--disable-write", "--disable-web-tools", "hello there"])
        self.assertEqual(muse.exec_argv(7, "hello there", "/usr/bin/muse", model=None),
                         muse.exec_argv(7, "hello there", "/usr/bin/muse"))

    def test_bad_models_are_value_errors(self):
        for bad in ("a b", "a/b", "", "--x", "m" * 81, 5, ["m"]):
            with self.subTest(model=bad):
                with self.assertRaises(ValueError):
                    muse.exec_argv(7, "hi", "muse", model=bad)


class CheckModelTests(unittest.TestCase):
    def test_good_words_pass(self):
        for good in (MUSE_MODEL, "a", "A_1.-x", "m" * 80):
            self.assertEqual(muse.check_model(good), good)

    def test_bad_words_are_value_errors_without_the_value(self):
        for bad in ("a b", "a/b", "", "--x", "m" * 81, "a:b", 5, None, ["m"]):
            with self.subTest(model=bad):
                with self.assertRaises(ValueError) as cm:
                    muse.check_model(bad)
                self.assertIn("1 to 80", str(cm.exception))

    def test_the_gone_name_is_read_strictly(self):
        self.assertEqual(muse.model_gone_name("Error: model muse-spark-1.3-contributor does not exist or you lack access"),
                         "muse-spark-1.3-contributor")
        self.assertEqual(muse.model_gone_name("Model 'm-1.0' does not exist or you lack access"), "m-1.0")
        self.assertEqual(muse.model_gone_name('model "m_2" does not exist or you lack access'), "m_2")
        for other in ("does not exist or you lack access", "model a/b does not exist or you lack access",
                      "nothing here", "", None, 5):
            with self.subTest(output=other):
                self.assertIsNone(muse.model_gone_name(other))


def muse_agent(**kw):
    args = dict(name="m", platform="muse", command="muse", transport="cli", workdir="/w", max_turns=7)
    args.update(kw)
    return Agent(**args)


def claude_agent(**kw):
    args = dict(name="c", platform="claude-code", command="claude", transport="cli", workdir="/w", max_turns=20)
    args.update(kw)
    return Agent(**args)


class BuildArgvTests(unittest.TestCase):
    def run_argv(self, agent, **kw):
        argv, stdin = agents.build_argv(agent, agents.RUN, "/bin/p", REPO, sys.executable, prompt="Hi",
                                       src=REPO, **kw)
        self.assertIsNone(stdin)
        return argv

    def test_a_muse_file_model_is_passed_before_the_prompt(self):
        argv = self.run_argv(muse_agent(model=MUSE_MODEL))
        self.assertEqual(argv[-3:], ["--model", MUSE_MODEL, "Hi"])
        self.assertEqual(argv[:6], ["/bin/p", "exec", "--max-model-steps", "7", "--contributor-mode", "off"])

    def test_a_muse_run_without_a_model_adds_no_word(self):
        self.assertNotIn("--model", self.run_argv(muse_agent()))

    def test_an_explicit_model_for_a_muse_run_is_refused_as_before(self):
        with self.assertRaises(UsageError) as cm:
            self.run_argv(muse_agent(), model="cli-m")
        self.assertEqual(str(cm.exception),
                         "agent: Muse takes no login or model option here. Nothing was started.")
        with self.assertRaises(UsageError):
            self.run_argv(muse_agent(model=MUSE_MODEL), model="cli-m")

    def test_an_explicit_effort_for_a_muse_run_is_passed_as_reasoning_effort(self):
        argv = self.run_argv(muse_agent(), effort="high")
        self.assertEqual(argv[-3:], ["--reasoning-effort", "high", "Hi"])
        argv = self.run_argv(muse_agent(effort="low"), effort="max")
        self.assertEqual(argv[-3:], ["--reasoning-effort", "max", "Hi"])

    def test_a_bad_file_model_for_muse_is_a_usage_error_not_a_list(self):
        with self.assertRaises(UsageError):
            self.run_argv(muse_agent(model="a b"))

    def test_a_claude_file_model_is_passed_like_run_model(self):
        argv = self.run_argv(claude_agent(model="file-m"))
        self.assertEqual(argv[-3:], ["--model", "file-m", "Hi"])
        self.assertIn("--max-turns", argv)

    def test_an_explicit_model_wins_over_the_claude_file_model(self):
        argv = self.run_argv(claude_agent(model="file-m"), model="cli-m")
        self.assertEqual(argv[-3:], ["--model", "cli-m", "Hi"])

    def test_a_claude_run_without_any_model_adds_no_word(self):
        self.assertNotIn("--model", self.run_argv(claude_agent()))

    def test_a_loaded_claude_agent_passes_its_file_model(self):
        tmp, root, work = root_with_work()
        self.addCleanup(tmp.cleanup)
        found, problems = check(CLAUDE_AGENT + "    model: file-m\n", root, work)
        self.assertEqual(problems, [])
        self.assertEqual(self.run_argv(found[0])[-3:], ["--model", "file-m", "Hi"])

    def test_a_claude_chat_with_a_file_model_is_unchanged(self):
        argv, stdin = agents.build_argv(claude_agent(model="file-m"), agents.CHAT, "/bin/p", REPO,
                                       sys.executable, src=REPO)
        self.assertNotIn("--model", argv)
        self.assertIsNone(stdin)

    def test_the_allow_list_accepts_a_long_muse_word_and_refuses_the_rest(self):
        self.assertEqual(agents._assert_allowed(["p", "--model", "m" * 80], platform="muse"),
                         ["p", "--model", "m" * 80])
        self.assertEqual(agents._assert_allowed(["p", "--model", MUSE_MODEL], platform="muse"),
                         ["p", "--model", MUSE_MODEL])
        for argv in (["p", "--model", "a b"], ["p", "--model", "-x"], ["p", "--model", "m" * 81],
                     ["p", "--model"], ["p", "--effort", "extreme"]):
            with self.subTest(argv=argv):
                with self.assertRaises(RuntimeError):
                    agents._assert_allowed(argv, platform="muse")
        with self.assertRaises(RuntimeError):
            agents._assert_allowed(["p", "--model", "m" * 80])


class AssertAllowedPlatformTests(unittest.TestCase):
    def test_non_muse_platforms_refuse_a_leading_dash_an_overlong_word_and_a_bad_slash(self):
        for platform in ("claude-code", "opencode", "kiro"):
            with self.subTest(platform=platform):
                for bad in ("-x", "m" * 65, "ollama/a b"):
                    with self.subTest(model=bad):
                        with self.assertRaises(RuntimeError):
                            agents._assert_allowed(["p", "--model", bad], platform=platform)

    def test_non_muse_platforms_still_accept_a_valid_slashed_word(self):
        for platform in ("claude-code", "opencode", "kiro"):
            with self.subTest(platform=platform):
                self.assertEqual(agents._assert_allowed(["p", "--model", "ollama/qwen3-coder"],
                                                        platform=platform),
                                 ["p", "--model", "ollama/qwen3-coder"])

    def test_muse_accepts_a_valid_muse_word(self):
        self.assertEqual(agents._assert_allowed(["p", "--model", MUSE_MODEL], platform="muse"),
                         ["p", "--model", MUSE_MODEL])


FAKE = """#!{py}
import json, os, sys
a = sys.argv[1:]
if a == ['--version']:
    print('muse 0.3.1')
    sys.exit(0)
log = os.environ.get('FAKE_MUSE_LOG')
if log:
    with open(log, 'a') as f:
        f.write(json.dumps({{'argv': a}}) + '\\n')
says = os.environ.get('FAKE_MUSE_SAYS')
if says:
    print(says)
print(json.dumps({{'type': 'message', 'text': 'ok'}}))
code = 0
for word in a[-1].split():
    if word.startswith('exit='):
        code = int(word[5:])
sys.exit(code)
"""

GRANDCHILD_FAKE = """#!{py}
import json, os, subprocess, sys
a = sys.argv[1:]
if a == ['--version']:
    print('muse 0.3.1')
    sys.exit(0)
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(13)"],
                 stdin=subprocess.DEVNULL, stdout=sys.stdout,
                 stderr=subprocess.DEVNULL, close_fds=True)
log = os.environ.get('FAKE_MUSE_LOG')
if log:
    with open(log, 'a') as f:
        f.write(json.dumps({{'argv': a}}) + '\\n')
print(os.environ.get('FAKE_MUSE_SAYS', ''))
print(json.dumps({{'type': 'message', 'text': 'ok'}}))
sys.stdout.flush()
code = 0
for word in a[-1].split():
    if word.startswith('exit='):
        code = int(word[5:])
sys.exit(code)
"""

NUMBERED_FAKE = """#!{py}
import os, sys
a = sys.argv[1:]
if a == ['--version']:
    print('muse 0.3.1')
    sys.exit(0)
for n in range(1, 201):
    print('line-%03d' % n)
sys.stdout.flush()
code = 0
for word in a[-1].split():
    if word.startswith('exit='):
        code = int(word[5:])
sys.exit(code)
"""

RULE = "rules:\n  - id: muse-start\n    title: the Muse agent may start\n    text: Allowed.\n    verdict: yes\n    matchers:\n      type: agent_run\n      agent: [m]\n"

GONE = "model muse-spark-1.3-contributor does not exist or you lack access"

LINE = ("refused: model_gone. The model {name} is not available to this account. Nothing was spent beyond the "
        "failed start. Pick another in agents.yaml or in Muse.")


class ModelGoneCase(AgentCase):
    def setUp(self):
        super().setUp()
        p = self.bin / "muse"
        p.write_text(FAKE.format(py=sys.executable), encoding="utf-8")
        p.chmod(0o755)
        self.write_rules(RULE)
        (self.root / "units.yaml").write_text(
            "version: 1\npublic: true\nlimits:\n  per_day: 1000000\n  per_agent_per_day: 1000000\n"
            "  per_platform_per_day: 1000000\nproviders:\n  muse:\n    cost_kind: free_credits\n    limit:\n"
            "      credits_uu: 10000\n    acceptance:\n      accepted_free: true\n      date: 2026-11-23\n"
            "      amount_uu: 10000\n      source: owner\n", encoding="utf-8")
        import datetime
        today = datetime.date.today().isoformat()
        (self.root / "credits.yaml").write_text(
            f"version: 1\ncredits:\n  muse:\n    left_uu: 9000\n    read: {today}\n", encoding="utf-8")
        self.log = self.tmp / "muse-calls.jsonl"

    def write_muse_agents(self, model=None):
        text = ("agents:\n  - name: m\n    platform: muse\n    command: muse\n    workdir: {work}\n"
                "    max_turns: 7\n")
        if model is not None:
            text += f"    model: {model}\n"
        self.write_agents(text)

    def run_muse(self, prompt, says=None):
        extra = {"FAKE_MUSE_LOG": str(self.log)}
        if says is not None:
            extra["FAKE_MUSE_SAYS"] = says
        return self.umwayi("run", "m", "--prompt", prompt, extra=extra)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] \
            if self.log.exists() else []


class ModelGoneTests(ModelGoneCase):
    def test_a_failed_start_names_the_agents_model(self):
        self.write_muse_agents(model=MUSE_MODEL)
        r = self.run_muse("exit=1 work", says=GONE)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("exited with code 1", r.stdout)
        self.assertIn(LINE.format(name=MUSE_MODEL), r.stdout)
        self.assertIn(f"ended: model_gone (model {MUSE_MODEL})",
                      (self.root / "LOGBOOK.md").read_text(encoding="utf-8"))
        (call,) = self.calls()
        argv = call["argv"]  # the helper's session words (umwayi/helpersession.py) may sit between the model and the prompt
        self.assertEqual(argv[argv.index("--model"):argv.index("--model") + 2], ["--model", MUSE_MODEL])
        self.assertEqual(argv[-1], "exit=1 work")

    def test_without_a_file_model_the_name_muse_gave_is_used(self):
        self.write_muse_agents()
        r = self.run_muse("exit=1 work", says=GONE)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(LINE.format(name="muse-spark-1.3-contributor"), r.stdout)

    def test_without_any_name_the_default_is_named(self):
        self.write_muse_agents()
        r = self.run_muse("exit=1 work", says="does not exist or you lack access")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(LINE.format(name="default"), r.stdout)

    def test_a_failure_without_the_words_is_reported_as_before(self):
        self.write_muse_agents(model=MUSE_MODEL)
        r = self.run_muse("exit=1 work")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("exited with code 1", r.stdout)
        self.assertNotIn("model_gone", r.stdout)

    def test_a_run_that_ended_well_gains_no_line(self):
        self.write_muse_agents(model=MUSE_MODEL)
        r = self.run_muse("exit=0 work", says=GONE)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("finished (exit 0)", r.stdout)
        self.assertNotIn("model_gone", r.stdout)

    def test_the_runs_own_words_still_reach_the_terminal(self):
        self.write_muse_agents(model=MUSE_MODEL)
        r = self.run_muse("exit=0 work")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('{"type": "message", "text": "ok"}', r.stdout)

    def test_an_explicit_model_for_a_muse_run_is_still_refused(self):
        self.write_muse_agents(model=MUSE_MODEL)
        r = self.umwayi("run", "m", "--prompt", "hi", "--model", "cli-m",
                        extra={"FAKE_MUSE_LOG": str(self.log)})
        self.assertEqual(r.returncode, 64, r.stdout + r.stderr)
        self.assertIn("Muse takes no login or model option here", r.stdout + r.stderr)
        self.assertEqual(self.calls(), [])


class MuseDrainTests(ModelGoneCase):
    def test_a_grandchild_holding_the_pipe_does_not_hang_the_run(self):
        import time
        p = self.bin / "muse"
        p.write_text(GRANDCHILD_FAKE.format(py=sys.executable), encoding="utf-8")
        p.chmod(0o755)
        self.write_muse_agents(model=MUSE_MODEL)
        start = time.monotonic()
        r = self.run_muse("exit=1 work", says=GONE)
        elapsed = time.monotonic() - start
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertGreaterEqual(elapsed, 9.0, "the pipe stays open past the child, so the 10 s join waits it out")
        self.assertLess(elapsed, 20.0, "the run ends within the 10 s join plus a margin and does not hang")
        # What model_gone then reports: nothing. The drain is still blocked in its first read
        # when the join times out, so the scan runs on an empty buffer and the missing-model
        # text is missed; the run is reported as a plain failed start.
        self.assertNotIn("model_gone", r.stdout)
        self.assertNotIn("model_gone", (self.root / "LOGBOOK.md").read_text(encoding="utf-8"))

    def test_every_stdout_byte_reaches_the_terminal_in_order(self):
        p = self.bin / "muse"
        p.write_text(NUMBERED_FAKE.format(py=sys.executable), encoding="utf-8")
        p.chmod(0o755)
        self.write_muse_agents()
        r = self.run_muse("exit=0 work")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual([line for line in r.stdout.splitlines() if line.startswith("line-")],
                         ["line-%03d" % n for n in range(1, 201)])


if __name__ == "__main__":
    unittest.main()
