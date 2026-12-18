"""Muse try 7, agent options Opt-2, Opt-3, Opt-4 (2026-12-17): fallback models, long runs, effort.

A Muse agent may name `fallback_models` (up to 4, each checked like `model`): a run that ends with the
`model_gone` refusal is started once more with the next name as `model`, up to the list length, with one fixed
line per retry; when the list is used up the original refusal stands, and no retry is a fix try. Long runs for
Muse agents: `compaction` (auto, off or a strategy word from `muse exec --help`), `max_tool_output_bytes`
(1024 to 10485760) and `session` (true carries `--session-id` with a stable id built from the task id, false
carries `--no-session-log`). Claude Code agents take `session` (true carries `--session-id`, false carries
`--no-session-persistence`) and `effort` as the default when a run names none. `effort` on Muse (`--reasoning-effort`)
and Claude takes the value words of the helper's own help; `agent run --effort` is now also accepted for Muse.
Absent keys build byte for byte the argv of before. Standard library and umwayi only, plus the layer 10 case
for the live runs.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tests.agents.support import AgentCase  # noqa: E402
from umwayi import agents, goalfix, muse  # noqa: E402
from umwayi.agents import Agent  # noqa: E402
from umwayi.errors import UsageError  # noqa: E402

MUSE_MODEL = "muse-spark-1.3"
FB_ONE = "muse-spark-1.4"
FB_TWO = "muse-flash-2.0"
GONE = "does not exist or you lack access"
STRATEGY = "summary-preserved-suffix/v1"


def root_with_work():
    """(root, workdir): two folders side by side, for the pure validator tests."""
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-agentopts-")
    base = Path(tmp.name)
    (base / "root").mkdir()
    (base / "work").mkdir()
    return tmp, base / "root", base / "work"


def check(text, root, work):
    return agents.check_text("agents:\n" + text.replace("{w}", str(work)), root)


MUSE_AGENT = "  - name: m\n    platform: muse\n    command: muse\n    workdir: {w}\n    max_turns: 7\n"
CLAUDE_AGENT = ("  - name: c\n    platform: claude-code\n    command: claude\n    workdir: {w}\n    max_turns: 20\n")
KIRO_AGENT = "  - name: k\n    platform: kiro\n    command: kiro-cli\n    workdir: {w}\n"
OPENCODE_AGENT = ("  - name: o\n    platform: opencode\n    command: opencode\n    workdir: {w}\n"
                  "    provider: ollama\n    model: ollama/qwen3-coder\n")


def muse_agent(**kw):
    args = dict(name="m", platform="muse", command="muse", transport="cli", workdir="/w", max_turns=7)
    args.update(kw)
    return Agent(**args)


def claude_agent(**kw):
    args = dict(name="c", platform="claude-code", command="claude", transport="cli", workdir="/w", max_turns=20)
    args.update(kw)
    return Agent(**args)


class FallbackValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_a_fallback_list_is_accepted_and_recorded(self):
        found, problems = check(MUSE_AGENT + f"    fallback_models: [{FB_ONE}, {FB_TWO}]\n",
                                self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].fallback_models, (FB_ONE, FB_TWO))

    def test_four_names_are_allowed(self):
        found, problems = check(MUSE_AGENT + "    fallback_models: [a, b, c, d]\n", self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].fallback_models, ("a", "b", "c", "d"))

    def test_a_missing_list_means_empty_and_no_problem(self):
        found, problems = check(MUSE_AGENT, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertEqual(found[0].fallback_models, ())

    def test_a_bad_list_shape_is_refused(self):
        for bad in ("    fallback_models: []\n", "    fallback_models: [a, b, c, d, e]\n",
                    "    fallback_models: fallback\n", "    fallback_models: [a, 5]\n"):
            with self.subTest(line=bad.strip()):
                found, problems = check(MUSE_AGENT + bad, self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(len(problems), 1, problems)
                self.assertEqual(problems[0].render(),
                                 "line 7: agent 1: fallback_models must be a list of 1 to 4 model words")

    def test_a_bad_name_is_refused_with_the_model_message(self):
        found, problems = check(MUSE_AGENT + "    fallback_models: [good-name, a/b]\n",
                                self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(), f"line 7: agent 1: {muse.MODEL_MESSAGE}")

    def test_a_name_twice_is_refused(self):
        found, problems = check(MUSE_AGENT + "    fallback_models: [same, same]\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(), "line 7: agent 1: fallback_models names a model twice")

    def test_fallback_models_is_only_for_muse(self):
        for base in (CLAUDE_AGENT, KIRO_AGENT, OPENCODE_AGENT):
            with self.subTest(platform=base.split("\n")[1]):
                found, problems = check(base + "    fallback_models: [a]\n", self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(problems[0].render(),
                                 f"line {2 + base.count(chr(10))}: "
                                 "agent 1: fallback_models is only for platform muse")


class LongRunValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_each_compaction_word_is_accepted_and_recorded(self):
        for word in ("auto", "off", STRATEGY, "prefix-extension-summary/v1",
                     "prefix-extension-inventory-summary/v1"):
            with self.subTest(word=word):
                found, problems = check(MUSE_AGENT + f"    compaction: {word}\n", self.root, self.work)
                self.assertEqual(problems, [], problems)
                self.assertEqual(found[0].compaction, word)

    def test_a_missing_compaction_means_none(self):
        found, problems = check(MUSE_AGENT, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIsNone(found[0].compaction)

    def test_a_bad_compaction_is_refused_with_the_field_message(self):
        found, problems = check(MUSE_AGENT + "    compaction: sometimes\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(), f"line 7: agent 1: {muse.COMPACTION_MESSAGE}")

    def test_compaction_is_only_for_muse(self):
        for base in (CLAUDE_AGENT, KIRO_AGENT, OPENCODE_AGENT):
            with self.subTest(platform=base.split("\n")[1]):
                found, problems = check(base + "    compaction: auto\n", self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(problems[0].render(),
                                 f"line {2 + base.count(chr(10))}: "
                                 "agent 1: compaction is only for platform muse")

    def test_tool_output_byte_bounds_are_accepted_and_recorded(self):
        for n in (1024, 2048, 10485760):
            with self.subTest(n=n):
                found, problems = check(MUSE_AGENT + f"    max_tool_output_bytes: {n}\n",
                                        self.root, self.work)
                self.assertEqual(problems, [], problems)
                self.assertEqual(found[0].max_tool_output_bytes, n)

    def test_bad_byte_counts_are_refused_with_the_field_message(self):
        for bad in ("1023", "10485761", "0", "-1", "true", '"2048"', "big"):
            with self.subTest(value=bad):
                found, problems = check(MUSE_AGENT + f"    max_tool_output_bytes: {bad}\n",
                                        self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(problems[0].render(),
                                 f"line 7: agent 1: {muse.TOOL_OUTPUT_MESSAGE}")

    def test_tool_output_bytes_are_only_for_muse(self):
        for base in (CLAUDE_AGENT, KIRO_AGENT, OPENCODE_AGENT):
            with self.subTest(platform=base.split("\n")[1]):
                found, problems = check(base + "    max_tool_output_bytes: 2048\n", self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(problems[0].render(),
                                 f"line {2 + base.count(chr(10))}: "
                                 "agent 1: max_tool_output_bytes is only for platform muse")

    def test_session_true_and_false_are_accepted_for_muse_and_claude(self):
        for base in (MUSE_AGENT, CLAUDE_AGENT):
            for value in ("true", "false"):
                with self.subTest(platform=base.split("\n")[1], value=value):
                    found, problems = check(base + f"    session: {value}\n", self.root, self.work)
                    self.assertEqual(problems, [], problems)
                    self.assertIs(found[0].session, value == "true")

    def test_a_missing_session_means_none(self):
        found, problems = check(MUSE_AGENT, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIsNone(found[0].session)

    def test_a_non_bool_session_is_refused(self):
        found, problems = check(MUSE_AGENT + '    session: "yes"\n', self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(), "line 7: agent 1: session must be true or false")

    def test_kiro_may_say_session_true(self):
        found, problems = check(KIRO_AGENT + "    session: true\n", self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIs(found[0].session, True)

    def test_session_is_only_for_muse_claude_code_or_kiro(self):
        for base in (OPENCODE_AGENT,):
            with self.subTest(platform=base.split("\n")[1]):
                found, problems = check(base + "    session: true\n", self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(problems[0].render(),
                                 f"line {2 + base.count(chr(10))}: "
                                 "agent 1: session is only for platform muse, claude-code or kiro")


class EffortValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root, self.work = root_with_work()
        self.addCleanup(self.tmp.cleanup)

    def test_each_muse_effort_word_is_accepted_and_recorded(self):
        for word in muse.EFFORTS:
            with self.subTest(word=word):
                found, problems = check(MUSE_AGENT + f"    effort: {word}\n", self.root, self.work)
                self.assertEqual(problems, [], problems)
                self.assertEqual(found[0].effort, word)

    def test_each_claude_effort_word_is_accepted_and_recorded(self):
        for word in agents.EFFORTS:
            with self.subTest(word=word):
                found, problems = check(CLAUDE_AGENT + f"    effort: {word}\n", self.root, self.work)
                self.assertEqual(problems, [], problems)
                self.assertEqual(found[0].effort, word)

    def test_a_missing_effort_means_none(self):
        found, problems = check(MUSE_AGENT, self.root, self.work)
        self.assertEqual(problems, [])
        self.assertIsNone(found[0].effort)

    def test_a_bad_muse_effort_is_refused_with_the_field_message(self):
        found, problems = check(MUSE_AGENT + "    effort: extreme\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(), f"line 7: agent 1: {muse.EFFORT_MESSAGE}")

    def test_a_muse_only_effort_word_is_refused_for_claude_code(self):
        found, problems = check(CLAUDE_AGENT + "    effort: minimal\n", self.root, self.work)
        self.assertIsNone(found)
        self.assertEqual(problems[0].render(),
                         "line 7: agent 1: effort must be one of " + ", ".join(agents.EFFORTS))

    def test_effort_is_only_for_muse_or_claude_code(self):
        for base in (KIRO_AGENT, OPENCODE_AGENT):
            with self.subTest(platform=base.split("\n")[1]):
                found, problems = check(base + "    effort: high\n", self.root, self.work)
                self.assertIsNone(found)
                self.assertEqual(problems[0].render(),
                                 f"line {2 + base.count(chr(10))}: "
                                 "agent 1: effort is only for platform muse or claude-code")


TASK = "G-0007/T-01"


def full_muse_argv(task_id=TASK):
    a = muse_agent(model=MUSE_MODEL, effort="high", compaction=STRATEGY,
                   max_tool_output_bytes=2048, session=True)
    argv, stdin = agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                    prompt="Hi", src=REPO, task_id=task_id)
    return argv, stdin


class MuseArgvTests(unittest.TestCase):
    def test_every_key_is_in_the_argv_before_the_prompt_which_stays_last(self):
        argv, stdin = full_muse_argv()
        sid = agents.session_id_for(TASK)
        self.assertEqual(argv, ["/bin/muse", "exec", "--max-model-steps", "7", "--contributor-mode", "off",
                                "--json", "--disable-shell", "--disable-write", "--disable-web-tools",
                                "--model", MUSE_MODEL, "--reasoning-effort", "high",
                                "--context-compaction-strategy", STRATEGY,
                                "--max-tool-output-bytes", "2048", "--session-id", sid, "Hi"])
        self.assertIsNone(stdin)

    def test_compaction_auto_and_off_carry_no_flag(self):
        for word in ("auto", "off"):
            with self.subTest(word=word):
                a = muse_agent(compaction=word)
                argv, _ = agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                            prompt="Hi", src=REPO)
                self.assertNotIn("--context-compaction-strategy", argv)
                self.assertEqual(argv[-1], "Hi")

    def test_session_true_without_a_task_id_carries_no_id(self):
        a = muse_agent(session=True)
        argv, _ = agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                    prompt="Hi", src=REPO)
        self.assertNotIn("--session-id", argv)
        self.assertEqual(argv[-1], "Hi")

    def test_session_false_carries_no_session_log_and_no_id(self):
        a = muse_agent(session=False)
        argv, _ = agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                    prompt="Hi", src=REPO)
        self.assertIn("--no-session-log", argv)
        self.assertNotIn("--session-id", argv)
        self.assertEqual(argv[-1], "Hi")

    def test_absent_keys_leave_the_argv_byte_for_byte_as_before(self):
        a = muse_agent()
        argv, stdin = agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                        prompt="Hi", src=REPO)
        self.assertEqual(argv, ["/bin/muse", "exec", "--max-model-steps", "7", "--contributor-mode", "off",
                                "--json", "--disable-shell", "--disable-write", "--disable-web-tools", "Hi"])
        self.assertIsNone(stdin)
        self.assertEqual(muse.exec_argv(7, "Hi", "/bin/muse"),
                         ["/bin/muse", "exec", "--max-model-steps", "7", "--contributor-mode", "off", "--json",
                          "--disable-shell", "--disable-write", "--disable-web-tools", "Hi"])

    def test_the_files_effort_is_the_default_and_the_task_word_wins(self):
        a = muse_agent(effort="low")
        argv, _ = agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                    prompt="Hi", src=REPO)
        self.assertEqual(argv[-3:], ["--reasoning-effort", "low", "Hi"])
        argv, _ = agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                    prompt="Hi", src=REPO, effort="max")
        self.assertEqual(argv[-3:], ["--reasoning-effort", "max", "Hi"])

    def test_a_bad_file_value_is_a_usage_error_not_a_list(self):
        for a in (muse_agent(effort="extreme"), muse_agent(compaction="sometimes"),
                  muse_agent(max_tool_output_bytes=9), muse_agent(session="yes")):
            with self.subTest(agent=a):
                with self.assertRaises(UsageError):
                    agents.build_argv(a, agents.RUN, "/bin/muse", REPO, sys.executable,
                                      prompt="Hi", src=REPO)


class ClaudeArgvTests(unittest.TestCase):
    def run_argv(self, agent, **kw):
        argv, stdin = agents.build_argv(agent, agents.RUN, "/bin/p", REPO, sys.executable, prompt="Hi",
                                        src=REPO, **kw)
        self.assertIsNone(stdin)
        return argv

    def test_the_files_effort_is_the_default_and_the_task_word_wins(self):
        argv = self.run_argv(claude_agent(effort="low"))
        self.assertIn("--effort", argv)
        self.assertEqual(argv[argv.index("--effort") + 1], "low")
        self.assertEqual(argv[-1], "Hi")
        argv = self.run_argv(claude_agent(effort="low"), effort="max")
        self.assertEqual(argv[argv.index("--effort") + 1], "max")

    def test_session_true_carries_the_stable_id_and_false_carries_no_persistence(self):
        sid = agents.session_id_for(TASK)
        argv = self.run_argv(claude_agent(session=True), task_id=TASK)
        self.assertIn("--session-id", argv)
        self.assertEqual(argv[argv.index("--session-id") + 1], sid)
        self.assertNotIn("--no-session-persistence", argv)
        argv = self.run_argv(claude_agent(session=False), task_id=TASK)
        self.assertIn("--no-session-persistence", argv)
        self.assertNotIn("--session-id", argv)

    def test_session_true_without_a_task_id_carries_no_id(self):
        argv = self.run_argv(claude_agent(session=True))
        self.assertNotIn("--session-id", argv)

    def test_absent_keys_leave_the_claude_argv_unchanged(self):
        argv = self.run_argv(claude_agent())
        self.assertNotIn("--effort", argv)
        self.assertNotIn("--session-id", argv)
        self.assertNotIn("--no-session-persistence", argv)
        self.assertNotIn("--reasoning-effort", argv)
        self.assertEqual(argv[-1], "Hi")

    def test_a_claude_run_never_carries_muse_words(self):
        argv = self.run_argv(claude_agent(effort="high", session=False), task_id=TASK)
        self.assertNotIn("--reasoning-effort", argv)
        self.assertNotIn("--context-compaction-strategy", argv)
        self.assertNotIn("--max-tool-output-bytes", argv)
        self.assertNotIn("--no-session-log", argv)

    def test_a_bad_file_value_is_a_usage_error(self):
        with self.assertRaises(UsageError):
            self.run_argv(claude_agent(effort="minimal"))


class RunOptionsTests(unittest.TestCase):
    def test_agent_run_effort_takes_muse_words_for_a_muse_agent(self):
        a = muse_agent()
        self.assertEqual(agents.check_options(a, None, None, "minimal").effort, "minimal")
        with self.assertRaises(UsageError) as cm:
            agents.check_options(a, None, None, "extreme")
        self.assertIn("--effort must be one of none, minimal, low", str(cm.exception))

    def test_agent_run_effort_keeps_claude_words_for_claude_and_kiro(self):
        c = claude_agent()
        self.assertEqual(agents.check_options(c, None, None, "high").effort, "high")
        with self.assertRaises(UsageError):
            agents.check_options(c, None, None, "minimal")
        k = Agent(name="k", platform="kiro", command="kiro-cli", transport="cli", workdir="/w")
        with self.assertRaises(UsageError):
            agents.check_options(k, None, None, "extreme")

    def test_agent_run_effort_is_still_not_offered_for_opencode(self):
        o = Agent(name="o", platform="opencode", command="opencode", transport="acp", workdir="/w",
                  provider="ollama", model="ollama/qwen3-coder")
        with self.assertRaises(UsageError) as cm:
            agents.check_options(o, None, None, "high")
        self.assertIn("--effort is not offered for a opencode agent", str(cm.exception))


class SessionIdTests(unittest.TestCase):
    def test_the_id_is_stable_prefixed_and_hex(self):
        first, again = agents.session_id_for(TASK), agents.session_id_for(TASK)
        self.assertEqual(first, again)
        self.assertEqual(str(uuid.UUID(first)), first)

    def test_other_tasks_get_other_ids(self):
        self.assertNotEqual(agents.session_id_for("G-0007/T-01"), agents.session_id_for("G-0007/T-02"))

    def test_a_bad_task_id_is_a_usage_error(self):
        for bad in ("", 5, None, "G-1\x00"):
            with self.subTest(task=bad):
                with self.assertRaises(UsageError):
                    agents.session_id_for(bad)


class AllowListTests(unittest.TestCase):
    def test_the_new_muse_words_pass_on_muse(self):
        sid = agents.session_id_for(TASK)
        self.assertEqual(agents._assert_allowed(["p", "--reasoning-effort", "minimal"], platform="muse"),
                         ["p", "--reasoning-effort", "minimal"])
        self.assertEqual(agents._assert_allowed(["p", "--effort", "ultra"], platform="muse"),
                         ["p", "--effort", "ultra"])
        self.assertEqual(agents._assert_allowed(["p", "--context-compaction-strategy", STRATEGY],
                                                platform="muse"),
                         ["p", "--context-compaction-strategy", STRATEGY])
        self.assertEqual(agents._assert_allowed(["p", "--max-tool-output-bytes", "2048"], platform="muse"),
                         ["p", "--max-tool-output-bytes", "2048"])
        self.assertEqual(agents._assert_allowed(["p", "--session-id", sid], platform="muse"),
                         ["p", "--session-id", sid])
        self.assertEqual(agents._assert_allowed(["p", "--no-session-log"], platform="muse"),
                         ["p", "--no-session-log"])

    def test_the_new_words_are_refused_off_muse(self):
        for platform in ("claude-code", "kiro", "opencode", None):
            with self.subTest(platform=platform):
                for argv in (["p", "--reasoning-effort", "high"],
                             ["p", "--context-compaction-strategy", STRATEGY],
                             ["p", "--max-tool-output-bytes", "2048"],
                             ["p", "--effort", "ultra"]):
                    with self.subTest(argv=argv):
                        with self.assertRaises(RuntimeError):
                            agents._assert_allowed(argv, platform=platform)

    def test_bad_new_values_are_refused_on_muse(self):
        for argv in (["p", "--reasoning-effort", "extreme"], ["p", "--reasoning-effort"],
                     ["p", "--context-compaction-strategy", "auto"],
                     ["p", "--context-compaction-strategy", "sometimes"],
                     ["p", "--max-tool-output-bytes", "9"], ["p", "--max-tool-output-bytes", "big"],
                     ["p", "--max-tool-output-bytes"]):
            with self.subTest(argv=argv):
                with self.assertRaises(RuntimeError):
                    agents._assert_allowed(argv, platform="muse")


FAKE = """#!__PY__
import json, os, sys
a = sys.argv[1:]
if a == ['--version']:
    print('muse 0.3.1')
    sys.exit(0)
