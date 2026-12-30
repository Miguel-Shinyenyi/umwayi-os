"""G-0427 (the owner, 2026-12-21): the owner switches each CLI on or off and uses whichever they want.
Defaults, the owner's flag both ways, the environment word, the list lines, the command, the tables, the refusal of an agent start,
the warm up skip, and the free rule that no switch bypasses."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import container
from umwayi import clienable, orient, routeplatform


class StateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults(self):
        for cli in clienable.CLIS:
            on, source = clienable.state(cli, {}, self.store)
            self.assertEqual(source, "default")
            self.assertEqual(on, cli not in ("kimi", "amp", "bedrock", "bedrock-judges"), cli)  # G-0548; G-0559: the harness routes are on by default

    def test_owner_flag_both_ways(self):
        self.assertTrue(clienable.set_flag(self.store, "codex", False))
        self.assertEqual(clienable.state("codex", {}, self.store), (False, "owner"))
        self.assertTrue(clienable.set_flag(self.store, "kimi", True))
        self.assertEqual(clienable.state("kimi", {}, self.store), (True, "owner"))
        self.assertTrue(clienable.set_flag(self.store, "kimi", None))
        self.assertEqual(clienable.state("kimi", {}, self.store), (False, "default"))

    def test_env_word_beats_the_flag(self):
        clienable.set_flag(self.store, "droid", False)
        self.assertEqual(clienable.state("droid", {"UMWAYI_CLI_DROID": "1"}, self.store), (True, "env"))
        self.assertEqual(clienable.state("copilot", {"UMWAYI_CLI_COPILOT": "0"}, self.store), (False, "env"))
        self.assertEqual(clienable.state("copilot", {"UMWAYI_CLI_COPILOT": "x"}, self.store), (True, "default"))

    def test_a_bad_flag_word_and_an_unknown_name(self):
        Path(self.store, clienable.flag_name("vibe")).write_text("maybe\n")
        self.assertEqual(clienable.state("vibe", {}, self.store), (True, "default"))
        self.assertEqual(clienable.state("nope", {}, self.store), (False, "default"))
        self.assertFalse(clienable.set_flag(self.store, "nope", True))

    def test_export_puts_flags_into_the_environment_and_keeps_env_words(self):
        clienable.set_flag(self.store, "agy", False)
        clienable.set_flag(self.store, "grok", True)
        env = {"UMWAYI_CLI_GROK": "0"}
        clienable.export(self.store, env)
        self.assertEqual(env["UMWAYI_CLI_AGY"], "0")
        self.assertEqual(env["UMWAYI_CLI_GROK"], "0")  # the environment word stays
        self.assertEqual(clienable.passed_on(env), {"UMWAYI_CLI_AGY": "0", "UMWAYI_CLI_GROK": "0"})


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = self.tmp.name
        self.lines = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, *argv):
        return clienable.command(list(argv), self.store, "self", environ={}, out=self.lines.append)

    def test_list_has_one_line_per_cli_and_marks_defaults(self):
        self.assertEqual(self.run_cmd("list"), 0)
        self.assertEqual(len(self.lines), len(clienable.CLIS))
        self.assertIn("CLI kimi: off (default)", self.lines)
        self.assertIn("CLI codex: on (default)", self.lines)

    def test_disable_enable_reset(self):
        self.assertEqual(self.run_cmd("disable", "codex"), 0)
        self.assertEqual(self.lines[-1], "project self: CLI codex is now off; it is read at the next slice.")
        self.assertEqual(self.run_cmd("enable", "codex"), 0)
        self.assertEqual(self.run_cmd("disable", "vibe"), 0)
        self.assertEqual(self.run_cmd("reset", "vibe"), 0)
        self.assertEqual(self.lines[-1], "project self: CLI vibe is back to its default (on); it is read at the next slice.")
        self.assertIsNone(clienable.flag_word(self.store, "vibe"))

    def test_list_shows_the_owner_choice_and_the_free_rule(self):
        self.run_cmd("enable", "kimi")
        self.lines.clear()
        self.run_cmd("list")
        line = next(ln for ln in self.lines if ln.startswith("CLI kimi:"))
        self.assertIn("off (off by the free rule", line)  # switched on, the free rule still refuses it
        self.assertEqual(routeplatform.status("kimi"), "refused")

    def test_unknown_name_and_bad_words(self):
        self.assertEqual(self.run_cmd("enable", "nope"), 64)
        self.assertIn("no CLI named nope", self.lines[-1])
        self.assertEqual(self.run_cmd("enable"), 64)
        self.assertEqual(self.run_cmd("flip", "codex"), 64)

    def test_the_container_command(self):
        lines = []
        with mock.patch("deploy.projects.load") as load, mock.patch("deploy.projects.find") as find:
            find.return_value = mock.Mock(id="self")
            load.return_value = []
            code = container.main(["cli", "self", "disable", "droid", "--store", self.store], out=lines.append)
        self.assertEqual(code, 0)
        self.assertEqual(clienable.flag_word(self.store, "droid"), "off")


class EffectTest(unittest.TestCase):
    def test_tables_follow_the_state(self):
        env = {"UMWAYI_CLI_CODEX": "0", "UMWAYI_CLI_KIMI": "1"}
        self.assertNotIn("codex", container.session_clis(env))
        self.assertNotIn("codex", container.count_clis(env))
        self.assertNotIn("codex", container.slice_routes(env))
        self.assertIn("kimi", container.session_clis(env))
        self.assertIn("copilot", container.session_clis(env))

    def test_platform_words_map_to_cli_names(self):
        self.assertEqual(clienable.cli_of("claude-code"), "claude")
        self.assertEqual(clienable.cli_of("antigravity"), "agy")
        self.assertFalse(clienable.agent_is_on("antigravity", {"UMWAYI_CLI_AGY": "0"}))
        self.assertTrue(clienable.agent_is_on("antigravity", {}))

    def test_a_switched_off_agent_is_refused_with_the_fixed_line(self):
        from umwayi import agents
        root = Path(tempfile.mkdtemp())
        work = Path(tempfile.mkdtemp())
        (root / "agents.yaml").write_text(
            "agents:\n  - name: u-droid\n    platform: droid\n    command: droid\n    workdir: %s\n    timeout_minutes: 10\n" % work)
        with mock.patch.dict(os.environ, {"UMWAYI_CLI_DROID": "0"}):
            res = agents.run_agent(root, "u-droid", "hello", clock=lambda: "2026-12-21T10:00:00Z")
        self.assertEqual(res.code, 2)
        self.assertEqual(res.lines, ["Agent u-droid: the CLI droid is switched off (enable with: python3 -m deploy.container cli PROJECT "
                                     "enable droid). Nothing was started. (exit 2)"])

    def test_the_refusal_is_not_a_retryable_judge_class(self):
        from umwayi import verdictwhy
        line = clienable.off_line("u-droid", "droid")
        self.assertEqual(verdictwhy.exit_class(line), "refused")
        self.assertIn("refused", verdictwhy.NO_RETRY)

    def test_orientation_skips_a_switched_off_helper(self):
        helper = mock.Mock(platform="codex")
        helper.name = "u-codex"
        lines = []
        with mock.patch.dict(os.environ, {"UMWAYI_CLI_CODEX": "0"}):
            word = orient._one(Path(tempfile.mkdtemp()), helper, None, None, lines.append, None, {}, 0)
        self.assertEqual(word, "skipped")
        self.assertEqual(lines, ["Orientation: u-codex is switched off (its CLI), skipped."])


if __name__ == "__main__":
    unittest.main()
