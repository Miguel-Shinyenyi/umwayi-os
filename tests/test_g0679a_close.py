"""G-0679a (close the open rows of PR 562): the draw skips an agent whose check failed (the tester loop wiring) and an agent the image does not
have; a silent queue judge is no counted recheck; the PanelWait catch of the driver; no owner line or notice in shadow mode; one route for a
fix_cap of any goal. Fakes only, no network, no subprocess.

Methods copied: Kubernetes (the scheduler skips a not-ready node before it places, and the node controller marks it again each pass), a job
scheduler (a job whose worker is silent is requeued without spending a retry), journald (one fixed line, not one per repeat)."""
import dataclasses
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from deploy import container, driver, panelstep
from tests.test_deploy_driver import Case as DriverCase, PROJECT
from tests.test_g0437_panel_answers_needs_you import RoundCase
from tests.test_g0504_role_draw import project, rows
from tests.test_panel_approves import Case as PanelCase
from umwayi import goalstate as gs, panel, queuedecide, roleseats, taskqueue

SHADOW_GOAL = "# Main goal\n\n## Current module\n\nShadow mode\n"
CHECK = "agent check %s did not pass, so it cannot be gated"


class SkipFailedCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def test_a_tester_whose_check_failed_is_marked_said_once_and_not_tried_again(self):
        said, bad = [], set()
        got = panelstep.skip_failed_check(self.root, ["x", CHECK % "u-hermes-build"], "u-builder", bad, said.append)
        self.assertEqual(got, "u-hermes-build")
        self.assertEqual(said, [panelstep.DRAW_CHECK_LINE % "u-hermes-build"])
        self.assertEqual(bad, {"u-hermes-build"})
        self.assertEqual(roleseats.not_ready(self.root), {"u-hermes-build": "exit_2"})

    def test_the_builder_is_marked_but_never_added_to_the_testers_to_skip(self):
        bad = set()
        got = panelstep.skip_failed_check(self.root, [CHECK % "u-builder"], "u-builder", bad, lambda t: None)
        self.assertEqual((got, bad), ("u-builder", set()))
        self.assertIn("u-builder", roleseats.not_ready(self.root))

    def test_no_line_means_no_mark_and_no_line(self):
        said, bad = [], set()
        self.assertIsNone(panelstep.skip_failed_check(self.root, ["the approval was refused"], "b", bad, said.append))
        self.assertEqual((said, bad, roleseats.not_ready(self.root)), ([], set(), {}))


class TesterLoopTests(PanelCase):
    """A real run of `_approve_as_before` on a planted project: the gate refuses agents by name, the rest is the real code."""

    def setUp(self):
        super().setUp()
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + rows(self.work), encoding="utf-8")
        self.allow("panel_approve")
        self.said = []

    def test_a_tester_whose_check_fails_is_marked_skipped_once_and_the_next_one_tests(self):
        self.g_approved()
        real = self.gate
        asked = []

        def gate(root, name, workdir=None):
            asked.append(name)
            return type("R", (), {"code": 1, "problems": []})() if name == "u-tester" else real(root, name, workdir)
        self.gate = gate
        goal = self.g_start()
        ok = panelstep._approve_as_before(str(self.root), goal, self.said.append, builders=("u-codex-build", "u-vibe-build"),
                                          testers=tuple(project()["testers"]))
        self.assertTrue(ok, self.said)
        self.assertEqual(roleseats.not_ready(self.root).get("u-tester"), "exit_2", self.said)
        self.assertEqual(self.said.count(panelstep.DRAW_CHECK_LINE % "u-tester"), 1, self.said)
        self.assertNotEqual(gs.read_goal(self.root, goal).get("tester"), "u-tester")
        before = len(asked)
        goal2 = self.g_start()
        self.assertTrue(panelstep._approve_as_before(str(self.root), goal2, self.said.append, builders=("u-codex-build", "u-vibe-build"),
                                                     testers=tuple(project()["testers"])), self.said)
        self.assertNotEqual(gs.read_goal(self.root, goal2).get("tester"), "u-tester", "the next draw skips the marked agent")
        self.assertEqual(self.said.count(panelstep.DRAW_CHECK_LINE % "u-tester"), 1, "said once")
        self.assertGreater(before, 0)


