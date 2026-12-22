"""G-0451 (owner, 2026-12-22: "claude and muse have specific models to stick to sonnet 5.5 and spark 1.3 ... change it to per agent"):
per agent pins of model and effort, which a goal's approval never overrides, and the OpenCode catalog warm up per agent database."""
import contextlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import container
from umwayi import agents, helpersession, kill, routeplatform


class _Spy:
    seen = []

    def __init__(self, root, agent, prompt, clock, options=None, **kw):
        type(self).seen.append((agent, options))

    def go(self):
        return agents.Result(0, ["ok"])


class PinTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / kill.STATE_DIR).mkdir()
        _Spy.seen = []
        env = mock.patch.dict("os.environ", {agents.PIN_ENV: "1"})
        env.start()
        self.addCleanup(env.stop)

    def run_as(self, agent, model=None, effort=None):
        with mock.patch.object(agents, "_Run", _Spy), mock.patch.object(agents, "load", lambda r, g=None: [agent]), \
                mock.patch.object(agents, "with_workdir", lambda r, a, w: a), mock.patch.object(agents, "check_prompt", lambda p, pl: p), \
                mock.patch.object(helpersession, "use", lambda *a, **k: contextlib.nullcontext(None)):
            agents.run_agent(self.root, agent.name, "do it", lambda: "2026-12-22", model=model, effort=effort)
        return _Spy.seen[-1]

    def claude(self, **kw):
        return agents.Agent(name="c", platform="claude-code", command="claude", transport="cli", workdir="/w", max_turns=7, **kw)

    def muse(self, **kw):
        return agents.Agent(name="m", platform="muse", command="muse", transport="cli", workdir="/w", max_turns=7, **kw)

    def argv(self, agent):
        return agents.build_argv(agent, agents.RUN, "/x/" + agent.command, Path("/r"), "python3", prompt="p")[0]

    def test_a_claude_agent_with_no_words_runs_on_sonnet_5_5_at_medium(self):
        agent, options = self.run_as(self.claude())
        argv = self.argv(agent)
        self.assertEqual(argv[argv.index("--model") + 1], "claude-sonnet-5-5")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")

    def test_a_muse_agent_with_no_words_runs_on_spark_1_3_at_medium(self):
        agent, options = self.run_as(self.muse())
        argv = self.argv(agent)
        self.assertEqual(argv[argv.index("--model") + 1], "muse-spark-1.3")
        self.assertEqual(argv[argv.index("--reasoning-effort") + 1], "medium")

    def test_an_approval_with_another_model_or_effort_changes_nothing(self):
        for agent in (self.claude(), self.muse()):
            got, options = self.run_as(agent, model="claude-opus-9" if agent.platform == "claude-code" else None, effort="high")
            self.assertIsNone(options.model)
            self.assertIsNone(options.effort)
            self.assertEqual(got.model, agents.PINNED_MODEL[agent.platform])
            self.assertEqual(got.effort, "medium")

    def test_an_agent_that_names_its_own_model_and_effort_keeps_them(self):
        got, _ = self.run_as(self.claude(model="claude-haiku-5", effort="high"), model="claude-opus-9", effort="low")
        argv = self.argv(got)
        self.assertEqual((argv[argv.index("--model") + 1], argv[argv.index("--effort") + 1]), ("claude-haiku-5", "high"))
        got, _ = self.run_as(self.muse(model="muse-spark-1.4", effort="low"))
        argv = self.argv(got)
        self.assertEqual((argv[argv.index("--model") + 1], argv[argv.index("--reasoning-effort") + 1]), ("muse-spark-1.4", "low"))

    def test_without_the_word_a_run_is_as_before(self):
        with mock.patch.dict("os.environ", {agents.PIN_ENV: "0"}):
            got, options = self.run_as(self.claude(), model="claude-opus-9", effort="high")
        self.assertEqual((got.model, options.model, options.effort), (None, "claude-opus-9", "high"))

    def test_a_bad_effort_and_a_muse_model_are_still_refused(self):
        with self.assertRaises(agents.UsageError):
            self.run_as(self.claude(), effort="bogus")
        with self.assertRaises(agents.UsageError):
            self.run_as(self.muse(), model="muse-spark-1.4")

    def test_other_platforms_are_not_pinned(self):
        agent = agents.Agent(name="k", platform="kiro", command="kiro-cli", transport="cli", workdir="/w")
        got, options = self.run_as(agent, model="x-model", effort="high")
        self.assertEqual((got.model, options.model, options.effort), (None, "x-model", "high"))

    def test_the_example_file_pins_every_claude_and_muse_agent(self):
        text = (Path(__file__).resolve().parents[1] / "agents.example.yaml").read_text(encoding="utf-8")
        self.assertIn("    model: claude-sonnet-5-5", text)
        self.assertIn("    model: muse-spark-1.3", text)
        self.assertEqual(text.count("    effort: medium"), 2)

    def test_hermes_stays_a_builder_only_with_the_reason_in_the_source(self):
        self.assertIn("hermes", routeplatform.NO_READ_ONLY)
        src = (Path(__file__).resolve().parents[1] / "umwayi" / "routeplatform.py").read_text(encoding="utf-8")
        self.assertIn("NOT proven", src)


