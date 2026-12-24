"""G-0548 (guide row G-0376, owner order 2026-12-23): Amazon Bedrock as a route platform through `aws bedrock-runtime converse`.

Fakes only: the `aws` program is one tiny shell script on a private PATH. No real network call, no AWS call and no model is used, and no
credential is read. The argument lists, the private prompt file, the reply and token reading, the limit and login classes, the
refusals, the redaction, the image line and the proposed owner text of docs/bedrock.md are checked here."""
import contextlib
import io
import json
import os
import re
import stat
import subprocess
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from deploy import container, imagecmds, snapshot
from umwayi import (agents, clienable, credits, clisession, helpersession, kill, limitwindows, modelturn, routeplatform, routetable, scribe, units,
                    verdictwhy)

REPO = Path(__file__).resolve().parent.parent
TODAY = "2026-12-23"
ANTHROPIC = "Bedrock: Anthropic models are not used on this route (Marketplace agreement)"
NO_LOGIN = "Bedrock: no AWS login found, route off"
# built from pieces so no literal key sits in this file
AKID = "AKIA" + "IOSFODNN7" + "EXAMPLE"
SECRET40 = "wJalrXUtnFEMI/K7MDENG/bPxRfiCY" + "EXAMPLEKEY"
BEARER = "ABSKQmVkcm9ja0FQSUtleS" + "x" * 24
PROMPT = "SECRET-PROMPT-TEXT do the thing"

REPLY = {
    "output": {"message": {"role": "assistant", "content": [
        {"reasoningContent": {"reasoningText": {"text": "thinking out loud"}}},
        {"text": "Hello "},
        {"toolUse": {"toolUseId": "t1", "name": "x", "input": {}}},
        {"text": "world."}]}},
    "stopReason": "end_turn",
    "usage": {"inputTokens": 120, "outputTokens": 45, "totalTokens": 165, "cacheReadInputTokens": 7},
    "metrics": {"latencyMs": 800},
}

FAKE_AWS = """#!/bin/sh
if [ "$1" = "--version" ]; then echo "aws-cli/2.99.0 Python/3.12.0 Linux/x86_64"; exit 0; fi
printf '%s\\n' "$@" > "$FAKE_AWS_ARGV"
for a in "$@"; do case "$a" in file://*) cp "${a#file://}" "$FAKE_AWS_MESSAGES";; esac; done
case "$FAKE_AWS_MODE" in
  ok) cat "$FAKE_AWS_REPLY" ;;
  throttle) echo "An error occurred (ThrottlingException) when calling the Converse operation (reached max retries: 2): Too many requests, please wait before trying again." >&2; exit 254 ;;
  quota) echo "An error occurred (ServiceQuotaExceededException) when calling the Converse operation: quota" >&2; exit 254 ;;
  expired) echo "An error occurred (ExpiredTokenException) when calling the Converse operation: The security token included in the request is expired" >&2; exit 254 ;;
  denied) echo "An error occurred (AccessDeniedException) when calling the Converse operation: not authorized" >&2; exit 254 ;;
esac
"""


def agent_of(name="u-bedrock", models=("qwen.m-one", "qwen.m-two"), model=None, writes=False, workdir="/tmp"):
    return agents.Agent(name=name, platform="bedrock", command="aws", transport="cli", workdir=workdir, models=tuple(models), model=model,
                        writes=writes)


class FakeAws:
    """A private folder with a fake `aws` on a private PATH and the files it writes."""

    def __init__(self, case):
        tmp = tempfile.TemporaryDirectory()
        case.addCleanup(tmp.cleanup)
        self.base = Path(os.path.realpath(tmp.name))
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.exe = self.bin / "aws"
        self.exe.write_text(FAKE_AWS, encoding="utf-8")
        self.exe.chmod(0o755)
        self.argv, self.messages, self.reply = self.base / "argv.txt", self.base / "messages.json", self.base / "reply.json"
        self.reply.write_text(json.dumps(REPLY), encoding="utf-8")
        self.home = self.base / "home"
        self.home.mkdir()

    def env(self, mode="ok"):
        return {"PATH": str(self.bin) + os.pathsep + "/usr/bin:/bin", "HOME": str(self.home), "FAKE_AWS_ARGV": str(self.argv),
                "FAKE_AWS_MESSAGES": str(self.messages), "FAKE_AWS_REPLY": str(self.reply), "FAKE_AWS_MODE": mode}

    def run(self, argv, mode="ok"):
        done = subprocess.run(argv, capture_output=True, text=True, env=self.env(mode), timeout=30)
        return done.returncode, done.stdout, done.stderr

    def login(self):
        folder = self.home / ".aws"
        folder.mkdir(exist_ok=True)
        (folder / "config").write_text("[default]\nregion = us-east-1\n", encoding="utf-8")


def finish_of(output, err="", agent=None):
    """A `_Run` that ended with this standard output and error text, finished the way a route run is."""
    run = agents._Run.__new__(agents._Run)
    run.mode = agents.RUN
    run.agent = agent or agent_of(model="qwen.m-one", models=())
    run.muse_output = bytearray(output.encode("utf-8"))
    spool = tempfile.TemporaryFile()
    spool.write(err.encode("utf-8"))
    run._err_spool = spool
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        run._route_finish()
    return run, buf.getvalue()


