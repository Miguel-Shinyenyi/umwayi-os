"""G-0350 lane B: the odd lines of the real Modal slice logs. Fakes only."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from deploy import boot, container
from tests.test_g0343_first_goal_bootstrap import Fakes, TODAY


class P:
    id = "self"
    user = "umwayi-self"
    home = "/nonexistent"


class VersionWords(unittest.TestCase):
    def run_with(self, out, err, code=0):
        done = subprocess.CompletedProcess(["x"], code, stdout=out, stderr=err)
        with mock.patch.object(container.subprocess, "run", return_value=done) as m:
            word = container._version_of("/usr/bin/x")
        return word, m.call_args.kwargs["env"]

    def test_stdout_version(self):
        self.assertEqual(self.run_with("opencode v2.3.0\n", "")[0], "2.3.0")

    def test_stderr_version_when_stdout_is_empty(self):
        self.assertEqual(self.run_with("", "opencode 2.1.346\n")[0], "2.1.346")

    def test_no_number_or_a_failed_exit_is_unknown(self):
        self.assertEqual(self.run_with("", "")[0], "unknown")
        self.assertEqual(self.run_with("1.2.3", "", code=1)[0], "unknown")

    def test_every_writable_folder_is_a_scratch_folder(self):
        env = self.run_with("1.2.3", "")[1]
        for key in ("HOME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
            self.assertEqual(env[key], env["HOME"], key)


class PanelLine(unittest.TestCase):
    def test_a_checkable_count_keeps_the_old_words(self):
        self.assertIn("will do nothing in this container", container.panel_short_line("self", 0))

    def test_some_signed_in_the_panel_goes_on_not_nothing(self):  # G-0619 1j
        text = container.panel_short_line("self", 2)
        self.assertIn("2 of 3 panel platforms signed in", text)
        self.assertNotIn("will do nothing", text)
        self.assertIn("sits out its seats", text)

    def test_an_unchecked_helper_is_not_called_out(self):
        text = container.panel_short_line("self", 2, 1)
        self.assertIn("2 of 3 panel platforms signed in, 1 not checkable", text)
        self.assertNotIn("will do nothing", text)

    def test_report_counts_unchecked_panel_helpers(self):
        rep = container.signin_report(P(), {}, which=lambda n: "/bin/" + n if n == "opencode" else None,
                                      run=lambda *a, **k: 0, panel_helpers=("claude", "muse", "opencode"))  # G-0632: the CLI path, for a panel of CLI helpers
        self.assertEqual((rep["signed"], rep["unchecked"], rep["deferred"]), (0, 1, False))

    def test_report_says_deferred_before_the_user_exists(self):
        with mock.patch.object(container, "_user_exists", return_value=False):
            rep = container.signin_report(P(), {}, which=lambda n: "/bin/" + n if n == "claude" else None,
                                          run=container._run, fallback={})
        self.assertTrue(rep["deferred"])

    def run_slice(self, first, second):
        reports = iter([first, second])
        out = []
        store = mock.Mock()
        proj = SimpleNamespace(id="self", user="umwayi-self", home=tempfile.mkdtemp(), enabled=True, owner="a" * 16)
        with mock.patch.object(container, "signin_report", side_effect=lambda *a, **k: next(reports)), \
                mock.patch.object(container.snapshot, "take_lease", return_value=False), \
                mock.patch.object(container, "helper_versions", return_value={}):
            container.run_slice(proj, 10, store, out=out.append, which=lambda n: "/bin/" + n, logins=None)
        return "\n".join(out)

    def test_no_panel_line_while_the_check_is_deferred(self):
        deferred = {"lines": [], "signed": 0, "installed": True, "unchecked": 1, "deferred": True}
        self.assertNotIn("panel platforms", self.run_slice(deferred, deferred))

    def test_a_checked_report_still_prints_the_line(self):
        checked = {"lines": [], "signed": 2, "installed": True, "unchecked": 1, "deferred": False}
        self.assertIn("2 of 3 panel platforms signed in, 1 not checkable", self.run_slice(checked, checked))


class BootNoPlan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Fakes(Path(self.tmp.name))

    def test_a_goal_command_that_ended_with_a_code_makes_no_wait_line(self):
        def run(argv):
            self.f.goals.append("G-0001")
            return 3
        self.assertTrue(boot.step(**self.f.kwargs(run=run)))
        text = "\n".join(self.f.out)
        self.assertIn("no plan was made (the goal command ended with code 3)", text)
        self.assertNotIn(boot.LINE_WAITS, self.f.out)
        self.assertNotIn("approve it yourself", text)
        self.assertEqual([c for c in self.f.calls if c[0] == "approve"], [])

    def test_a_clean_code_still_waits_for_approval(self):
        self.f.plan_ok_value = False
        boot.step(**self.f.kwargs())
        self.assertIn(boot.LINE_WAITS, self.f.out)


class LoopEndWords(unittest.TestCase):
    def end(self, goals, kept):
        from umwayi import goalloop
        with mock.patch.object(goalloop.gs, "list_goals", return_value=goals), \
                mock.patch.object(goalloop, "_tasks_of_open_goal", return_value=kept):
            return goalloop._end_all(SimpleNamespace(root=Path(".")), SimpleNamespace(note=lambda *a: None))[0]

    def test_no_approved_goal_does_not_claim_that_work_is_merged(self):
        code, line = self.end([], None)
        self.assertEqual(code, 0)
        self.assertIn("No goal is approved", line)
        self.assertNotIn("merged", line)

    def test_a_goal_that_is_not_approved_counts_as_none(self):
        self.assertIn("No goal is approved", self.end(["G-0001"], None)[1])

    def test_all_tasks_merged_keeps_the_old_line(self):
        self.assertIn("is merged", self.end(["G-0001"], [{"state": "merged"}])[1])


if __name__ == "__main__":
    unittest.main()
