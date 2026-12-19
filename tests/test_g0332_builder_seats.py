"""G-0332 (owner, 2026-12-18): the builders are seated at the `umwayi agent run NAME` launch of `umwayi/goalrun.py`.

Fakes only: no network, no model call, no real helper. The default is the point: with `UMWAYI_SEATS` unset the goal loop
builds the same argument list and picks the same builder as before this change."""
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from umwayi import goalrun, seats  # noqa: E402
from umwayi import routeswitch as rsw  # noqa: E402


def fake_run(builder="u-muse-build", tester="u-tester", guide="u-guide"):
    """Just enough of a `_Run` to call the seat methods: they read `self.g`, `self.root`, `self.goal`, `self.env`, `say`."""
    said = []
    run = SimpleNamespace(g={"builder": builder, "tester": tester, "guide": guide}, root="/nowhere", goal="g-1",
                          env=SimpleNamespace(now=lambda: 1_000_000), say=said.append)
    run.__dict__["said"] = said
    run.__dict__["canon"] = lambda name: name  # G-0321: no alias in these tests
    for name in ("seated", "_pick_seated", "seat_limited"):  # the methods under test, bound to the stand in
        setattr(run, name, types.MethodType(getattr(goalrun._Run, name), run))
    return run


def call(name, run, *args):
    return getattr(goalrun._Run, name)(run, *args)