class NotInstalledTests(unittest.TestCase):
    def test_the_agents_of_a_cli_the_image_lacks_are_marked_so_no_role_draws_them(self):
        with tempfile.TemporaryDirectory() as d:
            home = os.path.join(d, "home")
            os.makedirs(os.path.join(home, "root"))
            p = types.SimpleNamespace(id="self", home=home, admin=False)
            out = []
            with mock.patch("deploy.signinwatch.agents_by_cli", lambda root: {"gemini": ["gem-a"], "claude": ["u-claude"]}):
                container.helpers_in_use(p, {}, lambda name: "/usr/bin/" + name if name != "gemini" else None, {}, out.append, now=None)
            root = os.path.join(home, "root")
            self.assertEqual(roleseats.not_ready(root).get("gem-a"), "not_installed")
            self.assertNotIn("u-claude", roleseats.not_ready(root))
            self.assertEqual(roleseats.skip_lines(root, ["gem-a"]), ["Draw: gem-a skipped: not installed in this image"])
            self.assertNotIn("gem-a", roleseats.eligible(root, "builder"))


class PanelWaitCatchTests(DriverCase):
    def test_too_few_ready_helpers_is_one_fixed_line_and_no_fault(self):
        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c")))
        self.home.mkdir(parents=True, exist_ok=True)
        table = {"a": "claude-code", "b": "muse", "c": "opencode"}
        with mock.patch("deploy.shadow.platforms_of", lambda root, names: [table.get(n) for n in names]), \
                mock.patch("deploy.shadow.settle", side_effect=panel.PanelWait("too few", ["u-one"])):
            self.assertEqual(d.vote_waiting(), 0)
        self.assertIn("Project toy: the panel waits: only 1 helper ready (u-one).", self.out)
        self.assertFalse([x for x in self.out if "could not vote" in x], self.out)
        self.assertFalse(getattr(d, "_panel_fault", None))


class SilentQueueTests(RoundCase):
    def slice(self):
        return panelstep.queue_decisions(self.root, "claude-build", ["claude-build", "muse-code", "opencode"], run=self.judge, when=self.when,
                                         out=self.out.append, seed="ab" * 8, auto=True, allowed=lambda rid: True, limit=12)

    def test_a_silent_judge_counts_no_recheck_and_the_row_waits_with_one_fixed_line(self):
        row = taskqueue.add(self.root, "decision", "Rename helper one", "Do it.", self.when)
        self.verdicts = {"muse-code": "silent", "opencode": "silent"}
        for _ in range(3):
            self.assertEqual(self.slice(), ["waits"], self.out)
        self.assertEqual(queuedecide.count(self.root, row.id), 0, "a silent judge is no round")
        self.assertIn(panelstep.LINE_SILENT_WAITS % row.id, self.out)
        self.assertFalse([x for x in self.out if "recheck" in x and "of 5" in x], self.out)
        self.assertFalse([x for x in self.out if "goes to the owner" in x], self.out)

    def test_a_real_split_is_still_a_counted_recheck(self):
        row = taskqueue.add(self.root, "decision", "Rename helper two", "Do it.", self.when)
        self.verdicts = {"muse-code": "accept", "opencode": "reject"}
        self.assertEqual(self.slice(), ["recheck"], self.out)
        self.assertEqual(queuedecide.count(self.root, row.id), 1)


