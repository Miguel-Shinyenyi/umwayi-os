"""G-0713e (the audit of the e2e39 lanes, verify5_1 and verify5_2): the gaps of the first build. Fakes only: scratch roots, stood in agent rows.

P1 a refused request body is no usage limit (its own builder only mark), P3 the hand over text names the real cause, P4 and P5 one decider for the
tester redraw and one function for the timeout fit, E39-07 and E39-43 shadow wording. The reader fix of the own run's unstamped block (P2) is in
`tests.test_g0713c_try_economy.OwnEntries`."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import driver, panelstep
from umwayi import goalrun as gr, handover, roleseats


def row(name, platform, timeout=120, aliases=()):
    return NS(name=name, platform=platform, provider=None, model=name, models=(), aliases=aliases, kinds=None, writes=True, timeout_minutes=timeout)


class BodyMarkTests(unittest.TestCase):
    """P1: the swap after a Bedrock 413 is a builder draw mark, not a usage limit."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.stub = NS(root=self.root, env=NS(now=lambda: 1000))

    def swap(self, builders, bedrock=("b1", "b2")):
        with mock.patch.object(roleseats, "bedrock_names", return_value=frozenset(bedrock)), \
                mock.patch.object(roleseats, "eligible", return_value=list(builders)):
            return gr._Run.swap_proxy_body_agent(self.stub, "b1")

    def test_the_marks_leave_the_builder_draw_only_and_are_no_usage_limit(self):
        self.assertTrue(self.swap(["b1", "b2", "o1"]))
        self.assertEqual(roleseats.body_refused(self.root, now=1001), {"b1", "b2"})
        self.assertEqual(roleseats.out_today(self.root, now=1001), set(), "no usage limit is shown")
        self.assertEqual(roleseats.out_today_names(self.root, now=1001), set())
        self.assertFalse((self.root / roleseats.LIMIT_FILE).exists())
        with mock.patch.object(roleseats, "route_paused_names", return_value=set()), mock.patch.object(roleseats, "cooling", return_value=set()), \
                mock.patch.object(roleseats, "platform_limited", return_value=set()), mock.patch.object(roleseats, "guides_blocked", return_value=set()):
            self.assertEqual(roleseats.draw_gone(self.root, "builder", now=1001), {"b1", "b2"})
            for kind in ("judge", "guide", "tester"):
                self.assertEqual(roleseats.draw_gone(self.root, kind, now=1001), set(), kind)

    def test_the_mark_ends_after_the_short_time(self):
        self.swap(["b1", "b2", "o1"])
        self.assertEqual(roleseats.body_refused(self.root, now=1000 + gr.PROXY_SWAP_S + 1), set())

    def test_at_least_one_builder_stays_drawable(self):
        self.assertTrue(self.swap(["b1", "b2"]))  # every other builder is a Bedrock agent: only the refused agent goes
        self.assertEqual(roleseats.body_refused(self.root, now=1001), {"b1"})

    def test_the_only_builder_is_never_marked(self):
        self.assertFalse(self.swap(["b1"]))
        self.assertEqual(roleseats.body_refused(self.root, now=1001), set())


class RedrawTests(unittest.TestCase):
    """P4 and P5: the tester redraw uses the helper level decider and the one timeout fit function."""

    def redraw(self, role, free, rows, size=60, builder="u-b"):
        root = Path(tempfile.mkdtemp())
        said = []
        stub = NS(root=root, goal="G-M0143", task="T-01", say=said.append, env=NS(now=lambda: 1000), canon=lambda n: n,
                  g={"builder": builder, "tester": "u-out", "guide": "u-g"}, agent_of=lambda r: builder, packet=NS(size=size))
        with mock.patch.object(gr.agents, "load", return_value=rows), mock.patch.object(gr, "_goal_judge_names", return_value=[]), \
                mock.patch.object(roleseats, "not_ready", return_value={"u-out": "sign_in"}), \
                mock.patch.object(roleseats, "eligible", return_value=free), mock.patch("umwayi.datarule.reads_user_text", return_value=True), \
                mock.patch.object(roleseats, "lru", side_effect=lambda r, k, names, helper_of: list(names)):
            return gr._Run.redraw_benched(stub, role, "u-out"), said

    ROWS = [row("u-out", "codex"), row("u-b", "opencode"), row("u-sib", "opencode"), row("u-other", "vibe")]

    def test_a_tester_of_another_helper_is_drawn_while_one_is_free(self):
        got, said = self.redraw("tester", ["u-sib", "u-other"], self.ROWS)
        self.assertEqual(got, "u-other", said)

    def test_a_sibling_of_the_builder_is_drawn_only_when_no_other_helper_is_free(self):
        got, said = self.redraw("tester", ["u-b", "u-sib"], self.ROWS)
        self.assertEqual(got, "u-sib", said)

    def test_the_need_is_one_figure(self):
        self.assertEqual([roleseats.timeout_need(n) for n in (1, 2, 60, 61)], [2, 3, 90, 92])

    def test_the_fit_counts_aliases_and_builder_rows_only(self):
        rows = [row("a", "claude-code", 60, aliases=("old-a",)), row("b", "claude-code", 120)]
        with mock.patch("umwayi.agents.load", return_value=rows):
            self.assertEqual(roleseats.timeout_low("/x", ["old-a", "b", "gone"], 90), ["old-a"])

    def test_the_builder_redraw_uses_the_alias_aware_fit(self):
        rows = [row("u-out", "codex"), row("u-short", "codex", 60, aliases=("old",)), row("u-long", "vibe")]
        got, said = self.redraw("builder", ["u-short", "u-long"], rows)
        self.assertEqual(got, "u-long", said)