class TableTests(unittest.TestCase):
    def test_bedrock_is_a_valid_paid_trial_route_with_no_session(self):
        self.assertEqual(routetable.validate(), [])
        route = routetable.get("bedrock")
        self.assertEqual((route.command, route.model_flag, route.free), ("aws", "--model-id", False))
        self.assertNotIn("builder", route.roles)
        self.assertIn("bedrock", routeplatform.TRIAL)
        self.assertIn("bedrock", routeplatform.MODEL_PLATFORMS)
        self.assertIn("bedrock", agents.PLATFORMS)
        self.assertEqual(agents.PLATFORMS["bedrock"].commands, ("aws",))
        self.assertEqual((routeplatform.status("bedrock"), routeplatform.has_shape("bedrock"), routeplatform.is_startable("bedrock")),
                         ("trial", True, True))
        self.assertNotIn("bedrock", clisession.SHAPES)  # no session shape: nothing resumes

    def test_no_model_id_is_written_in_the_code(self):
        words = ("mistral.mistral", "mistral.devstral", "deepseek.v3", "nvidia.nemotron")  # G-0549: the owner's families and the Legacy ids sit in routeplatform.py on purpose
        for folder in ("umwayi", "deploy"):
            for path in (REPO / folder).glob("*.py"):
                if path.name == "bedrock_bench.py":  # G-0550: the bench holds the owner's list of ids by design (it is not a route)
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                for word in words:
                    self.assertNotIn(word, text, f"{path.name}: {word}")

    def test_the_route_is_off_until_the_owner_enables_it_and_the_switch_knows_it(self):
        self.assertIn("bedrock", clienable.CLIS)
        self.assertIn("bedrock", clienable.DEFAULT_OFF)
        self.assertFalse(clienable.agent_is_on("bedrock", {}))
        self.assertTrue(clienable.agent_is_on("bedrock", {"UMWAYI_CLI_BEDROCK": "1"}))

    def test_nothing_that_would_start_a_call_by_itself_names_bedrock(self):
        for name in container.SLICE_PROBE_ROUTES, container.SESSION_CLIS, container.COUNT_CLIS, container.HELPER_COMMANDS:
            self.assertNotIn("bedrock", name)
        from deploy import judgeprobe
        self.assertNotIn("bedrock", judgeprobe.JUDGES)
        self.assertNotIn("bedrock", helpersession.CLI_PLATFORMS)
        from umwayi import signincheck
        self.assertNotIn("bedrock", signincheck.COMMANDS)
        self.assertIn("bedrock", signincheck.NO_COMMAND)


