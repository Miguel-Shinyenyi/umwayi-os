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

    def run_slice(self, told_lines):
        """The real run_slice with the sign in report, the probes and the session step stood in; returns what the check, the line and the child saw."""
        base = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, base, True)
        home = os.path.join(base, "home")
        os.makedirs(os.path.join(home, "root", ".umwayi"))
        proj = SimpleNamespace(id="toy", user="umwayi-toy", home=home, enabled=True, owner=None, kind="x")
        seen = {"env": {}, "runs": [], "check": []}
        sentinel = (1, "Failed to initialize session", False)

        def child(argv, **kw):
            if "deploy.driver" in " ".join(argv):
                seen["env"] = dict(kw.get("env") or {})
            return 0

        def marks(project_, states, out, **kw):
            if told_lines:
                kw["told"].append(True)
            return []

        def fake_run(project_, environ, which):
            seen["runs"].append(1)
            return sentinel

        with mock.patch.object(container, "signin_report", return_value={"lines": [], "deferred": False, "unchecked": [], "installed": ["claude"], "signed": 3}), \
                mock.patch.object(container, "as_user", side_effect=lambda p_, a: a), \
                mock.patch.object(container, "session_probe_step", mock.Mock(return_value={})), \
                mock.patch.object(container, "copilot_run", side_effect=fake_run), \
                mock.patch.object(container, "signin_marks", side_effect=marks), \
                mock.patch.object(container, "copilot_check", side_effect=lambda p_, e, w, m, result=None: seen["check"].append(result) or "check line"):
            container.run_slice(proj, 600, os.path.join(base, "store"), run=child, exists=lambda u: True, environ={"PATH": "/bin", "UMWAYI_PROBE": "1"},
                                out=lambda t: None, which=lambda c: None, now=lambda: 1_800_000_000, chown=lambda *a: None,
                                owner_of=lambda p_: None, logins=home)
        seen["sentinel"] = sentinel
        return seen

    def test_the_slice_runs_the_check_once_and_both_read_it(self):
        seen = self.run_slice(False)
        self.assertEqual(len(seen["runs"]), 1)  # one run of the check in the slice
        self.assertEqual(seen["check"], [seen["sentinel"]])  # the line reads that same result, not a second run
        self.assertEqual(seen["env"].get(container.COPILOT_ENV), "fail")  # and the child's probe reads its verdict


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

    def test_the_child_is_told_whether_the_early_pass_said_its_lines(self):
        quiet = CopilotOneResult.run_slice(self, False)
        self.assertEqual(quiet["env"].get(container.driver.SIGNIN_SAID_ENV), "0")  # nothing said: the driver says all of it
        spoke = CopilotOneResult.run_slice(self, True)
        self.assertEqual(spoke["env"].get(container.driver.SIGNIN_SAID_ENV), "1")  # said: the driver repeats nothing

    def test_the_bedrock_line_names_no_owner_step(self):
        out = []
        container.signin_lines(SimpleNamespace(id="toy"), {}, {"bedrock-aider": ["u-x"]}, out.append)
        self.assertNotIn("aws configure", out[0])
        self.assertIn("no sign in is asked of the owner", out[0])  # a NotIn alone passes on an empty line: the new words must be there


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
        # G-0686d (R3-09): the counts per cause first, then each cause once with its names (the old line repeated the cause for every name)
        self.assertIn("Did not run: 2 agents. By cause: off 1, seat drawn as builder, no run record 1.", text)
        self.assertIn("Did not run, off: a.", text)
        self.assertIn("Did not run, seat drawn as builder, no run record: b.", text)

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
                    mock.patch("umwayi.rolerotation.used_agents_today", lambda root, kind: {"u-a": 2} if kind == "builder" else {}):  # G-0686d (R3-09): the seats are counted per agent
                got = d.idle_whys(["u-a", "u-b", "u-c"], agents)
            self.assertEqual(got, {"u-a": "seat drawn as builder, no run record", "u-b": "usage_limit", "u-c": "not drawn"})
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