class HandoverCauseTests(unittest.TestCase):
    def head(self, **kw):
        with mock.patch.object(handover, "read", return_value=None):
            return handover.compose("/x", "T-01", "u-a", "u-b", "do it", "", **kw).splitlines()[0]

    def test_the_text_sent_names_the_real_cause(self):
        self.assertIn("was refused (sign in)", self.head(cause="sign_in"))
        self.assertNotIn("usage limit", self.head(cause="sign_in"))
        self.assertIn("did not start", self.head(cause="not_started", subject="planning run of goal G-1"))

    def test_no_cause_is_a_usage_limit_as_before(self):
        self.assertIn("reached its usage limit", self.head())


class ShadowWordsTests(unittest.TestCase):
    def say(self, short):
        said = []
        with mock.patch.object(panelstep, "_no_user", return_value=True), mock.patch.object(panelstep, "_helpers_short", return_value=short), \
                mock.patch("deploy.judgeslice.said_once", return_value=True):
            panelstep._say_no_seat("/x", said.append)
        return said

    def test_helpers_short_says_another_agent_and_otherwise_another_helper(self):
        self.assertEqual(self.say(True), [panelstep.REVOTE_NONE_SHADOW_AGENT])
        self.assertEqual(self.say(False), [panelstep.REVOTE_NONE_SHADOW])
        self.assertIn("another agent", panelstep.REVOTE_NONE_SHADOW_AGENT)
        self.assertIn("another helper", panelstep.REVOTE_NONE_SHADOW)
        self.assertNotIn("platform", panelstep.REVOTE_NONE_SHADOW + panelstep.REVOTE_NONE_SHADOW_AGENT)

    def test_helpers_short_reads_the_judge_pool(self):
        plat = {"a": "claude-code", "b": "claude-code"}
        with mock.patch.object(roleseats, "eligible", return_value=["a", "b"]), mock.patch("umwayi.needsyou._platforms", return_value=plat), \
                mock.patch("umwayi.rolerotation.used_agents", return_value={}):
            self.assertTrue(panelstep._helpers_short("/x"))
        plat = {"a": "claude-code", "b": "vibe"}
        with mock.patch.object(roleseats, "eligible", return_value=["a", "b"]), mock.patch("umwayi.needsyou._platforms", return_value=plat), \
                mock.patch("umwayi.rolerotation.used_agents", return_value={}):
            self.assertFalse(panelstep._helpers_short("/x"))

    def test_a_merged_task_that_could_not_be_recorded_does_not_wait_for_an_owner_in_shadow_mode(self):
        for shadow, word in ((True, panelstep.WAIT_SHADOW), (False, panelstep.WAIT_OWNER)):
            said = []
            state = NS(pulls={("G-1", "T-01"): 7}, tasks={("G-1", "T-01"): "in review"})
            stub = NS(root=Path("/x"), p=NS(id="p"), out=said.append, stop_asked=lambda: False, today=lambda: "2026-12-27",
                      waiting_pulls=lambda s, n: {}, failed_pulls=lambda s, n: {},
                      main_has=lambda sha: True, _said_once=lambda key: True)  # G-0724a: the two helpers record_merged now asks
            with mock.patch.object(driver, "_shadow_on", return_value=shadow), mock.patch("deploy.rootstate.read", return_value=state):
                driver.Driver.record_merged(stub, view=lambda r, n: "abc", record=lambda *a: False)
            self.assertTrue(any("could not be recorded as merged" in s and s.endswith(word) for s in said), said)


if __name__ == "__main__":
    unittest.main()
