"""G-0602 (G-0388 point 1): the real `panelstep._approve_as_before` with the timeout fit NOT patched. The tests of
tests.test_panel_approves patch `_fit_timeout` to keep the old refusal fallback reachable; these two run it for real."""

import unittest
from unittest import mock

from deploy import panelstep
from tests.test_panel_approves import MORE_AGENTS, Case
from umwayi import goalstate as gs
from umwayi import roleseats


class TimeoutFitRealTests(Case):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(roleseats, "pool", lambda root, kind, listed, environ=None: tuple(listed))
        patch.start()
        self.addCleanup(patch.stop)
        path = self.root / "agents.yaml"
        path.write_text(path.read_text(encoding="utf-8").rstrip("\n") + "\n" + MORE_AGENTS.replace("{work}", str(self.work)),
                        encoding="utf-8")
        self.allow("panel_approve")
        self.said = []

    def approve(self, builders):
        goal = self.g_start()
        ok = panelstep._approve_as_before(str(self.root), goal, self.said.append, builders=builders)
        return ok, gs.read_goal(self.root, goal).get("builder")

    def skips(self):
        return [line for line in self.said if line.startswith("Draw: oc-short skipped: its timeout_minutes")]

    def test_a_too_short_builder_in_a_list_is_skipped_and_the_next_one_is_approved(self):
        self.g_approved()
        ok, builder = self.approve(("claude-build", "oc-short", "claude-build2"))
        self.assertEqual((ok, builder), (True, "claude-build2"))
        self.assertEqual(len(self.skips()), 1, self.said)
        self.assertFalse(any("oc-short could not be the builder" in line for line in self.said), self.said)

    def test_when_every_candidate_is_too_short_nothing_is_skipped_and_the_approval_refuses(self):
        self.g_approved()
        ok, _builder = self.approve(("oc-short",))
        self.assertFalse(ok)
        self.assertEqual(self.skips(), [], self.said)


class TesterNeverSkippedTests(unittest.TestCase):
    """G-0606: a tester with a short timeout is not skipped; `goal approve` checks the builder's timeout only."""

    def test_the_draw_calls_the_timeout_fit_for_builders_only(self):
        import inspect
        text = inspect.getsource(panelstep._approve_as_before)
        self.assertIn("builders = _fit_timeout(", text)
        self.assertNotIn("testers = _fit_timeout(", text)