class WarmTests(unittest.TestCase):
    PROJECT = type("P", (), {"id": "self", "user": "umwayi-self", "home": None})

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.PROJECT = type("P", (), {"id": "self", "user": "umwayi-self", "home": tmp.name})

    def test_each_opencode_agent_is_warmed_on_its_own_database_with_one_fixed_line(self):
        calls, lines = [], []

        def fake(argv, env, cwd, timeout):
            calls.append((argv, env))
            return 0, 29

        with mock.patch.object(container, "runuser_argv", lambda user, argv: ["runuser", "-u", user, "--", *argv]):
            n = container.warm_opencode_agents(self.PROJECT, lines.append, which=lambda name: "/usr/bin/opencode", runner=fake,
                                               agents_of=lambda root: ["oc-a", "oc-b"])
        self.assertEqual(n, 2)
        self.assertEqual(lines, ["OpenCode warm up: oc-a ok (0 s)", "OpenCode warm up: oc-b ok (0 s)"])
        for (argv, env), name in zip(calls, ("oc-a", "oc-b")):
            self.assertIn(f"OPENCODE_DB={self.PROJECT.home}/root/.umwayi/opencode/{name}.db".replace("/private", ""), " ".join(argv).replace("/private", ""))
            self.assertEqual(argv[-2:], ["/usr/bin/opencode", "models"])
            self.assertEqual(set(env), {"PATH", "HOME", "USER", "LOGNAME", "LANG"})

    def test_a_failure_is_one_line_and_the_next_agent_still_warms(self):
        lines, results = [], iter([(1, 0), (0, 5)])
        with mock.patch.object(container, "runuser_argv", lambda user, argv: argv):
            n = container.warm_opencode_agents(self.PROJECT, lines.append, which=lambda name: "oc", runner=lambda *a: next(results),
                                               agents_of=lambda root: ["oc-a", "oc-b"])
        self.assertEqual(n, 1)
        self.assertEqual(lines, ["OpenCode warm up: oc-a failed (0 s)", "OpenCode warm up: oc-b ok (0 s)"])  # G-0466

    def test_g0466_no_agent_found_is_one_line_not_silence(self):
        lines = []
        self.assertEqual(container.warm_opencode_agents(self.PROJECT, lines.append, agents_of=lambda root: []), 0)
        self.assertEqual(lines, ["OpenCode warm up: no OpenCode agent found (none listed)"])
        lines.clear()
        self.assertEqual(container.warm_opencode_agents(self.PROJECT, lines.append), 0)  # no agents.yaml in the temp root
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("OpenCode warm up: no OpenCode agent found"))

    def test_g0468_the_warm_up_lists_agents_only_after_the_seed_placed_agents_yaml(self):
        from deploy import seed
        home = Path(self.PROJECT.home)
        (home / "root").mkdir()
        (home / ".seed").mkdir()
        (home / ".seed" / "agents.yaml").write_text(
            "agents:\n  - name: oc-a\n    platform: opencode\n    command: opencode\n    provider: opencode\n"
            "    model: opencode/big-pickle\n    workdir: /no-such-owner-folder/work\n", encoding="utf-8")
        lines, calls = [], []
        self.assertEqual(container.warm_opencode_agents(self.PROJECT, lines.append, direct=True), 0)  # the old order: nothing is readable yet
        self.assertEqual(lines, ["OpenCode warm up: no OpenCode agent found (agents.yaml not readable)"])
        seed.place(home, home / "root", lines.append, "self")  # what the driver's prepare does
        lines.clear()
        n = container.warm_opencode_agents(self.PROJECT, lines.append, which=lambda name: "/usr/bin/opencode", direct=True,
                                           runner=lambda argv, env, cwd, timeout: (calls.append(argv), (0, 3))[1])
        self.assertEqual((n, lines), (1, ["OpenCode warm up: oc-a ok (0 s)"]))
        self.assertEqual(calls[0][0], "env")  # direct: the driver already runs as the project user, no runuser

    def test_g0468_the_driver_warms_after_prepare_and_only_when_the_container_asked(self):
        from deploy import driver
        d = driver.Driver(self.PROJECT, home=self.PROJECT.home, environ={}, out=lambda line: None)
        got = []
        self.assertEqual(d.warm_opencode(warm=lambda *a, **k: got.append(k) or 1), 0)  # not asked: nothing runs
        d.environ[driver.WARM_ENV] = "1"
        self.assertEqual(d.warm_opencode(warm=lambda *a, **k: got.append(k) or 1), 1)
        self.assertEqual(got, [{"direct": True}])
        self.assertEqual(d.warm_opencode(warm=lambda *a, **k: 1 / 0), 0)  # a fault never stops a slice

    def test_the_switch_turns_it_off(self):
        with mock.patch.dict("os.environ", {"UMWAYI_OPENCODE_OWN_DB": "0"}):
            self.assertEqual(container.warm_opencode_agents(self.PROJECT, print, agents_of=lambda root: ["oc-a"]), 0)


if __name__ == "__main__":
    unittest.main()
