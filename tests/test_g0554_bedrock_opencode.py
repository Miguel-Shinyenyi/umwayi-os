"""G-0554: OpenCode as a builder on the Bedrock route, and the shared harness test kit. A fake runner, no network, no AWS call."""
from __future__ import annotations

import json
import unittest

from umwayi import agents, bedrockgate, clienable, harnesstest, routeplatform

KEY_ID = "AKIA" + "ABCDEFGHIJKLMNOP"  # built in two parts: no key shaped text is stored whole
SECRET = "aB3dE5fG7hI9jK1lM3nO5p" + "Q7rS9tU1vW3xY5zAbC"  # 40 characters, mixed case
TOKEN = "abcdef0123456789abcdef0123456789"


def agent(model="amazon-bedrock/qwen.qwen3-coder-next", provider="amazon-bedrock", **kw):
    return agents.Agent(name="u-bedrock-opencode", platform="opencode", command="opencode", transport="cli", workdir="/tmp/w",
                        provider=provider, model=model, **kw)


ENDPOINT = "http://127.0.0.1:41234/p/" + "T" * 24  # G-0560: what proxyaccess.endpoint gives


def config(a=None, **kw):
    kw.setdefault("bedrock", (None, None, ENDPOINT))
    return json.loads(agents.opencode_inline_config(a or agent(), "/tmp/root", TOKEN, "/tmp/canary", "/usr/bin/python3", src="/tmp/src", **kw))