class DefaultIsNeutralTests(unittest.TestCase):
    """With no `UMWAYI_SEATS` word nothing changes."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop(goalrun.SEATS_ENV, None)
        self.addCleanup(self.env.stop)

    def test_the_child_argv_is_the_one_it_always_was(self):
        argv = goalrun.child_argv("u-muse-build", 5, "/w", ["--model", "m"], scope_file="/s", run_id="abc")
        self.assertEqual(argv, [sys.executable, "-m", "umwayi", "agent", "run", "u-muse-build", "-", "--cap-uu", "5",
                                "--model", "m", "--workdir", "/w", "--scope-file", "/s", "--run-id", "abc"])

    def test_the_builder_is_the_goals_own_and_no_seat_code_runs(self):
        run = fake_run()
        with mock.patch.object(seats, "builder_choice", side_effect=AssertionError("must not run")):
            self.assertEqual(call("agent_of", run, "builder"), "u-muse-build")
        self.assertEqual(run.said, [])

    def test_the_other_roles_are_never_seated(self):
        os.environ[goalrun.SEATS_ENV] = "1"
        run = fake_run()
        with mock.patch.object(seats, "builder_choice", side_effect=AssertionError("must not run")):
            self.assertEqual(call("agent_of", run, "tester"), "u-tester")
            self.assertEqual(call("agent_of", run, "guide"), "u-guide")
            self.assertEqual(call("agent_of", run, "check"), "u-guide")

    def test_the_limit_hook_does_nothing_without_the_word(self):
        run = fake_run()
        with mock.patch.object(seats, "builder_limited", side_effect=AssertionError("must not run")):
            call("seat_limited", run, "u-muse-build")


class SeatedBuilderTests(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {goalrun.SEATS_ENV: "1"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_with(self, choice, known=("u-muse-build", "u-opencode-build"), platforms=None):
        platforms = platforms or {"u-muse-build": "muse", "u-opencode-build": "opencode", "u-tester": "claude-code"}
        run = fake_run()
        found = lambda _all, name: SimpleNamespace(platform=platforms[name])  # noqa: E731
        with mock.patch.object(goalrun.agents, "load", return_value=object()), \
                mock.patch.object(goalrun.agents, "find", side_effect=found), \
                mock.patch.object(goalrun, "_known_builder_names", return_value=list(known)), \
                mock.patch.object(goalrun, "_goal_judge_names", return_value=[]), \
                mock.patch.object(seats, "builder_choice", side_effect=choice) as chosen:
            got = call("agent_of", run, "builder")
            again = call("agent_of", run, "builder")
        return run, got, again, chosen

    def test_a_swapped_builder_is_a_known_builder_of_the_new_platform(self):
        def choice(root, name, platform, by_platform, now, **kw):
            self.assertEqual((name, platform), ("u-muse-build", "muse"))
            self.assertEqual(by_platform, {"muse": "u-muse-build", "opencode": "u-opencode-build"})
            return {"agent": "u-opencode-build", "line": "Seat 2: a line"}
        run, got, again, chosen = self.run_with(choice)
        self.assertEqual((got, again), ("u-opencode-build", "u-opencode-build"))
        self.assertEqual(chosen.call_count, 1)  # chosen once per try
        self.assertEqual(run.said, ["Seat 2: a line"])
        self.assertTrue(run.__dict__.get("_seat_changed"))

    def test_the_guide_and_the_tester_are_never_candidates(self):
        seen = {}

        def choice(root, name, platform, by_platform, now, **kw):
            seen.update(by_platform)
            return {"agent": name, "line": None}
        self.run_with(choice, known=("u-muse-build", "u-tester", "u-guide", "u-opencode-build"),
                      platforms={"u-muse-build": "muse", "u-tester": "claude-code", "u-guide": "claude-code",
                                 "u-opencode-build": "opencode"})
        self.assertNotIn("claude-code", seen)

    def test_a_fault_in_the_seat_code_runs_the_builder_as_named(self):
        def choice(*a, **kw):
            raise RuntimeError("boom")
        run, got, _again, _c = self.run_with(choice)
        self.assertEqual(got, "u-muse-build")
        self.assertEqual(len(run.said), 1)  # G-0327 point 2: said, not silent; G-0328 points 3 and 4: the seat and the class of the fault
        self.assertRegex(run.said[0], r"^Seat \S+: the seat state could not be used.* \(RuntimeError\)\.$")
        self.assertFalse(run.__dict__.get("_seat_changed"))

    def test_an_unchanged_choice_keeps_the_packet_model(self):
        run, got, _a, _c = self.run_with(lambda *a, **kw: {"agent": a[1], "line": None})
        self.assertEqual(got, "u-muse-build")
        self.assertFalse(run.__dict__.get("_seat_changed"))

    def test_the_rotated_builder_of_a_fix_try_is_seated_too(self):
        run = fake_run()
        run.rotated_builder = lambda: "u-muse-build"
        run.seated = lambda name: "u-seated-" + name
        sub = goalrun._FixRun
        self.assertEqual(sub.agent_of(run, "builder"), "u-seated-u-muse-build")

    def test_the_limit_hook_passes_the_platform_and_prints_the_line(self):
        run = fake_run()
        with mock.patch.object(goalrun.agents, "load", return_value=object()), \
                mock.patch.object(goalrun.agents, "find", return_value=SimpleNamespace(platform="muse")), \
                mock.patch.object(seats, "builder_limited", return_value={"line": "Switch: x"}) as lim:
            call("seat_limited", run, "u-muse-build")
        self.assertEqual(lim.call_args.args[1], "muse")
        self.assertEqual(run.said, ["Switch: x"])

    def test_a_fault_in_the_limit_hook_is_said_not_silent(self):
        run = fake_run()
        with mock.patch.object(goalrun.agents, "load", side_effect=RuntimeError("x")):
            call("seat_limited", run, "u-muse-build")
        self.assertEqual(len(run.said), 1)  # G-0327 point 2
        self.assertRegex(run.said[0], r"^Seat \S+: a usage limit could not be recorded.* \(RuntimeError\)\.$")


class SourceShapeTests(unittest.TestCase):
    def test_the_limit_hook_runs_only_on_the_first_limit_of_a_start(self):
        text = (REPO / "umwayi" / "goalrun.py").read_text(encoding="utf-8")
        self.assertIn('if usage is not None and role == "builder" and n == 0:', text)

    def test_the_packet_model_is_dropped_only_after_a_swap(self):
        text = (REPO / "umwayi" / "goalrun.py").read_text(encoding="utf-8")
        self.assertIn('if role == "builder" and self.__dict__.get("_seat_changed"):', text)

    def test_the_driver_sets_the_word_for_the_loop_children_only(self):
        text = (REPO / "deploy" / "driver.py").read_text(encoding="utf-8")
        self.assertIn('env["UMWAYI_SEATS"] = "1"', text)
        self.assertNotIn("UMWAYI_SEATS", (REPO / "deploy" / "container.py").read_text(encoding="utf-8"))

    def test_umwayi_seats_imports_no_deploy_and_no_process_code(self):
        text = (REPO / "umwayi" / "seats.py").read_text(encoding="utf-8")
        for word in ("import deploy", "from deploy", "import subprocess", "import urllib", "import socket"):
            self.assertNotIn(word, text)


class BuilderChoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".umwayi").mkdir()
        self.by = {"muse": "u-muse-build", "opencode": "u-opencode-build"}

    def choose(self, agent="u-muse-build", platform="muse", helper="opencode", allowed=True, by=None):
        with mock.patch.object(seats, "helper_for", return_value={"helper": helper, "line": None}):
            return seats.builder_choice(self.root, agent, platform, by or self.by, 1000, may_see=lambda n: allowed)

    def test_claude_code_is_never_swapped(self):
        got = seats.builder_choice(self.root, "u-claude-build", "claude-code", self.by, 1000)
        self.assertEqual(got, {"agent": "u-claude-build", "line": None})

    def test_a_platform_that_holds_no_seat_runs_as_named(self):
        got = seats.builder_choice(self.root, "u-x", "kimi", self.by, 1000)
        self.assertEqual(got, {"agent": "u-x", "line": None})

    def test_the_same_helper_in_the_seat_is_no_swap(self):
        got = self.choose(helper="muse")
        self.assertEqual(got, {"agent": "u-muse-build", "line": None})

    def test_another_helper_is_a_swap_to_its_known_builder(self):
        got = self.choose()
        self.assertEqual(got["agent"], "u-opencode-build")
        self.assertEqual(got["line"], seats.LINE_BUILDER_SEATED % (2, "muse", "u-opencode-build", "opencode"))

    def test_the_data_rule_blocks_a_helper_that_may_not_see_the_text(self):
        got = self.choose(allowed=False)
        self.assertEqual(got, {"agent": "u-muse-build", "line": seats.LINE_BUILDER_DATA % (2, "opencode")})

    def test_a_data_rule_that_raises_blocks_too(self):
        def boom(_n):
            raise RuntimeError("x")
        with mock.patch.object(seats, "helper_for", return_value={"helper": "opencode", "line": None}):
            got = seats.builder_choice(self.root, "u-muse-build", "muse", self.by, 1000, may_see=boom)
        self.assertEqual(got["agent"], "u-muse-build")
        self.assertEqual(got["line"], seats.LINE_BUILDER_DATA % (2, "opencode"))

    def test_a_helper_with_no_known_builder_runs_as_named(self):
        got = self.choose(by={"muse": "u-muse-build"})
        self.assertEqual(got["agent"], "u-muse-build")
        self.assertEqual(got["line"], seats.LINE_BUILDER_NO_AGENT % (2, "opencode"))

    def test_no_free_helper_runs_as_named(self):
        got = self.choose(helper=None)
        self.assertEqual(got, {"agent": "u-muse-build", "line": seats.LINE_BUILDER_NONE % 2})

    def test_an_unreadable_routes_file_runs_as_named(self):
        (self.root / ".umwayi" / "routes.json").write_text("{not json", encoding="utf-8")
        got = seats.builder_choice(self.root, "u-muse-build", "muse", self.by, 1000)
        self.assertEqual(got, {"agent": "u-muse-build", "line": seats.LINE_BUILDER_STATE % 2})

    def test_the_default_data_rule_is_the_one_rule(self):
        with mock.patch.object(seats, "reads_user_text", return_value=False) as rule, \
                mock.patch.object(seats, "helper_for", return_value={"helper": "opencode", "line": None}):
            got = seats.builder_choice(self.root, "u-muse-build", "muse", self.by, 1000)
        self.assertEqual(rule.call_args.args[1], "u-opencode-build")
        self.assertEqual(got["agent"], "u-muse-build")

    def test_deploys_data_rule_is_this_rule(self):
        from deploy import accountwire
        from umwayi import datarule
        with mock.patch.object(datarule, "reads_user_text", return_value=True) as rule:
            self.assertTrue(accountwire.reads_user_text(self.root, "u-x", "2026-12-18"))
        rule.assert_called_once_with(self.root, "u-x", "2026-12-18")

    def test_an_unknown_helper_is_not_allowed_to_see_text(self):
        self.assertFalse(seats.reads_user_text(self.root, "u-nobody"))


class BuilderLimitedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".umwayi").mkdir()

    def test_claude_code_and_a_platform_with_no_seat_change_nothing(self):
        for platform in ("claude-code", "kimi"):
            self.assertEqual(seats.builder_limited(self.root, platform, 1000), {"line": None})
        self.assertFalse((self.root / ".umwayi" / "routes.json").exists())

    def test_only_the_helper_that_holds_the_seat_is_marked(self):
        state = rsw.read_state(self.root)
        state["seats"][2] = "opencode"  # muse's home seat now holds another helper: muse did not run there
        with mock.patch.object(rsw, "read_state", return_value=state), \
                mock.patch.object(rsw, "on_run_end", side_effect=AssertionError("must not run")):
            self.assertEqual(seats.builder_limited(self.root, "muse", 1000), {"line": None})

    def test_the_seated_helper_at_its_limit_is_marked_with_the_fixed_phrase_only(self):
        state = rsw.read_state(self.root)
        state["seats"][2] = "muse"
        with mock.patch.object(rsw, "read_state", return_value=state), \
                mock.patch.object(rsw, "on_run_end", return_value={"line": "Switch: a", "switch": None}) as end:
            got = seats.builder_limited(self.root, "muse", 1000)
        self.assertEqual(got, {"line": "Switch: a"})
        self.assertEqual(end.call_args.args[:5], (self.root, 2, 1, seats.LIMIT_TEXT, 1000))

    def test_a_write_that_fails_says_so_and_goes_on(self):
        state = rsw.read_state(self.root)
        state["seats"][2] = "muse"
        with mock.patch.object(rsw, "read_state", return_value=state), \
                mock.patch.object(rsw, "on_run_end", side_effect=OSError("disk")):
            self.assertEqual(seats.builder_limited(self.root, "muse", 1000), {"line": seats.LINE_NOT_WRITTEN})


if __name__ == "__main__":
    unittest.main()
