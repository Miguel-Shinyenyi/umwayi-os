"""G-0681e (e2e33): start order, sign-in noise and the slice summary. Fakes only, no network, no subprocess."""
from __future__ import annotations

import datetime
import os
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import container, signin_assist, signinwatch
from umwayi import agentresults, roleseats


def project(home):
    return SimpleNamespace(id="toy", user="u", home=home, owner=None)


class WorkingFolder(unittest.TestCase):
    def test_copilot_check_and_probe_start_in_the_project_home(self):
        seen = []

        def run(argv, **kw):
            seen.append(kw.get("cwd"))
            return subprocess.CompletedProcess(argv, 0, stdout=b"ok", stderr=b"")
        with tempfile.TemporaryDirectory() as home:
            p = project(home)
            container.copilot_check(p, {"UMWAYI_PROBE": "1"}, lambda c: "/c", (), runner=run)
            container.signin_probe(p, {"UMWAYI_PROBE": "1"}, lambda n: "/bin/" + n, runner=run)("vibe")
            self.assertEqual(seen, [home, home])


class CopilotOneResult(unittest.TestCase):
    def test_a_failing_check_cannot_give_signed_in_in_the_same_slice(self):
        def run(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, stdout=b"Failed to initialize session", stderr=b"")
        with tempfile.TemporaryDirectory() as home:
            p = project(home)
            env = {"UMWAYI_PROBE": "1"}
            result = container.copilot_run(p, env, lambda c: "/c", run)
            self.assertEqual(container.copilot_word(result), "fail")
            env[container.COPILOT_ENV] = "fail"
            calls = []
            probe = container.signin_probe(p, env, lambda n: "/bin/" + n,
                                           runner=lambda argv, **kw: calls.append(argv) or subprocess.CompletedProcess(argv, 0, stdout=b"ok", stderr=b""))
            self.assertIsNone(probe("copilot"))  # not True: the probe was not even asked
            self.assertEqual(calls, [])
            line = container.copilot_check(p, env, lambda c: "/c", (), result=result)
            self.assertIn("exit 1", line)

    def test_a_passing_check_leaves_the_probe_to_decide(self):
        ok = (0, "hi", False)
        self.assertEqual(container.copilot_word(ok), "ok")
        self.assertEqual(container.copilot_word((None, "", True)), "fail")
        self.assertEqual(container.copilot_word(None), "")

    def test_the_slice_runs_the_check_once_and_both_read_it(self):
        src = __import__("pathlib").Path(container.__file__).read_text(encoding="utf-8")
        self.assertEqual(src.count("copilot_run(project, environ, which)"), 1)
        self.assertIn("result=cop_result", src)


class UsageRetry(unittest.TestCase):
    which = staticmethod(lambda n: "/bin/" + n if n == "muse" else None)

    def report(self, codes):
        it = iter(codes)
        with tempfile.TemporaryDirectory() as home, mock.patch.object(container, "_user_exists", return_value=True), \
                mock.patch.object(container, "status_head", return_value='exit 1, status_head: "muse usage: usage refresh failed"'):
            return container.signin_report(project(home), {}, self.which, lambda argv, **kw: next(it), lambda *a, **k: "x", panel_helpers=("muse",))

    def test_a_refresh_that_works_on_the_third_try_is_signed_in(self):
        rep = self.report([1, 1, 0])
        self.assertTrue(rep["states"]["muse"])
        self.assertTrue(any("usage check passed on try 3 of 3" in x for x in rep["lines"]), rep["lines"])

    def test_a_refresh_that_keeps_failing_is_not_known_and_names_no_owner_step(self):
        rep = self.report([1, 1, 1])
        self.assertNotIn("muse", rep["states"])
        text = "\n".join(rep["lines"])
        self.assertIn("state not_known", text)
        self.assertNotIn("muse login", text)
        self.assertIn("no sign in is asked of the owner", text)

    def test_state_of_asks_again_by_itself(self):
        waits, codes = [], iter([1, 0])

        def runner(argv, **kw):
            c = next(codes)
            return SimpleNamespace(returncode=c, stdout=b"usage refresh failed" if c else b"ok", stderr=b"")
        word = signin_assist.state_of("muse", "/h", {}, runner, lambda p: "/bin/" + p, wait=waits.append)
        self.assertEqual(word, signin_assist.SIGNED)
        self.assertEqual(waits, [signin_assist.USAGE_RETRY_S])


