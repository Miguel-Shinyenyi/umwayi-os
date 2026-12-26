"""G-0354: Boot says why it skipped (Q-0992), a try that made no plan frees the day marker (Q-0994), and OpenCode counts as
signed in when its login files are present and its credentials import worked (Q-0995). Fakes only."""
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

from deploy import boot, container
from tests.test_g0343_first_goal_bootstrap import Fakes, TODAY


class SkipLineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot54-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)

    def skipped(self, **over):
        self.f.out.clear()
        self.assertFalse(boot.step(**self.f.kwargs(**over)))
        return [ln for ln in self.f.out if ln.startswith("Boot:")]

    def test_a_try_already_made_today_says_so(self):
        marker = Path(self.f.root) / ".umwayi" / f"boot-{TODAY}"
        marker.parent.mkdir(parents=True)
        marker.write_text("x\n")
        with mock.patch.object(boot, "DAY_LIMIT", True):  # G-0384: the day limit is off by the owner's word; this tests it back on
            lines = self.skipped()
        self.assertEqual(len(lines), 1)
        self.assertIn(f"boot-{TODAY}", lines[0])

    def test_a_goal_in_play_is_named_with_its_state(self):
        from unittest import mock
        with mock.patch("umwayi.goalstate.list_goals", return_value=["G-0001"]), \
                mock.patch("umwayi.goalstate.read_goal", return_value={"plan": None, "approved": False, "stopped": None,
                                                                       "refused": None}):
            lines = self.skipped(no_goal=lambda root: False)
        self.assertEqual(len(lines), 1)
        self.assertIn("G-0001 (has no plan)", lines[0])
        self.assertIn("goal stop G-0001", lines[0])

    def test_a_goal_in_play_that_cannot_be_read_still_gets_one_plain_line(self):
        lines = self.skipped(no_goal=lambda root: False)
        self.assertEqual(lines, [boot.LINE_SKIP_PLAIN])

    def test_no_plannable_row_and_the_cap_each_say_so(self):
        self.assertEqual(self.skipped(plannable=lambda root: 0), [boot.LINE_SKIP_NOTHING])
        self.assertEqual(self.skipped(spent_uu=None), [boot.LINE_SKIP_SPEND])

    def test_the_owners_own_switches_stay_silent(self):
        for over in ({"environ": {boot.ENV: "0"}}, {"kill_stopped": True}, {"stop_asked": True}):
            self.f.out.clear()
            self.assertFalse(boot.step(**self.f.kwargs(**over)))
            self.assertEqual(self.f.out, [])


class UnplannedTryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-boot54-")
        self.addCleanup(tmp.cleanup)
        self.f = Fakes(tmp.name)
        self.marker = Path(self.f.root) / ".umwayi" / f"boot-{TODAY}"

    def test_a_goal_made_but_not_planned_frees_the_marker_and_says_it_is_unplanned(self):
        started = boot.step(**self.f.kwargs(run=lambda argv: (self.f.run(argv), 3)[1]))
        self.assertTrue(started)
        self.assertFalse(self.marker.exists())
        self.assertTrue(any("G-0001 was made but has no plan" in ln for ln in self.f.out))

    def test_a_try_that_made_a_plan_keeps_the_marker(self):
        self.assertTrue(boot.step(**self.f.kwargs()))
        self.assertTrue(self.marker.exists())


class OpenCodeTests(unittest.TestCase):
    def report(self, ok):
        project = types.SimpleNamespace(id="toy", user="umwayi-toy", home="/h", enabled=True, owner=None)
        which = lambda name: "/bin/opencode" if name == "opencode" else None  # noqa: E731
        return container.signin_report(project, {}, which, lambda argv, **kw: 0, None, opencode_ok=ok)

    def test_login_files_and_a_good_import_count_it_as_signed_in(self):
        report = self.report(True)
        self.assertEqual(report["signed"], 1)
        self.assertEqual(report["unchecked"], 0)
        # G-0686d (R1-09): `assumed`, not `signed in`, until the sign in probe has run
        self.assertIn("project toy: helper opencode: assumed signed in (login files present, credentials import ok; no status command, so the sign in probe has not proven it yet).",
                      report["lines"])

    def test_without_them_it_stays_installed_and_unchecked(self):
        report = self.report(False)
        self.assertEqual((report["signed"], report["unchecked"]), (0, 1))
        self.assertTrue(any("sign_in_unchecked" in ln for ln in report["lines"]))

    def test_three_of_three_prints_no_not_checkable_text(self):
        self.assertNotIn("not checkable", container.panel_short_line("toy", 3, 0))