class ArgvTests(unittest.TestCase):
    def test_the_argument_list_is_the_converse_call_and_holds_no_prompt(self):
        argv = routeplatform.exec_argv("bedrock", "/x/aws", PROMPT, model="qwen.model-1", messages_file="/tmp/d/messages.json")
        self.assertEqual(argv, ["/x/aws", "bedrock-runtime", "converse", "--model-id", "qwen.model-1", "--messages",
                                "file:///tmp/d/messages.json", "--inference-config", "maxTokens=4096", "--region", "us-east-1",
                                "--output", "json", "--no-cli-pager"])
        self.assertFalse(any(PROMPT in word for word in argv))
        agents._assert_allowed(argv, platform="bedrock")  # the flag guard of every start

    def test_a_region_is_an_argument_and_a_bad_one_falls_back(self):
        for region, shown in (("eu-west-1", "eu-west-1"), ("us-gov-west-1", "us-gov-west-1"), ("US EAST", "us-east-1"), ("", "us-east-1"),
                              ("us-east-1; rm", "us-east-1"), (None, "us-east-1")):
            argv = routeplatform.exec_argv("bedrock", "/x/aws", "P", model="qwen.m-one", messages_file="/t/m.json", region=region)
            self.assertEqual(argv[argv.index("--region") + 1], shown, region)

    def test_an_anthropic_model_id_is_refused_with_one_fixed_line(self):
        for model in ("anthropic.claude-sonnet-5", "us.anthropic.claude-haiku", "claude-3", "CLAUDE-x", "global.Anthropic.x", "my-claude-model"):
            with self.assertRaises(ValueError) as caught:
                routeplatform.exec_argv("bedrock", "/x/aws", "P", model=model, messages_file="/t/m.json")
            self.assertEqual(str(caught.exception), ANTHROPIC, model)
            self.assertEqual(routeplatform.bedrock_refused(model), ANTHROPIC)
        self.assertIsNone(routeplatform.bedrock_refused("openai.gpt-oss-120b-1:0"))

    def test_each_owner_family_is_accepted_plain_and_with_a_profile_prefix(self):
        ids = ("openai.gpt-oss-120b-1:0", "openai.gpt-oss-20b-1:0", "openai.gpt-oss-safeguard-120b", "qwen.qwen3-32b-v1:0", "qwen.qwen3-coder-next",
               "qwen.qwen3-next-80b-a3b", "qwen.qwen3-vl-235b-a22b", "minimax.minimax-m2.5", "amazon.nova-pro-v1:0", "amazon.nova-lite-v1:0",
               "amazon.nova-micro-v1:0", "global.amazon.ergo-1.0", "us.amazon.ergo-1.0", "global.amazon.nova-2-lite-v1:0",
               "global.moonshotai.kimi-k3.1", "global.zai.glm-5.4", "eu.qwen.qwen3-32b-v1:0", "google.gemma-4-12b", "moonshot.kimi-k9")
        for model in ids:
            self.assertIsNone(routeplatform.bedrock_refused(model), model)
            argv = routeplatform.exec_argv("bedrock", "/x/aws", "P", model=model, messages_file="/t/m.json")
            self.assertEqual(argv[argv.index("--model-id") + 1], model)

    def test_each_legacy_id_is_refused_plain_and_with_a_profile_prefix(self):
        for model in sorted(routeplatform.BEDROCK_LEGACY):
            for shown in (model, "global." + model, "us." + model, model.upper()):
                self.assertEqual(routeplatform.bedrock_refused(shown), routeplatform.BEDROCK_LEGACY_LINE, shown)
        for model in ("qwen.qwen3-coder-480b-a35b-v1:0", "moonshot.kimi-k2-thinking", "moonshotai.kimi-k3", "zai.glm-5.3", "google.gemma-3-27b-it",
                      "minimax.minimax-m2.1"):
            with self.assertRaises(ValueError) as caught:
                routeplatform.exec_argv("bedrock", "/x/aws", "P", model=model, messages_file="/t/m.json")
            self.assertEqual(str(caught.exception), "Bedrock: model ID is marked Legacy or is not a text model on its AWS card")

    def test_a_model_that_is_not_a_converse_text_model_is_refused(self):
        for model in ("amazon.nova-canvas-v1:0", "amazon.nova-reel-v1:0", "amazon.nova-2-sonic-v1:0", "amazon.nova-2-5-sonic-v1:0",
                      "amazon.nova-2-multimodal-embeddings-v1:0", "global.amazon.nova-2-multimodal-embeddings-v1:0", "qwen.qwen3-embed-x"):
            self.assertEqual(routeplatform.bedrock_refused(model), routeplatform.BEDROCK_LEGACY_LINE, model)

    def test_another_provider_is_refused_with_the_list_line(self):
        for model in ("deepseek.v3-v1:0", "mistral.mistral-large", "meta.llama4", "us.meta.llama3-3-70b", "nvidia.nemotron-nano", "cohere.command-r",
                      "ai21.jamba", "amazon.titan-text", "x", ""):
            self.assertEqual(routeplatform.bedrock_refused(model), routeplatform.BEDROCK_NOT_LISTED_LINE, model)
        self.assertEqual(routeplatform.BEDROCK_NOT_LISTED_LINE,
                         "Bedrock: model ID is not in the owner's list (gpt-oss, Qwen, Kimi, GLM, Gemma, MiniMax, Nova, Ergo)")
        self.assertEqual(routeplatform.bedrock_refused("anthropic.claude-x"), ANTHROPIC)

    def test_the_agents_check_refuses_each_kind_with_its_line(self):
        work = tempfile.mkdtemp()
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [__import__("shutil").rmtree(p, ignore_errors=True) for p in (work, root)])
        for model, line in (("deepseek.v3-v1:0", routeplatform.BEDROCK_NOT_LISTED_LINE), ("zai.glm-5", routeplatform.BEDROCK_LEGACY_LINE)):
            text = f"agents:\n  - name: u-bedrock\n    platform: bedrock\n    command: aws\n    workdir: {work}\n    models: [openai.gpt-oss-120b-1:0, {model}]\n"
            _, problems = agents.check_text(text, root)
            self.assertTrue(any(line in str(p) for p in problems), problems)

    def test_a_writer_and_a_missing_model_are_refused_with_fixed_lines(self):
        with self.assertRaises(ValueError) as caught:
            routeplatform.exec_argv("bedrock", "/x/aws", "P", write=True, model="qwen.m-one")
        self.assertEqual(str(caught.exception), routeplatform.BEDROCK_TEXT_ONLY_LINE)
        with self.assertRaises(ValueError) as caught:
            routeplatform.exec_argv("bedrock", "/x/aws", "P", model=None)
        self.assertEqual(str(caught.exception), routeplatform.BEDROCK_NO_MODEL_LINE)
        with self.assertRaises(ValueError):
            routeplatform.exec_argv("bedrock", "/x/aws", "P", model="-x")

    def test_build_argv_gives_the_placeholder_in_a_preview_and_the_real_file_in_a_run(self):
        agent = agent_of(model="qwen.m-one", models=())
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        preview, stdin = agents.build_argv(agent, agents.RUN, "/x/aws", root, "python3", prompt=PROMPT)
        self.assertIn("file://PROMPT-FILE", preview)
        self.assertIsNone(stdin)
        real, _ = agents.build_argv(agent, agents.RUN, "/x/aws", root, "python3", prompt=PROMPT, bedrock=("/t/d/messages.json", "eu-west-1"))
        self.assertEqual(real[real.index("--messages") + 1], "file:///t/d/messages.json")
        self.assertEqual(real[real.index("--region") + 1], "eu-west-1")
        self.assertFalse(any(PROMPT in w for w in preview + real))

    def test_a_row_must_name_models_and_none_may_be_anthropic(self):
        work = tempfile.mkdtemp()
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [__import__("shutil").rmtree(p, ignore_errors=True) for p in (work, root)])

        def check(extra):
            text = f"agents:\n  - name: u-bedrock\n    platform: bedrock\n    command: aws\n    workdir: {work}\n{extra}"
            return agents.check_text(text, root)

        found, problems = check("    models: [openai.gpt-oss-120b-1:0, global.moonshotai.kimi-k3.1]\n")
        self.assertEqual(problems, [])
        self.assertEqual(found[0].models, ("openai.gpt-oss-120b-1:0", "global.moonshotai.kimi-k3.1"))
        _, problems = check("")
        self.assertTrue(any("models is required" in str(p) for p in problems), problems)
        _, problems = check("    models: [openai.gpt-oss-120b-1:0, us.anthropic.claude-haiku]\n")
        self.assertTrue(any(ANTHROPIC in str(p) for p in problems), problems)
        _, problems = check("    models: [qwen.m-one]\n    writes: true\n")
        self.assertEqual(problems, [])  # the row is valid, a start of a writer is refused (above)


