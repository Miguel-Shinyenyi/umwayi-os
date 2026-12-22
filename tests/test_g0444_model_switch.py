"""G-0444 (the owner, 2026-12-22): a route CLI with further model words moves to the next one ONLY on a usage limit reply, never on
another failure; the first candidate is the CLI's own model (no model flag); a used up model is remembered for the day by the same
file OpenCode uses (`umwayi/modelturn.py`). Claude Code stays on claude-sonnet-5-5, Muse on muse-spark-1.3, effort medium.

Fakes only: no CLI is started and no model is called."""
import contextlib
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from umwayi import agents, helpersession, kill, modelturn, muse, routeplatform, routetable  # noqa: E402

TODAY = "2026-12-22"
ONE = "  - name: {n}\n    platform: {p}\n    command: {c}\n    workdir: {w}\n"


def check(text, root, work):
    return agents.check_text("agents:\n" + text.replace("{w}", str(work)), root)


def row(name, platform, command, extra=""):
    return ONE.format(n=name, p=platform, c=command, w="{w}") + extra


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "root").mkdir()
        (base / "work").mkdir()
        self.root, self.work = base / "root", base / "work"

    def test_models_are_accepted_for_the_four_cli_with_a_model_flag(self):
        for platform, command in (("droid", "droid"), ("vibe", "vibe"), ("codex", "codex"), ("antigravity", "agy")):
            with self.subTest(platform=platform):
                found, problems = check(row("a", platform, command, "    models: [m-one, org/m:2.1]\n"), self.root, self.work)
                self.assertEqual(problems, [])
                self.assertEqual(found[0].models, ("m-one", "org/m:2.1"))
                self.assertIsNone(found[0].model)

    def test_a_bad_model_word_is_refused(self):
        for bad in ("[-m]", "[a b]", "[default]", "[a, a]", "[]", "['x;rm']", "[1]", "[" + ", ".join(f"m{i}" for i in range(9)) + "]",
                    "[" + "x" * 65 + "]"):
            with self.subTest(bad=bad):
                _, problems = check(row("a", "droid", "droid", f"    models: {bad}\n"), self.root, self.work)
                self.assertTrue(problems)

    def test_muse_takes_models_but_not_the_standing_model_or_a_bad_word(self):  # G-0449: Muse takes `models:` (tests/test_g0449_limits_session_muse.py)
        for bad in ("[muse-spark-1.3]", "[a b]"):
            _, problems = check(row("a", "muse", "muse", f"    models: {bad}\n"), self.root, self.work)
            self.assertTrue(problems, bad)

    def test_a_model_key_is_still_refused_for_a_route_cli(self):
        _, problems = check(row("a", "droid", "droid", "    model: m-one\n"), self.root, self.work)
        self.assertTrue(problems)


class ArgvTests(unittest.TestCase):
    def test_no_model_sends_no_model_flag_as_before(self):
        for cli in ("droid", "vibe", "codex", "antigravity"):
            for write in (False, True):
                argv = routeplatform.exec_argv(cli, "/x/" + cli, "PROMPT", write=write)
                self.assertNotIn("-m", argv)
                self.assertNotIn("--model", argv)

    def test_a_model_word_uses_the_flag_of_the_route_table(self):
        for cli, flag in (("droid", "-m"), ("vibe", "--model"), ("codex", "-m"), ("antigravity", "--model")):
            argv = routeplatform.exec_argv(cli, "/x/" + cli, "PROMPT", model="m-two")
            self.assertEqual(argv[argv.index(flag) + 1], "m-two", cli)
            self.assertEqual(argv[-1], "PROMPT")
            self.assertEqual(routetable.get(cli).model_flag, flag)

    def test_a_codex_run_with_a_model_starts_a_fresh_thread(self):
        sid = "0f8fad5b-d9cb-469f-a165-70867728950e"
        self.assertIn("resume", routeplatform.exec_argv("codex", "/x/codex", "P", sid, True))
        self.assertNotIn("resume", routeplatform.exec_argv("codex", "/x/codex", "P", sid, True, model="m-two"))

    def test_a_cli_with_no_model_support_refuses_a_model(self):
        for cli in ("amp", "kimi", "claude-code"):  # G-0448: copilot, cursor, grok and hermes have a model flag now
            with self.assertRaises(ValueError):
                routeplatform.model_words(cli, "m-two")
        with self.assertRaises(ValueError):
            routeplatform.exec_argv("droid", "/x/droid", "P", model="-x")


class _FakeRun:
    script = []
    seen = []

    def __init__(self, root, agent, prompt, clock, **kw):
        self.agent = agent
        self.model_gone_name = None
        self.model_used_up = False

    def go(self):
        type(self).seen.append(self.agent.model)
        code, klass = type(self).script.pop(0)
        agents._LAST_ROUTE.clear()
        agents._LAST_ROUTE.update(limit=klass == "usage_limit", klass=klass)
        return agents.Result(code, [f"ran {self.agent.model}"])


class TurnTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / kill.STATE_DIR).mkdir()
        _FakeRun.seen, _FakeRun.script = [], []
        self.agent = agents.Agent(name="d", platform="droid", command="droid", transport="cli", workdir="/w", max_turns=7,
                                  models=("m-two", "m-three"))
        patches = [mock.patch.object(agents, "_Run", _FakeRun), mock.patch.object(agents, "load", lambda r, g=None: [self.agent]),
                   mock.patch.object(agents, "with_workdir", lambda r, a, w: a),
                   mock.patch.object(agents, "check_prompt", lambda p, pl: p),
                   mock.patch.object(agents, "check_options", lambda a, c, m, e: agents.RunOptions()),
                   mock.patch.object(helpersession, "use", lambda *a, **k: contextlib.nullcontext(None))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def go(self, *script):
        _FakeRun.script = list(script)
        return agents.run_agent(self.root, "d", "do it", lambda: TODAY)

    def marks(self):
        path = self.root / kill.STATE_DIR / modelturn.MODELS_USED_UP
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def test_a_good_run_stays_on_the_cli_own_model(self):
        r = self.go((0, "other"))
        self.assertEqual((r.code, _FakeRun.seen), (0, [None]))
        self.assertEqual(self.marks(), {})

    def test_a_usage_limit_moves_to_the_next_model_and_is_remembered(self):
        r = self.go((1, "usage_limit"), (0, "other"))
        self.assertEqual((r.code, _FakeRun.seen), (0, [None, "m-two"]))
        marks = self.marks()  # G-0456: the model is remembered with the time it is tried again, not a day
        self.assertEqual(list(marks), ["d"])
        self.assertEqual(list(marks["d"]), ["default"])
        self.assertTrue(time.time() < marks["d"]["default"] <= time.time() + 40 * 86400, marks)
        self.go((0, "other"))  # the next run before that time starts on the second candidate
        self.assertEqual(_FakeRun.seen[-1], "m-two")

    def test_every_other_failure_stays_on_the_current_model(self):
        for klass in ("no_login", "bad_args", "network", "timed_out", "refused", "other"):
            _FakeRun.seen = []
            r = self.go((1, klass))
            self.assertEqual((r.code, _FakeRun.seen), (1, [None]), klass)
        self.assertEqual(self.marks(), {})

    def test_a_good_exit_never_moves_even_with_a_limit_word_in_the_class(self):
        self.go((0, "usage_limit"))
        self.assertEqual(_FakeRun.seen, [None])
        self.assertEqual(self.marks(), {})

    def test_every_candidate_used_up_stops_with_a_line_and_the_next_run_is_refused(self):
        r = self.go((1, "usage_limit"), (1, "usage_limit"), (1, "usage_limit"))
        self.assertEqual(_FakeRun.seen, [None, "m-two", "m-three"])
        self.assertEqual(r.code, 1)
        self.assertTrue(any("no further model is left" in x for x in r.lines))
        again = agents.run_agent(self.root, "d", "do it", lambda: TODAY)
        self.assertEqual(again.code, 2)

    def test_an_agent_with_no_models_runs_once_and_is_not_marked(self):
        self.agent = agents.Agent(name="d", platform="droid", command="droid", transport="cli", workdir="/w", max_turns=7)
        r = self.go((1, "usage_limit"))
        self.assertEqual((r.code, _FakeRun.seen), (1, [None]))
        self.assertEqual(self.marks(), {})


class StandingWordsTests(unittest.TestCase):
    """The owner, 2026-12-22: only Claude keeps Sonnet 5.5, Muse stays on spark 1.3, effort always medium."""

    def test_claude_code_words(self):
        self.assertEqual(agents.check_model("claude-sonnet-5-5"), "claude-sonnet-5-5")
        self.assertEqual(agents.check_effort("medium"), "medium")
        a = agents.Agent(name="c", platform="claude-code", command="claude", transport="cli", workdir="/w", max_turns=20,
                         model="claude-sonnet-5-5", effort="medium")
        argv, _ = agents.build_argv(a, agents.RUN, "/x/claude", Path("/r"), "python3", prompt="p")
        self.assertEqual(argv[argv.index("--model") + 1], "claude-sonnet-5-5")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")

    def test_muse_words(self):
        muse.check_model("muse-spark-1.3")
        a = agents.Agent(name="m", platform="muse", command="muse", transport="cli", workdir="/w", max_turns=7,
                         model="muse-spark-1.3", effort="medium")
        argv, _ = agents.build_argv(a, agents.RUN, "/x/muse", Path("/r"), "python3", prompt="p")
        self.assertEqual(argv[argv.index("--model") + 1], "muse-spark-1.3")
        self.assertEqual(argv[argv.index("--reasoning-effort") + 1], "medium")

    def test_every_route_effort_is_medium_and_the_example_file_names_the_standing_words(self):
        self.assertTrue(all(routetable.get(n).effort == "medium" for n in routetable.names()))
        text = (REPO / "agents.example.yaml").read_text(encoding="utf-8")
        for word in ("    model: claude-sonnet-5-5", "    model: muse-spark-1.3"):  # G-0451: per agent, not comments
            self.assertIn(word, text)
        self.assertEqual(text.count("    effort: medium"), 2)
        self.assertNotIn("# effort: high", text)


if __name__ == "__main__":
    unittest.main()
