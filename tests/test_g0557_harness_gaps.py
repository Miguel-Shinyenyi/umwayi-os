"""G-0557: the gaps of the two Bedrock harness routes (OpenCode `bedrock-opencode`, Aider `bedrock-aider`), with real code in a temp root.
(a) the 5 percent stop counts the spend of both harnesses, (b) the public root check applies to both, (c) the Aider route starts from an agent row,
(d) the shell deny of OpenCode and the credential scan of every harness log. No network, no AWS call, no real harness; a fake aider script."""
from __future__ import annotations

import fnmatch
import io
import json
import os
import shutil
import stat
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest import mock

from umwayi import agents, aiderbedrock, bedrockgate, budget, clienable, credits, harnesstest, logbook, needsyou, routeplatform, units

TODAY = "2026-12-24"
KEY_ID = "AKIA" + "ABCDEFGHIJKLMNOP"  # two parts: no key shaped text is stored whole
QWEN, GPTOSS = "qwen.qwen3-coder-next", "openai.gpt-oss-120b-1:0"
UNITS = ("version: 1\npublic: true\nplatforms:\n  opencode:\n    reading: tokens\n  bedrock-aider:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n"
         "    region: us-east-1\n    limit:\n      cap_uu: 11400\n")


def agents_text(work, aider_writes=True):
    return (f"agents:\n  - name: u-bedrock-opencode-qwen\n    platform: opencode\n    command: opencode\n    workdir: {work}\n    provider: amazon-bedrock\n"
            f"    model: amazon-bedrock/{QWEN}\n  - name: u-free-opencode\n    platform: opencode\n    command: opencode\n    workdir: {work}\n    provider: opencode\n    model: opencode/big-pickle\n"
            f"  - name: u-bedrock-aider-qwen\n    platform: bedrock-aider\n    command: aider\n    workdir: {work}\n" + ("    writes: true\n" if aider_writes else "")
            + f"    models: [{QWEN}, {GPTOSS}]\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.root, self.work = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [shutil.rmtree(p, ignore_errors=True) for p in (self.root, self.work)])
        (self.root / "units.yaml").write_text(UNITS, encoding="utf-8")
        (self.root / "agents.yaml").write_text(agents_text(self.work), encoding="utf-8")
        self.n = 0

    def credits(self, body="    total_uu: 12000\n    read: 2026-12-23\n"):
        (self.root / "credits.yaml").write_text(f"version: 1\ncredits:\n  bedrock:\n{body}", encoding="utf-8")

    def spend(self, agent, platform, uu, day=TODAY):
        self.n += 1
        logbook.append(self.root, budget.entry(day, budget.reserve_text(f"{self.n:016x}", agent, platform, uu * units.MICROS_PER_UU), "x", "x"))

    def status(self):
        return bedrockgate.status(credits.read(self.root), budget.read_ledger(self.root), TODAY, budget.harness_names(self.root))

    def run_of(self, name):
        run = agents._Run.__new__(agents._Run)
        run.agent, run.root, run.options = agents.find(agents.load(self.root), name), self.root, agents.RunOptions()
        run.clock = lambda: TODAY
        run.log = lambda *a, **k: None
        run.result = lambda c, lines, why=None: agents.Result(c, lines)
        return run


class SpendOfBothHarnessesTests(Base):
    def test_each_harness_spend_lowers_the_credits_left_and_a_free_opencode_row_does_not(self):
        self.credits()
        self.assertEqual(self.status(), (12000, 12000))
        self.spend("u-free-opencode", "opencode", 3000)  # an OpenCode row on a free provider is not Bedrock spend
        self.assertEqual(self.status(), (12000, 12000))
        self.spend("u-bedrock-opencode-qwen", "opencode", 2000)
        self.assertEqual(self.status(), (10000, 12000))
        self.spend("u-bedrock-aider-qwen", "bedrock-aider", 3000)
        self.assertEqual(self.status(), (7000, 12000))
        self.assertNotEqual(bedrockgate.status(credits.read(self.root), budget.read_ledger(self.root), TODAY), self.status())  # without the names OpenCode is missed

    def test_the_stop_trips_at_or_under_five_percent_with_the_spend_of_both(self):
        self.credits()
        self.spend("u-bedrock-opencode-qwen", "opencode", 5000)
        self.spend("u-bedrock-aider-qwen", "bedrock-aider", 6400)
        left, total = self.status()
        self.assertEqual((left, total), (600, 12000))
        names = budget.harness_names(self.root)
        self.assertEqual(bedrockgate.check(credits.read(self.root), budget.read_ledger(self.root), TODAY, names),
                         "Bedrock: stop, 5 percent of the credits is left (left 600 UU of 12000)")

    def test_one_uu_above_the_stop_runs(self):
        self.credits()
        self.spend("u-bedrock-opencode-qwen", "opencode", 5000)
        self.spend("u-bedrock-aider-qwen", "bedrock-aider", 6399)
        self.assertEqual(self.status()[0], 601)
        self.assertIsNone(bedrockgate.check(credits.read(self.root), budget.read_ledger(self.root), TODAY, budget.harness_names(self.root)))

    def test_budget_status_shows_the_credits_with_both(self):
        self.credits()
        self.spend("u-bedrock-opencode-qwen", "opencode", 5000)
        self.spend("u-bedrock-aider-qwen", "bedrock-aider", 6400)
        code, lines = budget.status(self.root, TODAY, TODAY)
        text = "\n".join(lines)
        self.assertEqual(code, 0, text)
        self.assertIn("credits bedrock: 600 UU left of 12000", text)
        self.assertIn("Bedrock: stop, 5 percent of the credits is left (left 600 UU of 12000)", text)

    def test_the_gate_of_a_start_refuses_each_harness_row_with_the_spend_of_both(self):
        self.credits()
        self.spend("u-bedrock-opencode-qwen", "opencode", 5000)
        self.spend("u-bedrock-aider-qwen", "bedrock-aider", 6400)
        for name in ("u-bedrock-opencode-qwen", "u-bedrock-aider-qwen"):
            refused = self.run_of(name)._reserve()
            self.assertIsNotNone(refused, name)
            self.assertEqual(refused.code, 2, name)
            self.assertIn("Bedrock: stop, 5 percent of the credits is left (left 600 UU of 12000)", " ".join(refused.lines))
        free = self.run_of("u-free-opencode")._reserve()  # a free row is not held by the Bedrock stop
        self.assertFalse(free is not None and "Bedrock:" in " ".join(free.lines))

    def test_an_unreadable_agents_file_gives_no_names_and_does_not_raise(self):
        (self.root / "agents.yaml").write_text("agents: [", encoding="utf-8")
        self.assertEqual(budget.harness_names(self.root), frozenset())


class PublicRootTests(Base):
    def refused(self, name, units_text):
        (self.root / "units.yaml").write_text(units_text, encoding="utf-8")
        self.credits()
        return self.run_of(name)._reserve()

    def test_both_harness_routes_refuse_a_root_that_is_not_public(self):
        for name in ("u-bedrock-opencode-qwen", "u-bedrock-aider-qwen"):
            refused = self.refused(name, UNITS.replace("public: true\n", ""))
            self.assertEqual(refused.code, 2, name)
            self.assertIn(agents.PRIVATE_REPO_NAMED, " ".join(refused.lines))
            self.assertIn("was not started", " ".join(refused.lines))

    def test_both_harness_routes_refuse_a_public_root_with_no_bedrock_provider(self):
        for name in ("u-bedrock-opencode-qwen", "u-bedrock-aider-qwen"):
            refused = self.refused(name, "version: 1\npublic: true\n")
            self.assertEqual(refused.code, 3, name)
            self.assertIn("provider_unknown", " ".join(refused.lines))

    def test_a_free_opencode_row_is_not_held_to_the_bedrock_check(self):
        refused = self.refused("u-free-opencode", "version: 1\npublic: true\n")
        self.assertFalse(refused is not None and "provider_unknown" in " ".join(refused.lines))
        self.assertTrue(agents.is_bedrock_route(agents.find(agents.load(self.root), "u-bedrock-aider-qwen")))
        self.assertFalse(agents.is_bedrock_route(agents.find(agents.load(self.root), "u-free-opencode")))


class AiderRowTests(Base):
    def check(self, extra="", writes=True, model_line=None):
        text = (f"agents:\n  - name: u-bedrock-aider-qwen\n    platform: bedrock-aider\n    command: aider\n    workdir: {self.work}\n"
                + ("    writes: true\n" if writes else "") + (f"    models: [{QWEN}]\n" if model_line is None else model_line) + extra)
        return agents.check_text(text, self.root)

    def test_a_row_with_one_or_two_listed_ids_and_writes_is_valid(self):
        found, problems = self.check()
        self.assertEqual(problems, [])
        self.assertEqual(found[0].models, (QWEN,))
        self.assertEqual(self.check(model_line=f"    models: [{GPTOSS}, {QWEN}]\n")[1], [])

    def test_a_reader_row_no_model_an_anthropic_id_and_an_unlisted_id_are_refused(self):
        self.assertTrue(any(aiderbedrock.BUILDER_ONLY_LINE in str(p) for p in self.check(writes=False)[1]))
        self.assertTrue(any("models is required" in str(p) for p in self.check(model_line="")[1]))
        self.assertTrue(any(routeplatform.BEDROCK_ANTHROPIC_LINE in str(p) for p in self.check(model_line="    models: [us.anthropic.claude-haiku]\n")[1]))
        self.assertTrue(any(aiderbedrock.NO_MODEL_LINE in str(p) for p in self.check(model_line="    models: [amazon.nova-pro-v1:0]\n")[1]))

    def test_the_route_is_a_trial_builder_only_route(self):
        self.assertEqual(routeplatform.status("bedrock-aider"), "trial")
        self.assertTrue(routeplatform.is_startable("bedrock-aider"))
        self.assertIsNotNone(routeplatform.reader_refusal("bedrock-aider"))
        self.assertIn("bedrock-aider", routeplatform.FILE_PROMPT)
        self.assertEqual(routeplatform.status("bedrock-opencode"), "refused")  # a switch word, not a platform

    def test_the_builder_draw_asks_the_switch_and_a_switched_off_row_is_not_drawn(self):
        a = agents.find(agents.load(self.root), "u-bedrock-aider-qwen")
        o = agents.find(agents.load(self.root), "u-bedrock-opencode-qwen")
        f = agents.find(agents.load(self.root), "u-free-opencode")
        with mock.patch.dict(os.environ, {"UMWAYI_CLI_BEDROCK_AIDER": "0", "UMWAYI_CLI_BEDROCK_OPENCODE": "0"}):
            self.assertFalse(clienable.agent_is_on(a.platform, None, a.provider))
            self.assertFalse(clienable.agent_is_on(o.platform, None, o.provider))
            self.assertTrue(clienable.agent_is_on(f.platform, None, f.provider))
            from deploy import shadow
            self.assertEqual(shadow.switched_off(self.root, [a.name, o.name, f.name]), {a.name, o.name})
        with mock.patch.dict(os.environ, {"UMWAYI_CLI_BEDROCK_AIDER": "1", "UMWAYI_CLI_BEDROCK_OPENCODE": "1"}):
            self.assertEqual(shadow.switched_off(self.root, [a.name, o.name, f.name]), set())

    def test_needsyou_asks_the_switch_with_the_provider(self):
        self.assertEqual(needsyou._providers(self.root)["u-bedrock-opencode-qwen"], "amazon-bedrock")
        self.assertEqual(needsyou._providers(self.root)["u-free-opencode"], "opencode")
        src = Path(needsyou.__file__).read_text(encoding="utf-8")
        self.assertIn("agent_is_on(plat, environ, providers.get(name))", src)


class FakeAider:
    """A fake `aider` program: a shell script that writes the words and the environment NAMES it got and prints what the test says."""

    def __init__(self, test, output):
        self.dir = Path(tempfile.mkdtemp())
        test.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.exe, self.argv_file, self.env_file, self.prompt_file = self.dir / "aider", self.dir / "argv.txt", self.dir / "env.txt", self.dir / "prompt.txt"
        (self.dir / "out.txt").write_text(output, encoding="utf-8")
        self.exe.write_text("#!/bin/sh\nfor a in \"$@\"; do printf '%s\\n' \"$a\"; done > " + str(self.argv_file) + "\nenv | cut -d= -f1 | sort > " + str(self.env_file)
                            + "\nwhile [ $# -gt 0 ]; do if [ \"$1\" = --message-file ]; then cp \"$2\" " + str(self.prompt_file) + "; fi; shift; done\n"
                            "cat " + str(self.dir / "out.txt") + "\n", encoding="utf-8")
        self.exe.chmod(0o700)


class AiderRunTests(Base):
    PROMPT = "fix the bug in util.py, then stop. SENTINEL-PROMPT-TEXT"

    def setUp(self):
        super().setUp()
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        (self.home / ".aws").mkdir()  # an empty folder: the route reads the NAME only, no file of it is opened by the code under test
        p = mock.patch.dict(os.environ, {"HOME": str(self.home), "UMWAYI_CLI_BEDROCK_AIDER": "1", "AWS_SECRET_ACCESS_KEY": "x" * 40, "AWS_ACCESS_KEY_ID": KEY_ID,
                                         "AWS_PROFILE": "parent-profile",
                                         "UMWAYI_BEDROCK_PROXY_URL": "http://127.0.0.1:41234", "UMWAYI_BEDROCK_PROXY_TOKEN": "T" * 24})
        p.start()
        self.addCleanup(p.stop)

    def started(self, output):
        """Run `_prepare_bedrock`, `build_argv`, `_start`, the drain and `_route_finish` and `_end` of one Aider row against the fake program."""
        fake = FakeAider(self, output)
        run = self.run_of("u-bedrock-aider-qwen")
        run.mode, run.prompt, run.budget, run.session, run.worktree = agents.RUN, self.PROMPT, {"units": units.load(self.root, TODAY), "run": "0" * 16, "receiver": None}, None, None
        run.agent = agents.replace(run.agent, model=QWEN, models=(GPTOSS,))
        run.out, run.scope_file, run.task_id = None, None, None
        stack = ExitStack()
        self.addCleanup(stack.close)
        bedrock = run._prepare_bedrock(stack)
        self.assertNotIsInstance(bedrock, str, bedrock)
        argv, stdin = agents.build_argv(run.agent, agents.RUN, str(fake.exe), self.root, "python3", prompt=self.PROMPT, bedrock=bedrock)
        run.proc = None
        with redirect_stdout(io.StringIO()) as shown:
            run._start(argv, str(self.work), stdin)
            code = run.proc.wait(timeout=20)
            run._muse_join()
            run._route_finish()
            run.started = __import__("time").monotonic()
            result = run._end(code)
        return fake, run, argv, bedrock, result, shown.getvalue()

    def test_the_prompt_is_in_the_private_file_only_and_the_environment_is_the_short_list(self):
        fake, run, argv, bedrock, result, shown = self.started("Tokens: 1.2k sent, 300 received.\nApplied edit to util.py\n")
        prompt_path, region, profile = bedrock
        self.assertEqual(stat.S_IMODE(os.stat(prompt_path).st_mode), 0o600)
        self.assertNotIn("SENTINEL-PROMPT-TEXT", " ".join(argv))
        self.assertIn("SENTINEL-PROMPT-TEXT", fake.prompt_file.read_text(encoding="utf-8"))  # the program read the file the list names
        self.assertEqual(argv, aiderbedrock.argv(str(fake.exe), os.path.dirname(prompt_path), QWEN))
        names = set(fake.env_file.read_text(encoding="utf-8").split())
        self.assertLessEqual(names - {"PWD", "SHLVL", "_", "OLDPWD"}, set(aiderbedrock.ENV_FIXED) | {"HOME", "TMPDIR", "AWS_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "UMWAYI_PROXY_TOKEN",
                                                                                      "AWS_ENDPOINT_URL_BEDROCK_RUNTIME", "AWS_BEDROCK_RUNTIME_ENDPOINT"})
        for bad in ("AWS_PROFILE", "AWS_SESSION_TOKEN", "AWS_SHARED_CREDENTIALS_FILE"):  # G-0560: the parent's profile does not pass; the two key names hold only the dummy words
            self.assertNotIn(bad, names)
        self.assertEqual(result.code, 0, result.lines)

    def test_the_usage_is_read_from_the_tokens_line_and_priced_like_the_text_route(self):
        fake, run, argv, bedrock, result, shown = self.started("Tokens: 1.2k sent, 300 received.\n")
        self.assertEqual(run.route_usage, {"input": 1250, "output": 300})
        report = run._bedrock_report()
        self.assertEqual(report["tokens"], {(QWEN, "input"): 1250, (QWEN, "output"): 300})
        self.assertIn("Tokens: 1.2k sent", shown)  # the scrubbed output is the log of the run

    def test_no_tokens_line_with_text_is_the_worst_case_and_blank_output_costs_nothing(self):
        _, run, *_ = self.started("ThrottlingException: too many requests\n")
        self.assertIsNone(run.route_usage)
        self.assertTrue(run.route_limit)  # the account throttle is a usage limit: the next model is tried
        _, run, *_ = self.started("")
        self.assertEqual(run.route_usage, {"input": 0, "output": 0})

    def test_a_credential_shaped_string_in_the_output_fails_the_run_and_is_never_shown(self):
        fake, run, argv, bedrock, result, shown = self.started(f"Tokens: 1k sent, 100 received.\nkey {KEY_ID}\n")
        self.assertEqual(result.code, 2)
        self.assertIn(harnesstest.CREDENTIAL_LINE, " ".join(result.lines))
        self.assertNotIn(KEY_ID, " ".join(result.lines) + shown)
        self.assertEqual(shown.strip(), "")  # nothing of the output was written

    def test_a_clean_run_passes_with_exit_zero(self):
        *_, clean, _ = self.started("Tokens: 1k sent, 100 received.\nApplied edit to a.py\n")
        self.assertEqual(clean.code, 0)

    def test_the_private_folder_goes_away_with_the_stack(self):
        fake = FakeAider(self, "")
        run = self.run_of("u-bedrock-aider-qwen")
        run.mode, run.prompt, run.budget = agents.RUN, self.PROMPT, {"units": units.load(self.root, TODAY)}
        run.agent = agents.replace(run.agent, model=QWEN)
        stack = ExitStack()
        folder = os.path.dirname(run._prepare_bedrock(stack)[0])
        self.assertTrue(os.path.isdir(folder))
        stack.close()
        self.assertFalse(os.path.exists(folder))
        self.assertTrue((self.home / ".aws").is_dir())  # the real login folder is untouched, and the private HOME never held it (G-0560)

    def test_no_proxy_is_one_fixed_line_and_nothing_is_made(self):
        run = self.run_of("u-bedrock-aider-qwen")
        run.mode, run.prompt, run.budget = agents.RUN, self.PROMPT, {"units": units.load(self.root, TODAY)}
        run.agent = agents.replace(run.agent, model=QWEN)
        stack = ExitStack()
        self.addCleanup(stack.close)
        with mock.patch.dict(os.environ):
            os.environ.pop("UMWAYI_BEDROCK_PROXY_URL"), os.environ.pop("UMWAYI_BEDROCK_PROXY_TOKEN")
            self.assertEqual(run._prepare_bedrock(stack), "Bedrock harness: no credential proxy, run refused")


RATES = """models:
  qwen.qwen3-coder-next:
    input:
      value: 500000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 1200000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
"""


class OpenCodeSpendTests(Base):
    """G-0557: an OpenCode run on Bedrock books tokens at the model rates, never a declared run of the platform `opencode`."""

    def settle(self, usage, platforms="  opencode:\n    reading: runs\n    run_micros:\n      value: 7000000\n      date: 2026-12-23\n      source: owner\n"):
        base = ("version: 1\npublic: true\nplatforms:\n" + platforms + "  bedrock:\n    reading: tokens\nproviders:\n  bedrock:\n    cost_kind: paid\n"
                "    region: us-east-1\n    limit:\n      cap_uu: 11400\n" + RATES)
        (self.root / "units.yaml").write_text(base, encoding="utf-8")
        run = self.run_of("u-bedrock-opencode-qwen")
        run.agent = agents.replace(run.agent, model="amazon-bedrock/" + QWEN)
        run.route_usage, run.proc = usage, object()
        seen = []
        run._budget_log = lambda *a, **k: seen.append(a[0]) or None
        run._broker_end = lambda: False
        run._c2 = lambda: False
        run.signalled = False
        run.budget = {"units": units.load(self.root, TODAY), "run": "0" * 16, "micros": 100 * units.MICROS_PER_UU, "receiver": None}
        result = run._settle(agents.Result(0, []))
        return result, seen[0]

    def test_tokens_are_priced_at_the_model_rates_even_when_units_declares_runs_for_opencode(self):
        result, text = self.settle({"input": 1_000_000, "output": 500_000})
        self.assertIn(f"{500000 + 600000} micros", result.lines[-1])  # 1M input at 0.50 and 0.5M output at 1.20, not the 7.00 of a declared run
        self.assertIn("input 1000000", text)
        self.assertIn(QWEN, text)
        self.assertIn("(bedrock)", text)  # G-0579: the ledger row books under the platform `bedrock`
        self.assertNotIn("(opencode)", text)

    def test_no_platform_row_for_opencode_changes_nothing_and_no_usage_is_the_unknown_worst_case(self):
        result, _ = self.settle({"input": 10, "output": 10}, platforms="")
        self.assertIn(f"{10 * 500000 // 1_000_000 + 10 * 1200000 // 1_000_000} micros", result.lines[-1].replace("declared", ""))
        result, _ = self.settle(None)
        self.assertIn("unknown", result.lines[-1])
        self.assertNotIn("700 UU", result.lines[-1])

    def test_ledger_platform_of_each_row_kind(self):  # G-0579
        names = {n: agents.ledger_platform(agents.find(agents.load(self.root), n)) for n in ("u-bedrock-opencode-qwen", "u-free-opencode")}
        self.assertEqual(names, {"u-bedrock-opencode-qwen": "bedrock", "u-free-opencode": "opencode"})
        self.assertEqual(agents.ledger_platform(mock.Mock(platform="bedrock-aider", provider="amazon-bedrock")), "bedrock-aider")

    def test_a_free_opencode_run_still_books_under_opencode_at_the_declared_run(self):  # G-0579
        (self.root / "units.yaml").write_text(UNITS.replace("  opencode:\n    reading: tokens\n", "  opencode:\n    reading: runs\n    run_micros:\n      value: 1000000\n      date: 2026-12-23\n      source: owner\n"), encoding="utf-8")
        run = self.run_of("u-free-opencode")
        run.proc = object()
        seen = []
        run._budget_log = lambda *a, **k: seen.append(a[0]) or None
        run._broker_end = lambda: False
        run._c2 = lambda: False
        run.signalled = False
        run.budget = {"units": units.load(self.root, TODAY), "run": "1" * 16, "micros": 300 * units.MICROS_PER_UU, "receiver": None}
        result = run._settle(agents.Result(0, []))
        self.assertIn("(opencode)", seen[0])
        self.assertIn("declared", seen[0])
        self.assertIn("100 UU", result.lines[-1])

    def test_no_usage_report_of_a_bedrock_opencode_run_settles_at_the_worst_case_and_says_so(self):  # G-0579
        seen = []
        result = None
        base = self.settle(None)
        result, text = base
        self.assertIn("(bedrock)", text)
        self.assertIn("unknown", result.lines[-1])
        micros = int(result.lines[-1].split("(")[1].split(" micros")[0])
        self.assertGreater(micros, 0)

    def test_the_stop_counts_both_harness_kinds_and_an_older_opencode_row(self):  # G-0579
        self.credits()
        self.spend("u-bedrock-opencode-qwen", "bedrock", 100)
        self.spend("u-aider-x", "bedrock-aider", 200)
        self.spend("u-bedrock-opencode-qwen", "opencode", 300)  # a row booked before G-0579
        self.spend("u-free-opencode", "opencode", 400)
        self.assertEqual(self.status(), (12000 - 600, 12000))

    def test_the_acp_answer_usage_is_read_as_plain_integers_only(self):
        from umwayi import acp
        self.assertEqual(acp._usage_of({"usage": {"inputTokens": 12, "outputTokens": 3}}), (12, 3))
        self.assertEqual(acp._usage_of({"_meta": {"usage": {"inputTokens": 1, "outputTokens": 2}}}), (1, 2))
        for bad in ({}, {"usage": {"inputTokens": "12", "outputTokens": 3}}, {"usage": {"inputTokens": True, "outputTokens": 3}}, {"usage": {"inputTokens": -1, "outputTokens": 3}}):
            self.assertIsNone(acp._usage_of(bad))


class OpenCodeLogTests(Base):
    def test_the_message_stream_of_an_opencode_run_on_bedrock_is_kept_and_a_key_in_it_fails_the_run(self):
        run = self.run_of("u-bedrock-opencode-qwen")
        run.mode, run.prompt = agents.RUN, "go"
        sink = io.StringIO()
        run.out = sink

        class FakeRun:
            mid_line = False
            sid = None
            catalog_notes = ()

            def __init__(self, proc, out=None, **kw):
                self.out = out

            def run(self):
                self.out.write(f"the model said {KEY_ID}\n")
                self.out.flush()
                return ("done", None, [])

        proc = mock.Mock()
        proc.wait.return_value = 0
        run.proc, run.started, run.root = proc, __import__("time").monotonic(), self.root
        run._permission = run._tick = run._opencode_ready = None
        run._track = lambda: None
        with mock.patch.object(agents.acp, "Run", FakeRun), mock.patch.object(agents.opencodesession, "saved_id", lambda *a, **k: None):
            result = run._acp_run()
        self.assertEqual(result.code, 2)
        self.assertIn(harnesstest.CREDENTIAL_LINE, " ".join(result.lines))
        self.assertNotIn(KEY_ID, " ".join(result.lines))
        self.assertIn(KEY_ID, sink.getvalue())  # the tee passes the text on unchanged: the scrub of the screen is the job of scribe, the failure of this run is ours

    def test_a_free_opencode_row_keeps_no_log_and_a_clean_run_passes(self):
        run = self.run_of("u-free-opencode")
        run.mode = agents.RUN
        self.assertIsNone(run._harness_leak())
        run = self.run_of("u-bedrock-opencode-qwen")
        run.mode = agents.RUN
        run._log_tee = harnesstest.LogTee(io.StringIO())
        run._log_tee.write("all well, no key here\n")
        self.assertIsNone(run._harness_leak())
        run._log_tee.write(f"{KEY_ID}\n")
        self.assertEqual(run._harness_leak(), harnesstest.CREDENTIAL_LINE)

    def test_the_tee_keeps_a_bounded_text_and_passes_everything_on(self):
        sink = io.StringIO()
        tee = harnesstest.LogTee(sink)
        tee.write("a" * (harnesstest.LOG_KEEP + 10))
        self.assertEqual(len(tee.text()), harnesstest.LOG_KEEP)
        self.assertEqual(len(sink.getvalue()), harnesstest.LOG_KEEP + 10)
        self.assertIsNone(harnesstest.failure_line("plain", None))
        self.assertNotIn(KEY_ID, harnesstest.CREDENTIAL_LINE)


def decide(permissions, action, line):
    """The decision of a V2 permissions array for one call: the LAST matching entry wins (the default is ask). A glob is matched over the whole line."""
    got = "ask"
    for e in permissions:
        if e["action"] in ("*", action) and fnmatch.fnmatchcase(line, e["resource"]):
            got = e["effect"]
    return got


class ShellDenyTests(unittest.TestCase):
    def config(self, model=QWEN):
        a = agents.Agent(name="u-bedrock-opencode-qwen", platform="opencode", command="opencode", transport="cli", workdir="/tmp/w", provider="amazon-bedrock",
                         model="amazon-bedrock/" + model)
        return json.loads(agents.opencode_inline_config(a, "/tmp/root", "abcdef0123456789abcdef0123456789", "/tmp/canary", "/usr/bin/python3", src="/tmp/src",
                                                       bedrock=(None, None, "http://127.0.0.1:41234/p/" + "T" * 24)))

    def test_the_shell_denies_come_after_the_ask_and_after_any_allow(self):
        p = self.config()["permissions"]
        self.assertEqual(p[0]["effect"], "ask")
        last_allow = max([i for i, e in enumerate(p) if e["effect"] == "allow"], default=-1)
        first_deny = min(i for i, e in enumerate(p) if e["effect"] == "deny")
        self.assertGreater(first_deny, last_allow)  # last match wins: no allow may sit after a deny
        self.assertTrue(all(e["effect"] == "deny" for e in p[1:]))
        shells = [e["resource"] for e in p if e["action"] == "shell"]
        for word in (".aws", "credentials", "/logins", "AWS_", "printenv"):
            self.assertTrue(any(word in r for r in shells), word)
        self.assertIn("env", shells)
        self.assertEqual(p[-2:], [{"action": "webfetch", "effect": "deny", "resource": "*"}, {"action": "external_directory", "effect": "deny", "resource": "*"}])

    def test_the_credential_reads_of_a_shell_are_denied_and_plain_work_is_not(self):
        p = self.config()["permissions"]
        for line in ("cat ~/.aws/credentials", "cat /home/x/.aws/config", "less /logins/bedrock/.aws/credentials", "echo $AWS_SECRET_ACCESS_KEY", "printenv",
                     "printenv AWS_PROFILE", "env", "env | sort", "cd x && env", "ls; env", "echo hi | env", "cat /proc/self/environ", "grep -r credentials .",
                     "git push origin main", "cp a ~/.aws/credentials /tmp/x"):
            self.assertEqual(decide(p, "shell", line), "deny", line)
        for line in ("python3 -m unittest tests.test_x", "git status", "git diff --stat", "ls src", "grep -n foo src/a.py", "sed -n 1,5p README.md"):
            self.assertEqual(decide(p, "shell", line), "ask", line)  # the umwayi hook, not this array, decides these
        self.assertEqual(decide(p, "read", "/home/x/.aws/credentials"), "deny")
        self.assertEqual(decide(p, "read", "src/a.py"), "ask")

    def test_the_config_still_holds_no_secret_and_no_substitution_text(self):
        text = json.dumps(self.config(GPTOSS))
        self.assertNotIn("{env:", text)
        self.assertNotIn("{file:", text)
        self.assertEqual(harnesstest.scan_credentials(text.replace("abcdef0123456789abcdef0123456789", "")), [])


class RenameTests(unittest.TestCase):
    def test_the_switch_names_follow_the_bedrock_first_scheme_and_the_old_names_are_gone(self):
        self.assertIn("bedrock-opencode", clienable.CLIS)
        self.assertIn("bedrock-aider", clienable.CLIS)
        self.assertEqual(clienable.env_name("bedrock-opencode"), "UMWAYI_CLI_BEDROCK_OPENCODE")
        self.assertEqual(clienable.env_name("bedrock-aider"), "UMWAYI_CLI_BEDROCK_AIDER")
        self.assertEqual(clienable.flag_name("bedrock-aider"), "SWITCH_CLI_BEDROCK_AIDER")
        for old in ("opencode" + "-bedrock", "aider" + "-bedrock"):  # the retired names, built in two parts so no old spelling is left to grep
            self.assertNotIn(old, clienable.CLIS)
            self.assertNotIn(old, clienable.DEFAULT_OFF)
        self.assertEqual(clienable.cli_of("bedrock-aider"), "bedrock-aider")
        self.assertEqual(clienable.ROUTE_CLI[("opencode", "amazon-bedrock")], "bedrock-opencode")
        self.assertEqual(bedrockgate.PLATFORMS, ("bedrock", "bedrock-aider"))


class AiderModelsTests(unittest.TestCase):
    def test_aider_takes_the_same_eight_models_as_opencode_and_none_above_the_price_line(self):
        from umwayi import aiderbedrock, agents
        self.assertEqual(set(aiderbedrock.MODELS), set(agents.BEDROCK_OPENCODE_MODELS))
        self.assertEqual(len(aiderbedrock.MODELS), 8)
        for model in ("global.moonshotai.kimi-k3.1", "global.amazon.ergo-1.0", "amazon.nova-pro-v1:0", "qwen.qwen3-32b-v1:0"):
            self.assertEqual(aiderbedrock.model_refused(model), aiderbedrock.NO_MODEL_LINE)
        for model in aiderbedrock.MODELS:
            self.assertIsNone(aiderbedrock.model_refused(model))


if __name__ == "__main__":
    unittest.main()
