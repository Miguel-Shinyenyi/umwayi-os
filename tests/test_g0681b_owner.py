"""G-0681b: shadow mode has no user, so no routable wait is a line for the owner (e2e33)."""
import types
import unittest
from unittest import mock

from deploy import container, panelstep
from umwayi import gapfeed, goalloop, needsyou


class OwnerCauseTests(unittest.TestCase):
    def cause(self, cause):
        return mock.patch.object(needsyou.gs, "view", return_value={"G-1": types.SimpleNamespace(tasks={"T-01": types.SimpleNamespace(cause=cause)})})

    def test_routed_causes_are_the_panels_in_shadow_mode_only(self):
        for c in needsyou.SHADOW_ROUTED:
            with self.cause(c):
                self.assertIsNone(needsyou.owner_cause("r", "G-1", "T-01", "config", shadow=True), c)
        with self.cause("helper_denied"):
            self.assertEqual(needsyou.owner_cause("r", "G-1", "T-01", "config"), "helper_denied")  # outside shadow mode it is as before

    def test_real_owner_decisions_stay_the_owners_in_shadow_mode(self):
        for c in ("budget_said_ask", "broker_lost", "guard_file_changed", "unchecked_tool_call", "pull_request_closed", "provenance_not_recorded"):
            with self.cause(c):
                self.assertEqual(needsyou.owner_cause("r", "G-1", "T-01", "unclear", shadow=True), c)

    def test_worktree_cap_text_does_not_say_a_person_chooses(self):
        row = needsyou.TABLE["worktree_cap"]
        self.assertEqual(row[0], needsyou.PANEL)
        self.assertNotIn("owner chooses", " ".join(row))

    def test_gapfeed_shadow_causes_are_routed(self):
        self.assertLessEqual(set(gapfeed.SHADOW_CAUSES), set(needsyou.SHADOW_ROUTED))


class LoopTests(unittest.TestCase):
    def ctx(self):
        return types.SimpleNamespace(root="r", said=[], say=lambda *a: None, now=0)

    def test_a_routed_wait_is_not_on_the_owner_list_in_shadow_mode(self):
        with mock.patch.object(goalloop.gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value=None):
            self.assertTrue(goalloop._shadow_panel(self.ctx(), "G-1", "T-01", "leftover"))
        with mock.patch.object(goalloop.gl, "_shadow_run", return_value=False), mock.patch.object(needsyou, "owner_cause", return_value=None):
            self.assertFalse(goalloop._shadow_panel(self.ctx(), "G-1", "T-01", "leftover"))
        with mock.patch.object(goalloop.gl, "_shadow_run", return_value=True), mock.patch.object(needsyou, "owner_cause", return_value="budget_said_ask"):
            self.assertFalse(goalloop._shadow_panel(self.ctx(), "G-1", "T-01", "ask"))

    def test_the_short_list_is_one_line(self):
        items = [f"goal G-M{n:04d} task T-01 needs you (leftover): umwayi goal answer G-M{n:04d} T-01 yes|no" for n in range(15)]
        text = goalloop._short_items(items)
        self.assertNotIn("\n", text)
        self.assertNotIn("umwayi goal answer", text)
        self.assertIn("G-M0000 T-01 (leftover)", text)
        self.assertTrue(text.endswith("and 3 more"))

    def test_the_handled_line_names_no_command(self):
        self.assertNotIn("umwayi goal", goalloop.SHADOW_GAP_WORDS)


class PanelTests(unittest.TestCase):
    def test_left_line_has_no_owner_in_shadow_mode(self):
        with mock.patch.object(panelstep.panelbackup, "shadow_on", return_value=True):
            line = panelstep.left_line("r", "G-1", "T-01", "leftover", "owner_cause")
        self.assertNotIn("owner", line.replace("owner_cause", ""))
        with mock.patch.object(panelstep.panelbackup, "shadow_on", return_value=False):
            self.assertIn("is left to the owner", panelstep.left_line("r", "G-1", "T-01", "leftover", "x"))

    def test_config_wait_goes_to_a_gap_row(self):
        fed = []
        with mock.patch.object(gapfeed, "shadow_cause", return_value=True), \
                mock.patch.object(panelstep.gs if hasattr(panelstep, "gs") else needsyou.gs, "view",
                                  return_value={"G-1": types.SimpleNamespace(tasks={"T-01": types.SimpleNamespace(cause="helper_denied")})}), \
                mock.patch("umwayi.goal.handled_gap", side_effect=[None, ("Q-1", 1, 6)]), \
                mock.patch.object(gapfeed, "feed", side_effect=lambda *a: fed.append(a)), \
                mock.patch.object(panelstep.shadow, "log_today", return_value="d"):
            got = panelstep._shadow_cause_gap("r", "G-1", "T-01", "config", None, print)
        self.assertEqual(got[0], "handed")
        self.assertEqual(fed[0][3:5], ("config", (("cause", {"word": "helper_denied"}),)))


