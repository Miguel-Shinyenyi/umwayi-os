"""G-0710b (E38-16, e2e38 14:53): the plan of G-M0144 was accepted by both judges and then refused for 95 builder and tester pairs, each
with the sentence `it needs a terminal`. The Yes rule for panel_approve was there. The entry of the rules check could not be written
(the logbook lock was held by other commands), so `rules.check_and_log` turned the Yes into Ask me first, and `goal._owner` said the
terminal sentence. Now: the sentence names the cause, and the pairs stop after the same command refusal came 3 times, with one line."""
import unittest
from unittest import mock

from deploy import panelstep
from tests.test_panel_approves import BuilderTurnTests
from umwayi import goal as gl
from umwayi import goalstate as gs
from umwayi import logbook
from umwayi.errors import UmwayiError

BUSY = "logbook: another umwayi command (PID 2484, step check_writable) holds the logbook lock. Try again in a moment."


class RefusalTests(BuilderTurnTests):
    def busy(self):
        real = logbook.append

        def append(root, entry, *a, **kw):
            if "panel_approve" in str(getattr(entry, "action", "")) + str(getattr(entry, "text", "")) + repr(entry):
                raise UmwayiError(BUSY)
            return real(root, entry, *a, **kw)
        p = mock.patch.object(logbook, "append", append)
        p.start()
        self.addCleanup(p.stop)

    def test_the_sentence_names_the_logbook_not_the_terminal(self):
        self.g_approved()
        self.busy()
        ok, _b, _m, _e = self.approve(("claude-build", "oc-build", "claude-build2"))
        self.assertFalse(ok)
        text = "\n".join(self.said)
        self.assertNotIn(gl.NOT_A_TERMINAL, text)
        self.assertIn("could not be logged", text)
        self.assertIn("holds the logbook lock", text)

    def test_one_line_for_the_goal_and_the_pairs_stop_after_three(self):
        self.g_approved()
        self.busy()
        testers = ("kiro-test", "oc-build", "claude-build2", "cop-build")
        goal = self.g_start()
        ok = panelstep._approve_as_before(str(self.root), goal, self.said.append,
                                          builders=("claude-build", "oc-build", "claude-build2", "cop-build"), testers=testers)
        self.assertFalse(ok)
        self.assertFalse(any("could not be the" in ln for ln in self.said), self.said)
        lines = [ln for ln in self.said if "refused by the command itself" in ln]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("3 builder and tester pairs tried, then stopped", lines[0])
        self.assertFalse(gs.read_goal(self.root, goal).get("approved"))

    def test_a_refusal_about_the_pair_is_still_tried_pair_by_pair(self):
        self.g_approved()
        self.assertTrue(self.approve(("claude-build", "oc-short", "claude-build2"))[0])  # no logbook fault: as before
        self.assertTrue(any("oc-short could not be the builder" in ln for ln in self.said))


if __name__ == "__main__":
    unittest.main()