class LedgerRows(unittest.TestCase):
    def driver_case(self):
        from tests import test_deploy_driver as base

        class T(base.Case):
            def runTest(self):
                pass
        case = T()
        case.setUp()
        self.addCleanup(case.tearDown)
        d = case.driver()
        d.root.mkdir(parents=True, exist_ok=True)
        return case, d

    def test_lv_x1_the_last_lines_of_a_failed_usage_check_are_shown_redacted(self):
        text = "first\nusage refresh failed\nrequest to vendor failed token=abcdefghijklmnopqrstuvwxyz0123456789\nconnection reset by peer"
        with tempfile.TemporaryDirectory() as home:
            got = container.status_tail("muse", {}, project(home), lambda n: "/bin/" + n, lambda argv, **kw: (1, text), count=2)
        self.assertLessEqual(len(got), 2)  # the token line was mostly a secret: the scrub drops it
        self.assertEqual(got[-1], "connection reset by peer")
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz0123456789", " ".join(got))

    def test_lv_x1_the_tail_line_is_in_the_report(self):
        it = iter([1, 1, 1])
        with tempfile.TemporaryDirectory() as home, mock.patch.object(container, "_user_exists", return_value=True), \
                mock.patch.object(container, "status_head", return_value='exit 1, status_head: "muse usage: usage refresh failed"'):
            rep = container.signin_report(project(home), {}, lambda n: "/bin/" + n if n == "muse" else None, lambda argv, **kw: next(it),
                                          lambda argv, **kw: (1, "a\nusage refresh failed: timeout"), panel_helpers=("muse",))
        self.assertTrue(any("usage check last lines:" in x and "timeout" in x for x in rep["lines"]), rep["lines"])

    def test_ra_4_and_ra_13_a_gap_row_after_24_hours_once(self):
        from umwayi import taskqueue
        out = []
        with tempfile.TemporaryDirectory() as root:
            conds = {"gemini": "gemini is not installed: plan its repair"}
            self.assertEqual(signinwatch.gap_watch(root, conds, 1000, "2026-12-26", out.append), [])  # first sight: the clock starts
            self.assertEqual(signinwatch.gap_watch(root, conds, 1000 + 3600, "2026-12-26", out.append), [])
            made = signinwatch.gap_watch(root, conds, 1000 + signinwatch.GAP_AFTER_S, "2026-12-26", out.append)
            self.assertEqual(len(made), 1)
            self.assertEqual(signinwatch.gap_watch(root, conds, 1000 + 2 * signinwatch.GAP_AFTER_S, "2026-12-26", out.append), [])  # filed once
            self.assertEqual(len(taskqueue.list_rows(root, status="open", kind="task")), 1)
            self.assertTrue(any("one gap row was queued" in x for x in out), out)
            signinwatch.gap_watch(root, {}, 5000, "2026-12-26", out.append)  # cured: forgotten
            self.assertEqual(signinwatch.load(os.path.join(root, ".umwayi", signinwatch.GAP_FILE))["clis"], {})

    def test_ra_13_and_ra_4_the_driver_names_the_conditions(self):
        _case, d = self.driver_case()
        seen = {}
        by = {"gemini": ["g-a"], "bedrock-aider": ["b-a"]}
        with mock.patch.object(signinwatch, "agents_by_cli", lambda root: by), mock.patch("shutil.which", lambda n: None), \
                mock.patch.object(roleseats, "not_ready", lambda root, **k: {"b-a": "exit_2"}), \
                mock.patch.object(signinwatch, "gap_watch", lambda root, conds, now, when, out, **k: seen.update(conds) or []):
            d.helper_gaps(now=1)
        self.assertEqual(sorted(seen), ["bedrock-aider", "gemini"])

    def test_rb_22_a_builder_line_beside_the_judge_line(self):
        _case, d = self.driver_case()
        rows = [{"a": "u-b", "r": "builder", "o": "ok", "t": 1}, {"a": "u-j", "r": "judge", "o": "ok", "t": 1}]
        with mock.patch.object(agentresults, "read", lambda root, *a: rows), \
                mock.patch("deploy.shadow.context_facts", lambda root, agent, cache: ("", "Panel: judge %s has context yes, code map yes, main goal yes." % agent)), \
                mock.patch("umwayi.research.load", lambda root: [1, 2, 3]):
            got = d.builder_lines()
        self.assertEqual(got, ["Panel: builder u-b has context yes, code map yes, main goal yes, research 3."])

    def test_rb_23_the_flow_step_counts_line(self):
        from deploy import rootstate
        _case, d = self.driver_case()
        state = rootstate.RootState(False, 0, (), {("G-1", "T-01"): "merged", ("G-1", "T-02"): "queued", ("G-2", "T-01"): "failed",
                                                   ("G-3", "T-01"): "needs owner"}, ("G-4",), {})
        with mock.patch.object(rootstate, "read", lambda root, day: state):
            line = d.flow_counts()
        self.assertIn("Owner flow steps: 1 done, 2 waiting, 1 failed; 1 plan(s) wait for approval.", line)


if __name__ == "__main__":
    unittest.main()