log = os.environ.get('FAKE_MUSE_LOG')
if log:
    with open(log, 'a') as f:
        f.write(json.dumps({'argv': a}) + '\\n')
fail = (os.environ.get('FAKE_MUSE_FAIL') or '').split(',')
model = a[a.index('--model') + 1] if '--model' in a else 'default'
print(json.dumps({'type': 'message', 'text': 'ok'}))
if model in fail:
    print('model %s does not exist or you lack access' % model)
    sys.exit(1)
sys.exit(0)
"""

RULE = ("rules:\n  - id: muse-start\n    title: the Muse agent may start\n    text: Allowed.\n    verdict: yes\n"
        "    matchers:\n      type: agent_run\n      agent: [m]\n")

LINE = "Agent {name}: model {old} is gone, trying {new}."
GONE_LINE = ("refused: model_gone. The model {name} is not available to this account. Nothing was spent beyond the "
             "failed start. Pick another in agents.yaml or in Muse.")


class FallbackCase(AgentCase):
    def setUp(self):
        super().setUp()
        p = self.bin / "muse"
        p.write_text(FAKE.replace("__PY__", sys.executable), encoding="utf-8")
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

    def write_fallback_agents(self, model=None, fallbacks=()):
        text = ("agents:\n  - name: m\n    platform: muse\n    command: muse\n    workdir: {work}\n"
                "    max_turns: 7\n")
        if model is not None:
            text += f"    model: {model}\n"
        if fallbacks:
            text += "    fallback_models: [%s]\n" % ", ".join(fallbacks)
        self.write_agents(text)

    def run_muse(self, fail):
        return self.umwayi("run", "m", "--prompt", "do the work",
                           extra={"FAKE_MUSE_LOG": str(self.log), "FAKE_MUSE_FAIL": ",".join(fail)})

    def calls(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()] \
            if self.log.exists() else []

    def models_started(self):
        out = []
        for c in self.calls():
            a = c["argv"]
            out.append(a[a.index("--model") + 1] if "--model" in a else "default")
        return out


class FallbackRunTests(FallbackCase):
    def test_the_next_fallback_is_used_with_one_fixed_line(self):
        self.write_fallback_agents(model=MUSE_MODEL, fallbacks=(FB_ONE, FB_TWO))
        before = goalfix.try_count([{"kind": "fix_try", "data": {"try_n": 1, "result": "failed"}}])
        r = self.run_muse([MUSE_MODEL])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.models_started(), [MUSE_MODEL, FB_ONE])  # the counter: exactly two starts
        self.assertIn(LINE.format(name="m", old=MUSE_MODEL, new=FB_ONE), r.stdout)
        self.assertNotIn(FB_TWO, r.stdout)
        after = goalfix.try_count([{"kind": "fix_try", "data": {"try_n": 1, "result": "failed"}}])
        self.assertEqual((before, after), (2, 2))  # no retry counted as a fix try
        self.assertNotIn("fix_try", (self.root / "LOGBOOK.md").read_text(encoding="utf-8"))

    def test_the_list_is_walked_to_the_end_then_the_refusal_stands(self):
        self.write_fallback_agents(model=MUSE_MODEL, fallbacks=(FB_ONE, FB_TWO))
        r = self.run_muse([MUSE_MODEL, FB_ONE, FB_TWO])
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(self.models_started(), [MUSE_MODEL, FB_ONE, FB_TWO])  # never past the list
        self.assertIn(LINE.format(name="m", old=MUSE_MODEL, new=FB_ONE), r.stdout)
        self.assertIn(LINE.format(name="m", old=FB_ONE, new=FB_TWO), r.stdout)
        self.assertIn(GONE_LINE.format(name=FB_TWO), r.stdout)

    def test_a_held_model_starts_once_with_no_line(self):
        self.write_fallback_agents(model=MUSE_MODEL, fallbacks=(FB_ONE, FB_TWO))
        r = self.run_muse([])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.models_started(), [MUSE_MODEL])
        self.assertNotIn("is gone, trying", r.stdout)

    def test_without_a_file_model_the_first_fallback_still_runs(self):
        self.write_fallback_agents(fallbacks=(FB_ONE,))
        r = self.run_muse(["default"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.models_started(), ["default", FB_ONE])
        self.assertIn(LINE.format(name="m", old="default", new=FB_ONE), r.stdout)


class FallbackLineTests(unittest.TestCase):
    def test_the_line_is_fixed(self):
        self.assertEqual(agents.fallback_line("m", MUSE_MODEL, FB_ONE),
                         f"Agent m: model {MUSE_MODEL} is gone, trying {FB_ONE}.")


if __name__ == "__main__":
    unittest.main()
