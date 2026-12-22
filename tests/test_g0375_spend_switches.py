"""G-0375 (guide G-0345 point 1, G-0346 point 4): each step of a slice that spends the owner's subscription requests has its own
switch, off until the owner turns it on, and the slice says so in one line each. The agy probe and its routes ask for plan mode.

Everything runs on temporary folders with fakes. No account, no `modal` and no real CLI exist here."""
from __future__ import annotations

import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, seedqueue, snapshot
from umwayi import clisession, modelrows, routetable, switches

NOW = 1_800_000_000.0


class RuleTests(unittest.TestCase):
    def test_off_unless_turned_on(self):
        for name in switches.NAMES:
            self.assertFalse(switches.is_on(name, {}, set()), name)
            self.assertTrue(switches.is_on(name, {switches.ENV[name]: "1"}, set()), name)
            self.assertTrue(switches.is_on(name, {}, {name}), name)
            self.assertFalse(switches.is_on(name, {switches.ENV[name]: "0"}, {name}), name)  # the old off word beats the flag
        self.assertFalse(switches.is_on("nope", {"nope": "1"}, {"nope"}))

    def test_request_counts_come_from_the_limits_in_the_code(self):
        self.assertEqual(switches.QUEUE_STARTS, seedqueue.MAX_ROWS)
        self.assertEqual(switches.requests("seed_queue"), seedqueue.MAX_ROWS)
        self.assertEqual(switches.requests("model_rows"), modelrows.MAX_ROWS_PER_SLICE)
        self.assertEqual(switches.requests("seed_goal"), 1)
        self.assertEqual(switches.requests("session_probe", 12), 24)

    def test_lines_name_the_switch_the_state_the_count_and_the_command(self):
        off = switches.line("model_rows", False, "self")
        self.assertIn("Switch: model_rows off", off)
        self.assertIn(str(modelrows.MAX_ROWS_PER_SLICE), off)
        self.assertIn("python3 -m deploy.container switch self model_rows on", off)
        on = switches.line("seed_goal", True, "self")
        self.assertIn("Switch: seed_goal on", on)
        self.assertIn("switch self seed_goal off", on)