class StartOrder(unittest.TestCase):
    def test_deferred_checks_are_one_line(self):
        with mock.patch.object(container, "_user_exists", return_value=False):
            rep = container.signin_report(project("/nonexistent"), {}, lambda n: "/bin/" + n if n in ("claude", "muse", "codex") else None,
                                          run=container._run, fallback={})
        deferred = [x for x in rep["lines"] if "sign in check deferred" in x]
        self.assertEqual(len(deferred), 1)
        self.assertIn("claude, muse, codex", deferred[0])

    def test_the_early_pass_is_silent_before_the_seed_step_and_the_driver_is_told(self):
        def load():
            raise FileNotFoundError("agents.yaml")
        out, told = [], []
        with tempfile.TemporaryDirectory() as home:
            container.signin_marks(project(home), {"claude": True}, out.append, load=load, early=True, told=told)
        self.assertEqual((out, told), ([], []))
        src = __import__("pathlib").Path(container.__file__).read_text(encoding="utf-8")
        self.assertIn("early=True, told=early_told", src)

    def test_the_bedrock_line_names_no_owner_step(self):
        out = []
        container.signin_lines(SimpleNamespace(id="toy"), {}, {"bedrock-aider": ["u-x"]}, out.append)
        self.assertNotIn("aws configure", out[0])


class OutOfUsage(unittest.TestCase):
    def test_a_helper_whose_agents_are_all_marked_is_listed(self):
        with tempfile.TemporaryDirectory() as root:
            roleseats.mark_not_ready(root, "d-a", "usage_limit", now=1000)
            roleseats.mark_not_ready(root, "d-b", "usage_limit", now=1000)
            roleseats.mark_not_ready(root, "c-a", "usage_limit", now=1000)
            by_cli = {"droid": ["d-a", "d-b"], "cursor": ["c-a", "c-b"]}
            self.assertEqual(signinwatch.out_of_usage(root, by_cli, now=1001), ["droid"])


class SummaryWords(unittest.TestCase):
    def test_every_idle_agent_gets_a_cause_word(self):
        tab = agentresults.table([], [("a", "x"), ("b", "y")])
        tab["why"] = {"a": "off", "b": "seat drawn as builder, no run record"}
        text = "\n".join(agentresults.render(tab))
        self.assertIn("Did not run: a (off), b (seat drawn as builder, no run record).", text)

    def test_the_driver_words(self):
        from tests import test_deploy_driver as base

        class T(base.Case):
            def runTest(self):
                pass
        case = T()
        case.setUp()
        try:
            d = case.driver()
            d.root.mkdir(parents=True, exist_ok=True)
            agents = [SimpleNamespace(name="u-a", platform="opencode", provider=None), SimpleNamespace(name="u-b", platform="droid", provider=None),
                      SimpleNamespace(name="u-c", platform="vibe", provider=None)]
            with mock.patch.object(roleseats, "not_ready", lambda root: {"u-b": "usage_limit"}), \
                    mock.patch("umwayi.rolerotation.used_today", lambda root, kind: {"opencode": 2} if kind == "builder" else {}):
                got = d.idle_whys(["u-a", "u-b", "u-c"], agents)
            self.assertEqual(got, {"u-a": "seat drawn as builder, no run record", "u-b": "usage_limit", "u-c": "no seat"})
        finally:
            case.tearDown()


class OldPlanKept(unittest.TestCase):
    def test_a_young_old_plan_is_kept_and_an_older_one_is_stopped(self):
        from tests import test_deploy_driver as base
        from deploy import rootstate
        from umwayi import goalstate as gs

        class T(base.Case):
            def runTest(self):
                pass
        case = T()
        case.setUp()
        try:
            approved = {"G-0001": False, "G-0002": False, "G-0003": True}
            state = rootstate.RootState(False, 0, (), {}, ("G-0001", "G-0002"), {})
            days = {"G-0001": datetime.date(2026, 12, 11), "G-0002": datetime.date(2026, 12, 1)}  # the fixture day is 2026-12-11
            stops = []
            d = case.driver(goal_stop=lambda root, goal: stops.append(goal) or True)
            with mock.patch.object(rootstate, "read", lambda root, day: state), mock.patch.object(gs, "list_goals", lambda root: sorted(approved)), \
                    mock.patch.object(gs, "read_goal", lambda root, name: {"approved": approved[name], "plan": {"t": 1}}), \
                    mock.patch.object(rootstate, "created_day", lambda root, goal: days.get(goal)):
                self.assertEqual(d.stop_old_plans(), ["G-0002"])
            self.assertEqual(stops, ["G-0002"])
            self.assertTrue(any("kept for the panel's vote at a lower priority" in x and "G-0001" in x for x in case.out), case.out)
        finally:
            case.tearDown()


if __name__ == "__main__":
    unittest.main()
