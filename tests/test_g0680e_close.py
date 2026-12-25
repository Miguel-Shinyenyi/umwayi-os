"""G-0680e: the last rows of ledger 5. The panel answer wait in shadow mode (RC7, RC8), a plan on no owner list in shadow mode (N-1),
the call line of the Bedrock proxy (N-3), and a panel that is a wait and not a fault (RB24). Fakes only, no network."""
from __future__ import annotations

import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import bedrockproxy, panelstep, shadow
from tests.test_g0392_panel_revote import BUILDER, Case, fake_platforms
from umwayi import goal as gl, goalloop, panel


class AnswerWaitTests(Case):
    def run_answer(self, no_user):
        told = []
        with mock.patch.object(panelstep, "_no_user", lambda root: no_user), \
                mock.patch.object(panelstep.panel, "decide_plan", lambda *a, **k: "owner"), \
                mock.patch.object(panelstep, "_tell", lambda *a, **k: told.append(a)):
            got = panelstep.answer(self.root, "G-9001", "T-01", BUILDER, ["claude-a", "muse-code", "opencode"], run=self.run_judge,
                                   out=self.out.append, seed="ab" * 16)
        return got, told

    def test_in_shadow_mode_the_wait_is_the_panels_and_sends_no_notice(self):  # RC7, RC8
        got, told = self.run_answer(True)
        self.assertEqual(got, "owner")
        self.assertIn(panelstep.LINE_ANSWER_PANEL % ("G-9001", "T-01"), self.out)
        self.assertFalse([x for x in self.out if "goes to the owner" in x])
        self.assertEqual(told, [])

    def test_outside_shadow_mode_the_owner_is_named_and_told_once(self):
        got, told = self.run_answer(False)
        self.assertEqual(got, "owner")
        self.assertIn("Panel: goal G-9001 task T-01 goes to the owner.", self.out)
        self.assertNotIn(panelstep.LINE_ANSWER_PANEL % ("G-9001", "T-01"), self.out)
        self.assertEqual(len(told), 1)
        self.assertEqual(told[0][0], "answer:G-9001:T-01")


class PlanOwnerListTests(unittest.TestCase):
    def lines(self, shadow_run):
        goal = {"stopped": False, "plan": "p", "approved": False, "refused": False}
        ctx = SimpleNamespace(root="r")
        with mock.patch.object(goalloop.kill, "stopped", lambda s: False), mock.patch.object(goalloop.kill, "state", lambda r: None), \
                mock.patch.object(goalloop, "_panel_day", lambda c: set()), mock.patch.object(goalloop, "_panel_on", lambda c: True), \
                mock.patch.object(goalloop, "_split_waiting", lambda c: ([], [])), mock.patch.object(goalloop, "_plan_why", lambda c, g: "judges_split"), \
                mock.patch.object(goalloop, "_open_mode", lambda c: False), mock.patch.object(goalloop.gs, "list_goals", lambda r: ["G-1"]), \
                mock.patch.object(goalloop.gs, "read_goal", lambda r, g: goal), mock.patch.object(gl, "_shadow_run", lambda c: shadow_run):
            return goalloop.waiting_for_owner(ctx), goalloop.handled_lines(ctx)

    def test_in_shadow_mode_a_plan_the_panel_cannot_vote_on_is_a_wait_not_an_owner_item(self):  # N-1
        owner, handled = self.lines(True)
        self.assertEqual(owner, [])
        self.assertEqual(len(handled), 1)
        self.assertIn("the plan of goal G-1 waits for the panel", handled[0])

    def test_outside_shadow_mode_the_plan_stays_on_the_owner_list(self):
        owner, handled = self.lines(False)
        self.assertEqual(len(owner), 1)
        self.assertIn("(reason: judges_split)", owner[0])
        self.assertEqual(handled, [])


class CallLineTests(unittest.TestCase):
    def test_a_call_line_has_the_tag_a_date_and_a_time(self):  # N-3
        proxy = bedrockproxy.Proxy.__new__(bedrockproxy.Proxy)
        proxy.clock = lambda: 1766620800.0  # 2025-12-25 00:00:00 UTC
        line = proxy.call_label(3, "runA", "u-nova")
        self.assertEqual(line, "Bedrock proxy: 2025-12-25 00:00:00 call 3 run runA agent u-nova")
        self.assertTrue(line.startswith(bedrockproxy.LOG_TAG))
        self.assertRegex(line, r"^Bedrock proxy: \d{4}-\d\d-\d\d \d\d:\d\d:\d\d call \d+")


class PanelWaitTests(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(shadow, "platforms_of", fake_platforms), mock.patch.object(shadow, "writers_of", lambda r, n: set())):
            p.start()
            self.addCleanup(p.stop)
        self.root = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))

    def test_one_helper_left_after_sit_out_is_a_wait_for_the_judges(self):  # shadow.py ~1049
        for names in (["claude-a"], ["claude-a", "claude-b"]):
            with self.assertRaises(panel.PanelWait) as c:
                shadow.judges_for("claude-a", names, "s", "k", root=self.root)
            self.assertEqual(c.exception.names, tuple(names))

    def test_an_unknown_agent_stays_a_bad_panel(self):
        with self.assertRaises(panel.PanelError) as c:
            shadow.judges_for("claude-a", ["claude-a", "nobody"], "s", "k", root=self.root)
        self.assertNotIsInstance(c.exception, panel.PanelWait)

    def test_an_outside_pull_request_with_one_helper_is_a_wait(self):  # shadow.py ~1639
        with self.assertRaises(panel.PanelWait):
            shadow.judges_for_outside("someone", ["claude-a", "claude-b"], "s", "k", self.root)
        with self.assertRaises(panel.PanelError) as c:
            shadow.judges_for_outside("someone", ["claude-a", "nobody"], "s", "k", self.root)
        self.assertNotIsInstance(c.exception, panel.PanelWait)

    def test_two_judges_of_one_helper_is_a_wait(self):  # shadow.py ~1649
        with mock.patch.object(shadow, "panel_problem", lambda r, n: None):
            with self.assertRaises(panel.PanelWait):
                shadow.judges_for_outside("someone", ["claude-a", "claude-b"], "s", "k", self.root)

    def test_a_real_panel_is_unchanged(self):
        roles = shadow.judges_for_outside("someone", ["claude-a", "muse-b"], "s", "k", self.root)
        self.assertEqual(sorted(roles.judges), ["claude-a", "muse-b"])


if __name__ == "__main__":
    unittest.main()