class FlagTests(unittest.TestCase):
    def test_the_flag_roundtrip_and_unknown_names(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(snapshot.switches_asked(d), set())
            self.assertTrue(snapshot.set_switch(d, "seed_queue", True))
            self.assertEqual(snapshot.switches_asked(d), {"seed_queue"})
            self.assertTrue(snapshot.set_switch(d, "seed_queue", False))
            self.assertEqual(snapshot.switches_asked(d), set())
            self.assertFalse(snapshot.set_switch(d, "nope", True))
            self.assertEqual(os.listdir(d), [])

    def test_the_owner_command_sets_the_flag_and_refuses_a_bad_name_or_word(self):
        project = types.SimpleNamespace(id="toy")
        with tempfile.TemporaryDirectory() as d:
            out = []
            self.assertEqual(container.switch_set(project, d, "model_rows", True, out=out.append)["exit"], 0)
            self.assertEqual(snapshot.switches_asked(d), {"model_rows"})
            self.assertEqual(container.switch_set(project, d, "bad", True, out=out.append)["exit"], 64)
            bad = []
            self.assertEqual(container.main(["switch", "toy", "model_rows", "maybe"], out=bad.append), 64)
            self.assertIn("usage: python3 -m deploy.container switch PROJECT NAME on|off", bad[0])
            with mock.patch("deploy.projects.load", return_value=[]), mock.patch("deploy.projects.find", return_value=project):
                self.assertEqual(container.main(["switch", "toy", "seed_goal", "on", "--store", d], out=out.append), 0)
            self.assertEqual(snapshot.switches_asked(d), {"model_rows", "seed_goal"})


class SliceTests(unittest.TestCase):
    def setUp(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(base, ignore_errors=True))
        self.home, self.store = base / "home", base / "store"
        (self.home / "root" / ".umwayi").mkdir(parents=True)
        (self.home / "root" / "work.txt").write_text("w\n")
        self.proj = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=None, kind="x")
        self.out, self.driver_env = [], {}

    def go(self, environ=None):
        def run(argv, **kw):
            if "deploy.driver" in " ".join(argv):
                self.driver_env = dict(kw.get("env") or {})
            return 0

        step = mock.Mock(return_value={})
        with mock.patch("deploy.container.signin_report", return_value={"lines": [], "deferred": False, "unchecked": [],
                                                                       "installed": ["claude"], "signed": 3}), \
                mock.patch("deploy.container.as_user", side_effect=lambda p, a: a), \
                mock.patch("deploy.container.session_probe_step", step):
            container.run_slice(self.proj, 600, str(self.store), run=run, exists=lambda u: True,
                                environ=dict({"PATH": "/bin"}, **(environ or {})), out=self.out.append, which=lambda c: None,
                                now=lambda: NOW, chown=lambda *a: None, owner_of=lambda p: None, logins=str(self.home))
        return step

    def test_every_switch_off_spends_nothing_and_says_so_in_four_lines(self):
        step = self.go()
        step.assert_not_called()
        lines = [x for x in self.out if x.startswith("Switch: ") and "limits_paused" not in x and "needs_you_panel" not in x]  # G-0396, G-0439: their own lines, on by default
        self.assertEqual([x.split()[1] for x in lines], list(switches.NAMES))
        self.assertTrue(all(" off " in x for x in lines), lines)
        self.assertEqual((self.driver_env.get("UMWAYI_SEED_GOAL"), self.driver_env.get("UMWAYI_SEED_QUEUE")), ("0", "0"))
        self.assertIn(switches.LINE_NEEDS_YOU_ON % "toy", self.out)  # G-0439: on by default, one line and one word for the driver
        self.assertEqual(self.driver_env.get("UMWAYI_NEEDS_YOU_PANEL"), "1")

    def test_the_session_switch_runs_the_sessions_and_not_the_rows(self):
        snapshot.set_switch(self.store, "session_probe", True)
        step = self.go()
        self.assertEqual(step.call_count, 1)
        kw = step.call_args.kwargs
        self.assertEqual((kw["sessions_on"], kw["rows_on"], kw["only"]), (True, False, False))

    def test_the_rows_switch_runs_the_rows_and_not_the_sessions(self):
        snapshot.set_switch(self.store, "model_rows", True)
        kw = self.go().call_args.kwargs
        self.assertEqual((kw["sessions_on"], kw["rows_on"]), (False, True))

    def test_the_seed_switches_reach_the_driver_child_and_nothing_else_changes(self):
        snapshot.set_switch(self.store, "seed_goal", True)
        snapshot.set_switch(self.store, "seed_queue", True)
        step = self.go()
        step.assert_not_called()
        self.assertEqual((self.driver_env["UMWAYI_SEED_GOAL"], self.driver_env["UMWAYI_SEED_QUEUE"]), ("1", "1"))
        self.assertTrue(any("on (spends up to 10 requests" in x for x in self.out))

    def test_the_only_this_flag_is_the_owners_go_with_every_switch_off(self):
        snapshot.set_session_probe_only(self.store, True)
        kw = self.go().call_args.kwargs
        self.assertEqual((kw["only"], kw["sessions_on"]), (True, True))
        self.assertTrue(kw["rows_on"] or kw["only"])

    def test_the_old_off_word_still_turns_a_flagged_switch_off(self):
        snapshot.set_switch(self.store, "session_probe", True)
        self.go({"UMWAYI_SESSION_PROBE": "0"}).assert_not_called()


class AgyTests(unittest.TestCase):
    def test_the_agy_probe_and_routes_ask_for_plan_mode(self):
        self.assertEqual(clisession.turn_argv("agy", "/bin/agy", "hi", None, False)[:3], ["/bin/agy", "--mode", "plan"])
        self.assertEqual(modelrows.turn_argv("agy", "/bin/agy", "gemini-4-hydrogen-low", "hi")[:3], ["/bin/agy", "--mode", "plan"])
        self.assertEqual(routetable.ROUTES["antigravity"].readonly_flags, ("--mode", "plan"))
        self.assertEqual(routetable.ROUTES["antigravity"].write_flags, ())


if __name__ == "__main__":
    unittest.main()