class LoginTests(unittest.TestCase):
    def test_login_line_is_a_fixed_cause_in_shadow_mode(self):
        project = types.SimpleNamespace(root="r")
        with mock.patch("umwayi.panelbackup.shadow_on", return_value=True):
            for name in ("muse", "bedrock"):
                text = container.signin_repair(project, name)
                self.assertNotIn("muse login", text)
                self.assertNotIn("aws configure", text)
        with mock.patch("umwayi.panelbackup.shadow_on", return_value=False):
            self.assertIn("aws configure", container.signin_repair(project, "bedrock"))


class SigninGapTests(unittest.TestCase):
    def run_gap(self, shadow, missing, now, since, closed=False):
        import json
        import tempfile
        from pathlib import Path
        from umwayi import taskqueue
        said, added = [], []
        with tempfile.TemporaryDirectory() as d:
            if since is not None:
                Path(d, ".umwayi").mkdir()
                Path(d, container.SIGNIN_SINCE_FILE).write_text(json.dumps(since))
            fake = types.SimpleNamespace(id="Q-1")
            with mock.patch("umwayi.panelbackup.shadow_on", return_value=shadow), \
                    mock.patch.object(gapfeed, "closed_gap", return_value=closed), mock.patch.object(gapfeed, "is_full", return_value=False), \
                    mock.patch.object(taskqueue, "add_row", side_effect=lambda *a: (added.append(a), (fake, True))[1]), \
                    mock.patch("deploy.shadow.log_today", return_value="2026-12-25"):
                got = container.signin_gap(types.SimpleNamespace(), d, missing, now, said.append)
            kept = json.loads(Path(d, container.SIGNIN_SINCE_FILE).read_text()) if Path(d, container.SIGNIN_SINCE_FILE).is_file() else None
        return got, said, added, kept

    def test_a_gap_row_after_24_hours_only(self):
        got, said, added, kept = self.run_gap(True, {"muse"}, 1000, None)
        self.assertEqual((got, added, kept["since"]), ([], [], {"muse": 1000}))  # first sight: the time starts
        got, said, added, kept = self.run_gap(True, {"muse"}, 1000 + container.SIGNIN_GAP_S, {"since": {"muse": 1000}})
        self.assertEqual(got, ["Q-1"])
        self.assertEqual(len(added), 1)
        self.assertIn("helper muse", added[0][2])
        self.assertIn("(reason config)", said[0])

    def test_signed_in_loses_its_time_and_no_row_outside_shadow_mode(self):
        got, _said, added, kept = self.run_gap(True, set(), 5, {"since": {"muse": 1}})
        self.assertEqual((got, added, kept), ([], [], {"since": {}, "queued": {}}))
        got, _said, added, _kept = self.run_gap(False, {"muse"}, 10 ** 9, {"since": {"muse": 1}})
        self.assertEqual((got, added), ([], []))


    def test_a_closed_row_is_queued_again_after_seven_days(self):
        t0 = 10 ** 6
        state = {"since": {"muse": 1}, "queued": {"muse": t0}}
        got, _said, added, _kept = self.run_gap(True, {"muse"}, t0 + container.SIGNIN_AGAIN_S - 1, state, closed=True)  # fake clock: one second early
        self.assertEqual((got, added), ([], []))
        got, said, added, kept = self.run_gap(True, {"muse"}, t0 + container.SIGNIN_AGAIN_S, state, closed=True)
        self.assertEqual(got, ["Q-1"])
        self.assertEqual(kept["queued"], {"muse": t0 + container.SIGNIN_AGAIN_S})
        self.assertIn("helper muse", said[0])


class PlanStartTests(unittest.TestCase):
    def test_shadow_mode_does_not_say_ask_me_first_for_a_plan_that_did_not_start(self):
        import inspect
        from umwayi import goal
        src = inspect.getsource(goal)
        self.assertIn("the next plan pass tries again", src)
        self.assertIn("if _shadow_run(ctx):  # G-0681b (N7-B4)", src)


if __name__ == "__main__":
    unittest.main()