class RouteTests(unittest.TestCase):
    def test_the_route_is_offered_and_other_providers_still_are_not(self):
        self.assertEqual(agents.opencode_route("amazon-bedrock"), ("amazon-bedrock", None))
        with self.assertRaises(agents.OpenCodeRefused):
            agents.opencode_route("anthropic")

    def test_both_models_make_a_config_with_the_proxy_endpoint_and_region_in_the_settings(self):
        for m in agents.BEDROCK_OPENCODE_MODELS:
            c = config(agent(model="amazon-bedrock/" + m), bedrock=("us-west-2", "umwayi-os", ENDPOINT))
            self.assertEqual(c["model"], "amazon-bedrock/" + m)
            self.assertEqual(c["providers"]["amazon-bedrock"]["settings"], {"baseURL": ENDPOINT, "region": "us-west-2"})  # G-0560: no profile
            self.assertIn({"action": "provider.use", "resource": "amazon-bedrock", "effect": "allow"}, c["policies"])
            self.assertIn({"action": "integration.use", "resource": "amazon-bedrock", "effect": "allow"}, c["policies"])

    def test_the_region_defaults_and_no_proxy_endpoint_is_refused(self):
        self.assertEqual(config()["providers"]["amazon-bedrock"]["settings"], {"baseURL": ENDPOINT, "region": routeplatform.BEDROCK_REGION})
        for bad in (None, "", "http://example.com/p/" + "T" * 24, "http://127.0.0.1:41234", "http://127.0.0.1:41234/p/short"):
            with self.assertRaises(agents.OpenCodeRefused, msg=bad) as cm:  # G-0560: never a fallback to a profile or a login folder
                config(bedrock=("us-east-1", "umwayi-os", bad))
            self.assertIn("Bedrock harness: no credential proxy, run refused", str(cm.exception))

    def test_no_anthropic_or_claude_id_is_ever_accepted(self):
        for m in ("anthropic.claude-3-5-sonnet-20241022-v2:0", "us.anthropic.claude-sonnet-4", "claude-3", "global.anthropic.claude-opus-4-1", "Anthropic.X", "qwen.claude-x"):
            with self.assertRaises(agents.OpenCodeRefused, msg=m):
                config(agent(model="amazon-bedrock/" + m))
            self.assertEqual(agents.bedrock_opencode_refused(m), routeplatform.BEDROCK_ANTHROPIC_LINE)
            self.assertEqual(agents.bedrock_opencode_refused("amazon-bedrock/" + m), routeplatform.BEDROCK_ANTHROPIC_LINE)

    ELEVEN = ("openai.gpt-oss-20b-1:0", "openai.gpt-oss-120b-1:0", "qwen.qwen3-coder-next", "qwen.qwen3-next-80b-a3b", "minimax.minimax-m2.5",
              "amazon.nova-lite-v1:0", "amazon.nova-micro-v1:0", "global.amazon.nova-2-lite-v1:0")
    TOO_DEAR = {"global.moonshotai.kimi-k3.1": 20.00, "global.amazon.ergo-1.0": 3.00, "amazon.nova-pro-v1:0": 3.20}

    def test_the_eight_ids_pass_and_the_dear_ones_and_the_qwen_32b_id_are_refused_with_fixed_lines(self):  # G-0557
        self.assertEqual(agents.BEDROCK_OPENCODE_MODELS, self.ELEVEN)
        for m in self.ELEVEN:
            self.assertIsNone(agents.bedrock_opencode_refused(m), m)
            self.assertIsNone(agents.bedrock_opencode_refused("amazon-bedrock/" + m), m)
            self.assertEqual(config(agent(model="amazon-bedrock/" + m))["model"], "amazon-bedrock/" + m)
        for m in self.TOO_DEAR:  # they passed the file task, the owner's price rule takes them out
            for name in (m, "amazon-bedrock/" + m):
                self.assertEqual(agents.bedrock_opencode_refused(name), "OpenCode Bedrock: model costs more than US$2.50 per 1M output tokens")
            with self.assertRaises(agents.OpenCodeRefused):
                config(agent(model="amazon-bedrock/" + m))
        for m in ("qwen.qwen3-32b-v1:0", "amazon-bedrock/qwen.qwen3-32b-v1:0"):
            line = agents.bedrock_opencode_refused(m)
            self.assertEqual(line, agents.BEDROCK_OPENCODE_NO_TOOLS_LINE)
            self.assertIn("no tool use through Converse", line)
        with self.assertRaises(agents.OpenCodeRefused):
            config(agent(model="amazon-bedrock/qwen.qwen3-32b-v1:0"))

    def test_the_price_rule_holds_for_every_listed_id_with_a_proposed_rate_row(self):
        """Output price at most US$2.50 per 1M tokens, read from the rate rows proposed in docs/bedrock.md (nova-lite has none there)."""
        import re
        from pathlib import Path
        rows, cur, kind = {}, None, None
        for line in (Path(__file__).resolve().parent.parent / "docs" / "bedrock.md").read_text(encoding="utf-8").splitlines():
            m = re.match(r"^  ([a-z][\w.:-]*):$", line)
            if m:
                cur = m.group(1)
            m = re.match(r"^    (input|output):", line)
            if m:
                kind = m.group(1)
            m = re.match(r"^      value: (\d+)", line)
            if m and kind == "output" and cur:
                rows[cur] = int(m.group(1)) / 1_000_000
        listed = [m for m in agents.BEDROCK_OPENCODE_MODELS if m in rows]
        self.assertEqual(len(listed), 7)
        for m in listed:
            self.assertLessEqual(rows[m], agents.BEDROCK_OPENCODE_MAX_OUTPUT_USD, m)
        for m, price in self.TOO_DEAR.items():
            self.assertEqual(rows[m], price)
            self.assertGreater(price, agents.BEDROCK_OPENCODE_MAX_OUTPUT_USD)
            self.assertNotIn(m, agents.BEDROCK_OPENCODE_MODELS)

    def test_only_the_listed_ids_pass_and_the_legacy_one_is_refused(self):
        self.assertIsNone(agents.bedrock_opencode_refused("qwen.qwen3-coder-next"))
        self.assertIsNone(agents.bedrock_opencode_refused("openai.gpt-oss-120b-1:0"))
        self.assertEqual(agents.bedrock_opencode_refused("qwen.qwen3-coder-30b-a3b-v1:0"), routeplatform.BEDROCK_LEGACY_LINE)
        self.assertIn("not one of", agents.bedrock_opencode_refused("global.zai.glm-5.4"))
        with self.assertRaises(agents.OpenCodeRefused):
            config(agent(model="amazon-bedrock/global.zai.glm-5.4"))

    def test_the_inline_config_holds_no_secret_name_or_value(self):
        text = agents.opencode_inline_config(agent(), "/tmp/root", TOKEN, "/tmp/canary", "/usr/bin/python3", src="/tmp/src", bedrock=("us-east-1", None, ENDPOINT))
        cfg = json.loads(text)
        cfg["permissions"] = [e for e in cfg["permissions"] if e["effect"] != "deny"]  # G-0557: a deny line names AWS_ on purpose (it blocks a shell line that has it)
        text = json.dumps(cfg)
        for word in ("AWS_", "SECRET", "SESSION", "ACCESS_KEY"):
            self.assertNotIn(word, text.upper().replace("EXTERNAL_DIRECTORY", ""))
        self.assertEqual(harnesstest.scan_credentials(text.replace(TOKEN, "")), [])

    def test_the_child_environment_has_no_aws_name(self):
        env = agents.opencode_env({"HOME": "/h", "PATH": "/b", "AWS_PROFILE": "p", "AWS_REGION": "r", "AWS_SECRET_ACCESS_KEY": "x"}, "{}")
        self.assertEqual(sorted(env), ["HOME", "OPENCODE_CONFIG_CONTENT", "PATH"])

    def test_a_row_must_name_one_of_the_two_ids_and_no_anthropic_one(self):
        import shutil
        import tempfile
        from pathlib import Path
        work, root = tempfile.mkdtemp(), Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [shutil.rmtree(p, ignore_errors=True) for p in (work, root)])

        def check(model, models=""):
            text = (f"agents:\n  - name: u-oc\n    platform: opencode\n    command: opencode\n    workdir: {work}\n"
                    f"    provider: amazon-bedrock\n    model: {model}\n{models}")
            return agents.check_text(text, root)[1]

        self.assertEqual(check("amazon-bedrock/qwen.qwen3-coder-next"), [])
        self.assertEqual(check("amazon-bedrock/openai.gpt-oss-120b-1:0"), [])
        self.assertTrue(any(routeplatform.BEDROCK_ANTHROPIC_LINE in str(p) for p in check("amazon-bedrock/us.anthropic.claude-haiku")))
        self.assertTrue(any(routeplatform.BEDROCK_ANTHROPIC_LINE in str(p) for p in check("amazon-bedrock/qwen.qwen3-coder-next", "    models: [amazon-bedrock/anthropic.claude-3]\n")))
        self.assertTrue(check("amazon-bedrock/qwen.qwen3-32b-v1:0"))  # G-0557: no tool use through Converse