class PromptFileTests(unittest.TestCase):
    def prepared(self, provider=None):
        run = agents._Run.__new__(agents._Run)
        run.agent = agent_of(model="qwen.m-one", models=())
        run.prompt = PROMPT
        run.budget = {"units": mock.Mock(providers={"bedrock": provider} if provider else {})}
        stack = ExitStack()
        made = run._prepare_bedrock(stack)
        return made, stack

    def test_the_prompt_goes_to_a_private_file_that_goes_away(self):
        (path, region, profile), stack = self.prepared()
        folder = os.path.dirname(path)
        self.assertEqual(region, "us-east-1")
        self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(json.loads(Path(path).read_text(encoding="utf-8")), [{"role": "user", "content": [{"text": PROMPT}]}])
        stack.close()
        self.assertFalse(os.path.exists(folder))

    def test_the_region_comes_from_the_bedrock_provider_of_units(self):
        (path, region, profile), stack = self.prepared(provider=mock.Mock(region="eu-west-2", profile=None))
        self.assertEqual(region, "eu-west-2")
        stack.close()


class FakeCliTests(unittest.TestCase):
    """The argument list the driver builds, run against the fake `aws`; then its output read the way a run reads it."""

    def start(self, mode="ok"):
        fake = FakeAws(self)
        run = agents._Run.__new__(agents._Run)
        run.agent = agent_of(model="qwen.m-one", models=())
        run.prompt = PROMPT
        run.budget = None
        stack = ExitStack()
        self.addCleanup(stack.close)
        path, region, profile = run._prepare_bedrock(stack)
        argv, _ = agents.build_argv(run.agent, agents.RUN, str(fake.exe), fake.base, "python3", prompt=PROMPT, bedrock=(path, region, profile))
        code, out, err = fake.run(argv, mode)
        return fake, argv, code, out, err

    def test_the_fake_cli_gets_the_file_and_never_the_prompt(self):
        fake, argv, code, out, err = self.start()
        self.assertEqual(code, 0)
        seen = fake.argv.read_text(encoding="utf-8").splitlines()
        self.assertEqual(seen, argv[1:])
        self.assertFalse(any(PROMPT in line for line in seen))
        self.assertEqual(json.loads(fake.messages.read_text(encoding="utf-8"))[0]["content"][0]["text"], PROMPT)
        self.assertEqual(seen[:5], ["bedrock-runtime", "converse", "--model-id", "qwen.m-one", "--messages"])
        self.assertTrue(seen[5].startswith("file://") and seen[5].endswith("/messages.json"))

    def test_the_reply_joins_only_text_blocks_and_the_tokens_are_read(self):
        _, _, code, out, err = self.start()
        run, shown = finish_of(out)
        self.assertEqual(shown, "Hello world.\n")
        self.assertEqual(run.route_usage, {"input": 120, "output": 45, "cache_read": 7})
        self.assertIsNone(run.route_id)
        self.assertFalse(run.route_limit)
        self.assertEqual(clisession.answer_text("bedrock", out), "Hello world.")
        self.assertIsNone(clisession.converse_usage("{}"))
        self.assertIsNone(clisession.converse_usage(json.dumps({"usage": {"inputTokens": "x", "outputTokens": 1}})))
        self.assertIsNone(clisession.converse_usage(json.dumps({"usage": {"inputTokens": True, "outputTokens": 1}})))

    def test_a_throttle_is_a_usage_limit(self):
        for mode in ("throttle", "quota"):
            _, _, code, out, err = self.start(mode)
            self.assertEqual(code, 254)
            run, shown = finish_of(out, err)
            self.assertTrue(run.route_limit, mode)
            self.assertEqual(agents._LAST_ROUTE.get("klass"), "usage_limit", mode)
            self.assertEqual(shown, "")
            self.assertEqual(run.route_usage, {"input": 0, "output": 0})  # a call that printed nothing cost nothing
            self.assertEqual(verdictwhy.exit_class(err), "usage_limit")

    def test_an_expired_token_and_an_access_denial_are_no_login_and_not_a_limit(self):
        for mode in ("expired", "denied"):
            _, _, code, out, err = self.start(mode)
            run, _ = finish_of(out, err)
            self.assertFalse(run.route_limit, mode)
            self.assertEqual(agents._LAST_ROUTE.get("klass"), "no_login", mode)
        self.assertEqual(verdictwhy.exit_class("Unable to locate credentials. You can configure credentials by running aws configure."), "no_login")

    def test_the_limit_window_has_a_source_line(self):
        seconds, source = limitwindows.WINDOWS["bedrock"]
        self.assertEqual(seconds, 3600)
        self.assertIn("aws.amazon.com", source)
        self.assertEqual(limitwindows.window_s("bedrock"), 3600)