class ShadowRouteTests(unittest.TestCase):
    def root_of(self, shadow_on):
        d = tempfile.mkdtemp()
        if shadow_on:
            Path(d, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        return d

    def plan_owner(self, root, why="needs_person", stopped=False):
        said = []
        with mock.patch.object(panelstep, "_tell") as tell, mock.patch.object(panelstep.shadow, "log_vote", lambda *a, **k: True):
            panelstep._plan_owner(root, "G-0001", None, None, None, 1, why, "A sentence.", "2026-12-25", said.append, {}, None, "owner", stopped=stopped)
        return said, tell

    def test_in_shadow_mode_a_plan_waits_for_the_panel_and_no_notice_goes_out(self):
        root = self.root_of(True)
        for why in ("needs_person", "gate_asks", "judges_refuse", "shadow_not_enough"):
            said, tell = self.plan_owner(root, why)
            self.assertEqual(said, [panelstep.LINE_PLAN_PANEL % ("G-0001", why, "A sentence.")])
            self.assertNotIn("owner", said[0])
            self.assertFalse(tell.called, why)
        said, tell = self.plan_owner(root, "judges_refuse", stopped=True)
        self.assertFalse(tell.called)

    def test_outside_shadow_mode_the_plan_still_goes_to_the_owner_with_a_notice(self):
        said, tell = self.plan_owner(self.root_of(False))
        self.assertIn("goes to the owner (needs_person)", said[0])
        self.assertTrue(tell.called)

    def test_the_verdict_line_and_the_wait_do_not_name_the_owner_in_shadow_mode(self):
        from umwayi import goalstate as gs
        root = self.root_of(True)
        with mock.patch.object(gs, "read_goal", return_value={}):
            self.assertNotIn("owner", panelstep.plan_verdict_line(root, "G-0001", "approve"))
            plain = panelstep.plan_verdict_line(self.root_of(False), "G-0001", "approve")
        self.assertIn("goes to the owner", plain)
        said = []
        with mock.patch.object(panelstep, "_tell") as tell, mock.patch.object(panelstep.logbook, "append"):
            panelstep._plan_wait(root, "G-0001", "backup_failed", "A sentence.", "2026-12-25", said.append, {}, None)
        self.assertFalse(tell.called)
        self.assertNotIn("owner", said[0])

    def test_an_ask_wait_is_never_a_notice_in_shadow_mode(self):
        from deploy import notify, rootstate
        for shadow_on, count in ((True, 0), (False, 1)):
            new = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "needs owner"}, (), {}, shadow=shadow_on,
                                      task_reasons={("G-0001", "T-01"): "ask"})
            self.assertEqual(len(notify.events("self", "2026-12-25", None, new, 300)), count, shadow_on)


class PullRequestNoticeTests(unittest.TestCase):
    def finish(self, root):
        said = []
        with mock.patch.object(panelstep, "_tell") as tell:
            got = panelstep.finish(root, 7, "h1", gh=lambda r, n: None, out=said.append)
        return got, said, tell

    def test_in_shadow_mode_a_refused_pull_request_gets_one_panel_line_and_no_notice(self):
        d = tempfile.mkdtemp()
        Path(d, "main-goal.md").write_text(SHADOW_GOAL, encoding="utf-8")
        got, said, tell = self.finish(d)
        self.assertEqual(got[1], "unreadable")
        self.assertIn(panelstep.LINE_PR_PANEL % (7, "unreadable"), said)
        self.assertFalse(tell.called)

    def test_outside_shadow_mode_the_notice_goes_out_as_before(self):
        got, said, tell = self.finish(tempfile.mkdtemp())
        self.assertTrue(tell.called)
        self.assertFalse([x for x in said if "no user in shadow mode" in x], said)


class FixCapRouteTests(unittest.TestCase):
    """RC32: the route of a fix_cap depends on the gap state and the cause, never on which goal it is."""

    def route(self, goal, handed):
        from umwayi import gapfeed
        with tempfile.TemporaryDirectory() as d, mock.patch.object(panelstep, "_hand_to_goal_creation", lambda *a, **k: None if handed else gapfeed.FULL), \
                mock.patch.object(panelstep.judgeslice, "said_once", lambda *a, **k: False), mock.patch.object(gapfeed, "drop"), \
                mock.patch.object(gapfeed, "take", lambda *a, **k: 1), mock.patch.object(gapfeed, "open_count", lambda r: 8), \
                mock.patch.object(gapfeed, "holders", lambda r: "none"), mock.patch("umwayi.goal.free_held_rows"), \
                mock.patch("umwayi.goal.make_ctx"), mock.patch("umwayi.goal.expire_gap_row", lambda *a, **k: None):
            return panelstep._settle_gap(d, goal, "T-01", "fix_cap", "2026-12-25", lambda t: None)

    def test_two_goals_with_the_same_cause_get_the_same_route(self):
        for handed, want in ((True, "handed"), (False, "waits")):
            self.assertEqual({self.route(g, handed) for g in ("G-0001", "G-0002", "G-M0003")}, {want}, handed)

    def test_a_fix_cap_is_a_shadow_routed_cause_for_every_goal(self):
        from deploy import notify
        self.assertIn("fix_cap", notify.SHADOW_ROUTED)
        self.assertIn("fix_cap", panelstep.GAP_REASONS)


if __name__ == "__main__":
    unittest.main()