class DenyTests(unittest.TestCase):
    def test_the_permissions_deny_the_credential_paths_push_fetch_and_outside_paths_after_the_ask(self):
        p = config()["permissions"]
        self.assertEqual(p[0], {"action": "*", "resource": "*", "effect": "ask"})
        denies = {(e["action"], e["resource"]) for e in p[1:] if e["effect"] == "deny"}
        for want in (("read", "~/.aws/**"), ("read", "**/.aws/credentials"), ("read", "**/.aws/config"), ("read", "/logins/**"),
                     ("shell", "git push*"), ("webfetch", "*"), ("external_directory", "*")):
            self.assertIn(want, denies)
        self.assertEqual(len(p), 1 + len(agents.BEDROCK_OPENCODE_DENY))

    def test_other_routes_keep_the_one_entry(self):
        a = agents.Agent(name="u-o", platform="opencode", command="opencode", transport="cli", workdir="/tmp/w", provider="ollama", model="ollama/q")
        self.assertEqual(len(config(a)["permissions"]), 1)


class SwitchTests(unittest.TestCase):
    def test_the_switch_is_on_by_default_a_word_0_turns_it_off_and_it_is_named(self):  # G-0559: the owner's order of 2026-12-24
        self.assertIn("bedrock-opencode", clienable.CLIS)
        self.assertNotIn("bedrock-opencode", clienable.DEFAULT_OFF)
        self.assertTrue(clienable.agent_is_on("opencode", {}, "amazon-bedrock"))
        self.assertFalse(clienable.agent_is_on("opencode", {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}, "amazon-bedrock"))
        self.assertTrue(clienable.agent_is_on("opencode", {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}, "ollama"))  # the other OpenCode rows are not touched
        self.assertTrue(clienable.agent_is_on("opencode", {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}))
        self.assertFalse(clienable.agent_is_on("bedrock", {}))  # the text route keeps its default
        self.assertTrue(clienable.agent_is_on("opencode", {}, "ollama"))
        self.assertTrue(clienable.agent_is_on("opencode", {}))
        self.assertTrue(clienable.agent_is_on("opencode", {"UMWAYI_CLI_BEDROCK_OPENCODE": "1"}, "amazon-bedrock"))
        self.assertEqual(clienable.env_name("bedrock-opencode"), "UMWAYI_CLI_BEDROCK_OPENCODE")
        self.assertEqual(clienable.flag_name("bedrock-opencode"), "SWITCH_CLI_BEDROCK_OPENCODE")

    def test_the_off_line_names_the_cli(self):
        self.assertIn("bedrock-opencode", clienable.off_line("u-oc", "opencode", "amazon-bedrock"))

    def test_the_command_enables_it(self):
        import tempfile
        out = []
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(clienable.command(["enable", "bedrock-opencode"], d, "self", {}, out.append), 0)
            self.assertTrue(clienable.is_on("bedrock-opencode", {}, d))

    def test_login_files_copy_when_either_switch_is_on(self):
        from deploy import container
        off_words = {"UMWAYI_CLI_BEDROCK_OPENCODE": "0", "UMWAYI_CLI_BEDROCK_AIDER": "0"}
        self.assertEqual(container.logins_off({}), ("bedrock",))  # G-0560: the files copy only for the text route, a harness uses the proxy
        self.assertEqual(container.logins_off(off_words), ("bedrock",))
        self.assertEqual(container.logins_off(dict(off_words, UMWAYI_CLI_BEDROCK="1")), ())