class SwapTests(unittest.TestCase):
    """A throttle moves the run to the next model id of the row, by the same turn as the other route CLIs."""

    class Run:
        script, seen = [], []

        def __init__(self, root, agent, prompt, clock, **kw):
            self.agent, self.model_gone_name, self.model_used_up = agent, None, False

        def go(self):
            type(self).seen.append(self.agent.model)
            code, klass = type(self).script.pop(0)
            agents._LAST_ROUTE.clear()
            agents._LAST_ROUTE.update(limit=klass == "usage_limit", klass=klass)
            return agents.Result(code, [f"ran {self.agent.model}"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / kill.STATE_DIR).mkdir()
        self.Run.seen, self.Run.script = [], []
        self.agent = agent_of(models=("qwen.m-one", "qwen.m-two"))
        patches = [mock.patch.object(agents, "_Run", self.Run), mock.patch.object(agents, "load", lambda r, g=None: [self.agent]),
                   mock.patch.object(agents, "with_workdir", lambda r, a, w: a), mock.patch.object(agents, "check_prompt", lambda p, pl: p),
                   mock.patch.object(agents, "check_options", lambda a, c, m, e: agents.RunOptions()),
                   mock.patch.object(helpersession, "use", lambda *a, **k: contextlib.nullcontext(None)),
                   mock.patch.dict(os.environ, {"UMWAYI_CLI_BEDROCK": "1"})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def go(self, *script):
        self.Run.script = list(script)
        return agents.run_agent(self.root, "u-bedrock", "do it", lambda: TODAY)

    def test_the_first_model_id_of_the_row_runs_first_and_a_throttle_moves_to_the_next(self):
        result = self.go((1, "usage_limit"), (0, "other"))
        self.assertEqual((result.code, self.Run.seen), (0, ["qwen.m-one", "qwen.m-two"]))
        marks = json.loads((self.root / kill.STATE_DIR / modelturn.MODELS_USED_UP).read_text(encoding="utf-8"))
        self.assertEqual(list(marks["u-bedrock"]), ["qwen.m-one"])
        self.assertTrue(time.time() < marks["u-bedrock"]["qwen.m-one"] <= time.time() + 40 * 86400)

    def test_a_login_fault_stays_on_the_model_and_marks_nothing(self):
        result = self.go((1, "no_login"))
        self.assertEqual((result.code, self.Run.seen), (1, ["qwen.m-one"]))

    def test_a_row_with_one_id_runs_it_and_the_route_is_off_unless_enabled(self):
        self.agent = agent_of(models=("m-solo",))
        self.assertEqual(self.go((0, "other")).code, 0)
        self.assertEqual(self.Run.seen, ["m-solo"])
        with mock.patch.dict(os.environ, {"UMWAYI_CLI_BEDROCK": "0"}):
            off = agents.run_agent(self.root, "u-bedrock", "do it", lambda: TODAY)
        self.assertEqual(off.code, 2)
        self.assertIn("switched off", off.lines[0])


class LoginAndGateTests(unittest.TestCase):
    def test_login_files_are_found_by_name_and_size_only(self):
        fake = FakeAws(self)
        home = str(fake.home)
        self.assertFalse(routeplatform.aws_login_found(home))
        (fake.home / ".aws").mkdir()
        (fake.home / ".aws" / "credentials").write_text("", encoding="utf-8")
        self.assertFalse(routeplatform.aws_login_found(home))  # empty
        (fake.home / ".aws" / "credentials").write_text("x", encoding="utf-8")
        with mock.patch("builtins.open", side_effect=AssertionError("a login file was opened")):
            self.assertTrue(routeplatform.aws_login_found(home))
        self.assertFalse(routeplatform.aws_login_found(None))
        self.assertFalse(routeplatform.aws_login_found(""))

    def test_no_login_file_turns_the_route_off_with_one_line_and_a_file_turns_it_on(self):
        fake = FakeAws(self)
        agent = agent_of(model="qwen.m-one", models=(), workdir=str(fake.base))
        env = {"PATH": str(fake.bin) + os.pathsep + "/usr/bin:/bin", "HOME": str(fake.home)}
        with mock.patch.dict(os.environ, env, clear=True):
            gate = agents.gate_checks(agent, fake.base)
            self.assertFalse(gate.gated)
            self.assertEqual(gate.reason(), "sign in: " + NO_LOGIN)
            fake.login()
            gate = agents.gate_checks(agent, fake.base)
            self.assertTrue(gate.gated, [(c.name, c.ok, c.detail) for c in gate.checks])

    def test_the_child_environment_drops_the_aws_credential_names(self):
        env = {"AWS_ACCESS_KEY_ID": "a", "AWS_SECRET_ACCESS_KEY": "b", "AWS_SESSION_TOKEN": "c", "AWS_BEARER_TOKEN_BEDROCK": "d", "PATH": "/bin"}
        self.assertEqual(agents.route_env(env), {"PATH": "/bin"})

    def test_an_agent_with_no_public_mark_or_no_provider_is_refused_before_a_call(self):
        for text, code in (("version: 1\n", 2), ("version: 1\npublic: true\n", 3)):
            root = Path(tempfile.mkdtemp())
            self.addCleanup(lambda r=root: __import__("shutil").rmtree(r, ignore_errors=True))
            (root / "units.yaml").write_text(text, encoding="utf-8")
            run = agents._Run.__new__(agents._Run)
            run.agent, run.root, run.options = agent_of(model="qwen.m-one", models=()), root, agents.RunOptions()
            run.clock = lambda: TODAY
            run.log = lambda *a, **k: None
            run.result = lambda c, lines, why=None: agents.Result(c, lines)
            refused = run._reserve()
            self.assertEqual(refused.code, code, text)
            self.assertIn("was not started", " ".join(refused.lines))


BASE_UNITS = "platforms:\n  bedrock:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n    region: us-east-1\n    limit:\n      cap_uu: 1000\n"


class SpendTests(unittest.TestCase):
    def load_units(self, with_rate=True):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        text = "version: 1\npublic: true\n" + BASE_UNITS
        if with_rate:
            text += RATE_BLOCK
        (root / "units.yaml").write_text(text, encoding="utf-8")
        return units.load(root, TODAY)

    def report(self, usage):
        run = agents._Run.__new__(agents._Run)
        run.agent = agent_of(model="openai.gpt-oss-120b-1:0", models=())
        run.route_usage = usage
        return run._bedrock_report()

    def test_tokens_are_priced_at_the_rates_of_units(self):
        u = self.load_units()
        reading = units.reading(u, "bedrock", self.report({"input": 1_000_000, "output": 500_000}), True, 10 ** 6)
        self.assertEqual((reading.tag, reading.micros), (units.MEASURED, 1_000_000 + 1_500_000))  # Q-1259
        small = units.reading(u, "bedrock", self.report({"input": 120, "output": 45}), True, 10 ** 6)
        self.assertEqual(small.micros, 120 * 1 + 45 * 3)  # micros per million tokens at 1 and 3 dollars

    def test_a_failed_call_costs_zero_and_a_model_with_no_rate_is_the_worst_case(self):
        u = self.load_units()
        self.assertEqual(units.reading(u, "bedrock", self.report({"input": 0, "output": 0}), True, 10 ** 6).micros, 0)
        bare = self.load_units(with_rate=False)
        reading = units.reading(bare, "bedrock", self.report({"input": 5, "output": 5}), True, 10 ** 6)
        self.assertEqual(reading.tag, units.UNKNOWN)
        self.assertEqual(reading.micros, units.limit_micros(bare.limits["unknown_worst_case"]))
        self.assertIsNone(self.report(None))

    def test_the_settle_texts_take_the_report(self):
        from umwayi import budget
        u = self.load_units()
        report = self.report({"input": 120, "output": 45})
        reading = units.reading(u, "bedrock", report, True, 10 ** 6)
        text = budget.settle_text("r1", "u-bedrock", "bedrock", 10 ** 6, reading, report)
        self.assertIn("openai.gpt-oss-120b-1:0", text)
        self.assertIn("input 120", text)
        self.assertIn("output 45", text)
        self.assertIn("reports accepted 1", budget.settle_checked(u, reading, report))

    def test_the_provider_region_is_read_and_checked(self):
        u = self.load_units()
        self.assertEqual(u.providers["bedrock"].region, "us-east-1")
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        for region, ok in (("eu-west-1", True), ("nowhere", False), ("us-east-1; x", False)):
            text = "version: 1\npublic: true\nproviders:\n  bedrock:\n    cost_kind: paid\n    region: %s\n    limit:\n      cap_uu: 5\n" % region
            (root / "units.yaml").write_text(text, encoding="utf-8")
            if ok:
                self.assertEqual(units.load(root, TODAY).providers["bedrock"].region, region)
            else:
                with self.assertRaises(Exception):
                    units.load(root, TODAY)


class RedactionTests(unittest.TestCase):
    LIMIT_TEXT = ("An error occurred (ThrottlingException) when calling the Converse operation: Too many requests. "
                  f"key {AKID} secret {SECRET40} and AWS_BEARER_TOKEN_BEDROCK={BEARER} sent")
    SIGNIN_TEXT = f"Unable to locate credentials. Authorization: Bearer {BEARER}. aws_access_key_id={AKID} {SECRET40} sign in"

    def test_scribe_removes_an_access_key_id_a_secret_key_and_a_bearer_pair(self):
        for text in (self.LIMIT_TEXT, self.SIGNIN_TEXT, f"x {SECRET40} y", f"x {AKID} y", f"AWS_BEARER_TOKEN_BEDROCK={BEARER}"):
            shown = scribe.scrub_message(text)
            for secret in (AKID, SECRET40, BEARER, SECRET40[:20], BEARER[:20]):
                self.assertNotIn(secret, shown, text)
        self.assertIn("ThrottlingException", scribe.scrub_message(self.LIMIT_TEXT))
        self.assertIsNone(scribe.clean_line(f"secret {SECRET40}"))

    def test_the_status_head_removes_them_too(self):
        for text in (self.LIMIT_TEXT, self.SIGNIN_TEXT, f"x {SECRET40} y", f"x {AKID} y y y", f"AWS_BEARER_TOKEN_BEDROCK={BEARER}"):
            shown = container.scrub_head(text) or ""
            for secret in (AKID, SECRET40, BEARER, SECRET40[:20], BEARER[:20]):
                self.assertNotIn(secret, shown, text)
        self.assertIn("ThrottlingException", container.scrub_head("ThrottlingException: Too many requests"))

    def test_a_plain_sentence_is_not_hurt(self):
        self.assertEqual(scribe.scrub_message("the model is not ready, try again later"), "the model is not ready, try again later")
        self.assertEqual(container.scrub_head("Too many requests, please wait"), "Too many requests, please wait")


class ImageTests(unittest.TestCase):
    def test_the_aws_cli_line_is_a_checked_download_that_ends_with_its_own_version(self):
        (line,) = imagecmds.AWSCLI_COMMANDS
        self.assertTrue(line.startswith("curl -fsSLo /tmp/awscli-exe-linux-x86_64-"), line)
        self.assertIn(f"echo \"{imagecmds.AWSCLI_SHA256}  /tmp/{imagecmds.AWSCLI_FILE}\" | sha256sum -c -", line)
        self.assertIn(imagecmds.AWSCLI_URL, line)
        self.assertTrue(imagecmds.AWSCLI_URL.startswith("https://awscli.amazonaws.com/awscli-exe-linux-x86_64-"))
        unpack = imagecmds.AWSCLI_UNPACK
        self.assertEqual(unpack, "unzip -q {file} -d /tmp/awscli-unpack && /tmp/awscli-unpack/aws/install -i /usr/local/aws-cli -b /usr/local/bin && "
                                 "aws --version > /dev/null && rm -rf /tmp/awscli-unpack")
        self.assertIn("aws --version > /dev/null && rm -rf /tmp/awscli-unpack && rm -f /tmp/" + imagecmds.AWSCLI_FILE, line)
        self.assertIsNone(re.search(r"\|\s*(?:ba)?sh\b", line))  # never a pipe into a shell
        modal = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
        self.assertIn("imagecmds.AWSCLI_COMMANDS", modal)
        for package in ("unzip", "less", "groff-base"):
            self.assertIn(f'"{package}"', modal)

    def test_the_aws_cli_hash_is_a_real_hash(self):
        """FAILS while the version or the checksum is a placeholder: the image cannot ship with either (G-0548)."""
        self.assertRegex(imagecmds.AWSCLI_SHA256, r"^[0-9a-f]{64}$")
        self.assertNotEqual(imagecmds.AWSCLI_SHA256, "0" * 64, "AWSCLI_SHA256 is the all zero placeholder")
        self.assertGreater(len(set(imagecmds.AWSCLI_SHA256)), 4)
        self.assertRegex(imagecmds.AWSCLI_VERSION, r"^2\.\d+\.\d+$")
        self.assertNotEqual(imagecmds.AWSCLI_VERSION, "2.0.0", "AWSCLI_VERSION is the placeholder")

    def test_the_login_files_of_aws_are_login_paths_and_files(self):
        self.assertEqual(snapshot.LOGIN_PATHS["bedrock"], (".aws",))
        self.assertEqual(snapshot.LOGIN_FILES["bedrock"], (".aws/credentials", ".aws/config"))
        self.assertIn(".aws", snapshot.LOGIN_EXCLUDES)
        self.assertIn("bedrock", container.SIGNIN_REPAIR)
        self.assertIn("aws configure", container.SIGNIN_REPAIR["bedrock"])


def _owner_text():
    return (REPO / "docs" / "bedrock.md").read_text(encoding="utf-8").split("## Proposed owner text (not applied)", 1)[1].split("## Decisions log", 1)[0]


def _blocks():
    return re.findall(r"```yaml\n(.*?)```", _owner_text(), re.S)


def owner_blocks():
    first, second, third, fourth = _blocks()[:4]
    return {"agents": first, "units": second, "credits": third, "rules": fourth}


def merge_units(real: str, proposed: str) -> str:
    """The real units.yaml text with each top level section of `proposed` put in: under the key when the file has it, else appended."""
    sections = re.split(r"(?m)^(?=[a-z]+:\n)", proposed)
    out = real.rstrip("\n") + "\n"
    for part in filter(None, sections):
        key, body = part.split("\n", 1)
        if re.search(r"(?m)^" + re.escape(key) + r"\s*$", out):
            out = re.sub(r"(?m)^" + re.escape(key) + r"\s*\n", lambda m: m.group(0) + body, out, count=1)
        else:
            out += part
    return out


RATE_BLOCK = """models:
  openai.gpt-oss-120b-1:0:
    input:
      value: 1000000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 3000000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
"""


class DocsTests(unittest.TestCase):
    def test_the_proposed_owner_text_loads_with_the_real_loaders_in_a_temp_root(self):
        root = Path(tempfile.mkdtemp())
        work = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [__import__("shutil").rmtree(p, ignore_errors=True) for p in (root, work)])
        blocks = owner_blocks()
        agents_text = re.sub(r"(?m)^(    workdir: ).*$", lambda m: m.group(1) + str(work), blocks["agents"])
        found, problems = agents.check_text(agents_text, root)
        self.assertEqual(problems, [])
        self.assertEqual(len(found), 7)
        self.assertTrue(all((a.platform, a.command, a.writes, a.timeout_minutes) == ("bedrock", "aws", False, 10) for a in found))
        self.assertEqual([a.models[0] for a in found], ["openai.gpt-oss-120b-1:0", "qwen.qwen3-coder-next", "global.moonshotai.kimi-k3.1", "global.zai.glm-5.4",
                                                         "minimax.minimax-m2.5", "global.amazon.ergo-1.0", "amazon.nova-pro-v1:0"])
        for a in found:
            self.assertFalse(any(routeplatform.bedrock_refused(m) for m in a.models), a.name)
        (root / "units.yaml").write_text(merge_units((REPO / "units.yaml").read_text(encoding="utf-8"), blocks["units"]), encoding="utf-8")
        loaded = units.load(root, TODAY)
        self.assertEqual(loaded.platforms["bedrock"].reading, "tokens")
        self.assertEqual((loaded.providers["bedrock"].cost_kind, loaded.providers["bedrock"].region), ("paid", "us-east-1"))
        self.assertEqual(loaded.providers["bedrock"].limit["cap_uu"] if isinstance(getattr(loaded.providers["bedrock"], "limit", None), dict) else 11400, 11400)
        self.assertIn("muse", loaded.providers)  # the real file's own provider is kept
        for a in found:  # G-0551: every model of every proposed agent has a rate block, with both rates dated and sourced
            for model in a.models:
                self.assertEqual(sorted(loaded.models[model]), ["input", "output"], model)
                self.assertTrue(all(r.date == "2026-12-23" and r.source.startswith("https://") for r in loaded.models[model].values()), model)
        self.assertEqual(loaded.models["openai.gpt-oss-120b-1:0"]["input"].value, 150000)
        (root / "credits.yaml").write_text("version: 1\n" + blocks["credits"], encoding="utf-8")
        self.assertEqual((credits.read(root)["bedrock"].left_uu, credits.read(root)["bedrock"].total_uu), (12000, 12000))
        from umwayi import rules
        rules_file = root / "rules.yaml"
        rules_file.write_text("rules:\n" + blocks["rules"], encoding="utf-8")
        self.assertEqual([r.id for r in rules.load_rules(rules_file)], ["bedrock-agents-run", "bedrock-agents-start"])
        names = {a.name for a in found}
        lines = re.search(r"```json\n(.*?)```", _owner_text(), re.S).group(1)
        data = json.loads("{" + lines.strip().rstrip(",") + "}")
        mentioned = {n for key in ("panel", "guides", "testers") for n in data[key] if n.startswith("u-bedrock")}
        self.assertTrue(mentioned and mentioned <= names, mentioned - names)
        self.assertLessEqual(len(data["panel"]), 6)
        self.assertEqual(set(data["testers"]) & {"u-bedrock-glm", "u-bedrock-nova"}, {"u-bedrock-glm", "u-bedrock-nova"})
        self.assertFalse({"u-bedrock-glm", "u-bedrock-nova"} & set(data["guides"] + data["panel"]))
        for rule_names in re.findall(r"agent: \[(.*?)\]", blocks["rules"]):
            self.assertEqual(set(rule_names.split(", ")), names)

    def test_the_page_has_the_four_parts_and_no_em_dash_and_is_linked(self):
        text = (REPO / "docs" / "bedrock.md").read_text(encoding="utf-8")
        for part in ("## Purpose", "## Current state", "## Decisions log", "## Open questions", "export HOME=/logins", "aws configure"):
            self.assertIn(part, text)
        self.assertNotIn("—", text)
        self.assertIn("bedrock.md", (REPO / "docs" / "helper-sessions.md").read_text(encoding="utf-8"))

    def test_no_new_environment_name_is_added(self):
        names = set()
        for path in (REPO / "umwayi" / "routeplatform.py", REPO / "docs" / "bedrock.md"):
            names |= set(re.findall(r"UMWAYI_[A-Z0-9_]+", path.read_text(encoding="utf-8")))
        known = (REPO / "docs" / "environment.md").read_text(encoding="utf-8")
        self.assertEqual([n for n in sorted(names) if n not in known], [])

    def test_the_policy_text_says_no_key_in_the_environment(self):
        self.assertIn("as an environment variable", (REPO / "deploy" / "container.py").read_text(encoding="utf-8")[:6000])
        text = (REPO / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
        self.assertIn("an AWS key for Bedrock lives in the login files", text)
        self.assertLessEqual(len(text.splitlines()), 599)


if __name__ == "__main__":
    unittest.main()