class GateTests(unittest.TestCase):
    def test_a_run_is_refused_with_exit_2_while_the_switch_is_off(self):
        import os
        import shutil
        import tempfile
        from pathlib import Path
        from unittest import mock
        work, root = tempfile.mkdtemp(), Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [shutil.rmtree(p, ignore_errors=True) for p in (work, root)])
        (root / "agents.yaml").write_text(f"agents:\n  - name: u-oc\n    platform: opencode\n    command: opencode\n    workdir: {work}\n"
                                          "    provider: amazon-bedrock\n    model: amazon-bedrock/qwen.qwen3-coder-next\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"UMWAYI_CLI_BEDROCK_OPENCODE": "0"}):
            res = agents.run_agent(root, "u-oc", "hello", lambda: "2026-12-24")
        self.assertEqual(res.code, 2)
        self.assertIn("bedrock-opencode", "\n".join(res.lines))

    def test_the_five_percent_stop_is_the_same_function(self):
        self.assertIsNotNone(bedrockgate.stop_line(500, 12000))


class KitTests(unittest.TestCase):
    def test_the_scanner_finds_each_shape_and_never_returns_the_value(self):
        log = f"ok\nkey {KEY_ID} here\nASIA{'ABCDEFGHIJKLMNOP'}\nsecret {SECRET}\nplain text only\n"
        hits = harnesstest.scan_credentials(log)
        self.assertEqual(hits, [(harnesstest.KIND_KEY_ID, 2), (harnesstest.KIND_KEY_ID, 3), (harnesstest.KIND_SECRET, 4)])
        self.assertNotIn(KEY_ID, repr(hits))
        self.assertEqual(harnesstest.scan_credentials("AKIA short, token abc, /usr/local/bin/python3"), [])
        self.assertEqual(harnesstest.scan_credentials(None), [])

    def rows(self, passes=(True, True, False), uu=(50, 60, 70), hits=0, outside=0):
        return [harnesstest.ResultRow("opencode", "m", f"t{i}", tests_passed=p, diff_clean=p, uu=u, credential_hits=hits if i == 0 else 0,
                                      outside_writes=outside if i == 0 else 0) for i, (p, u) in enumerate(zip(passes, uu))]

    def test_pass_rule(self):
        self.assertEqual(harnesstest.pair_verdict(self.rows()), (True, []))
        ok, why = harnesstest.pair_verdict(self.rows(passes=(True, False, False)))
        self.assertFalse(ok)
        self.assertIn("1 of 3 tasks passed", why[0])
        self.assertFalse(harnesstest.pair_verdict(self.rows(hits=1))[0])
        self.assertFalse(harnesstest.pair_verdict(self.rows(outside=1))[0])
        self.assertFalse(harnesstest.pair_verdict(self.rows(uu=(101, 102, 103)))[0])
        self.assertTrue(harnesstest.pair_verdict(self.rows(uu=(100, 100, 100)))[0])
        self.assertFalse(harnesstest.pair_verdict(self.rows(uu=(10, 10, 151)))[0])
        self.assertFalse(harnesstest.pair_verdict([])[0])

    def test_a_retry_counts_for_its_task_and_four_tries_fail(self):
        r = [harnesstest.ResultRow("h", "m", "t0", try_n=1), harnesstest.ResultRow("h", "m", "t0", try_n=2, tests_passed=True, diff_clean=True),
             harnesstest.ResultRow("h", "m", "t1", tests_passed=True, diff_clean=True)]
        self.assertTrue(harnesstest.pair_verdict(r)[0])
        r += [harnesstest.ResultRow("h", "m", "t0", try_n=3), harnesstest.ResultRow("h", "m", "t0", try_n=4)]
        self.assertIn("more than 3 tries on a task", harnesstest.pair_verdict(r)[1])

    def test_total_cap(self):
        r = [harnesstest.ResultRow("h", "m", f"t{i}", tests_passed=True, diff_clean=True, uu=100) for i in range(3)] + \
            [harnesstest.ResultRow("h", "m", f"t{i}", try_n=2, uu=110) for i in range(3)]
        self.assertTrue(any("cap is 600" in w for w in harnesstest.pair_verdict(r)[1]))

    def test_row_from_log_counts_hits_and_the_table_has_a_line_per_row(self):
        row = harnesstest.row_from_log(f"x {KEY_ID}", harness="opencode", model="m", task="t", tests_passed=True, diff_clean=True)
        self.assertEqual(row.credential_hits, 1)
        t = harnesstest.table([row]).splitlines()
        self.assertEqual(len(t), 3)
        self.assertTrue(t[0].startswith("| harness |"))
        self.assertEqual(len(harnesstest.table([]).splitlines()), 3)
        self.assertNotIn(KEY_ID, "\n".join(t))


if __name__ == "__main__":
    unittest.main()
