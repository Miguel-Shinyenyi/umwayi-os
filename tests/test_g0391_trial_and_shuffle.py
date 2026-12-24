"""G-0391 (the owner, 2026-12-21: "you cannot create agents from amp, grok, cursor?" and "accept them all in the shuffle ... the failure
triggers the shuffle and a redo"): the route CLIs that are not proven yet start as TRIAL platforms, a failure is logged as a queue row
and shuffles the seat at once, and an accepted trial CLI takes a seat with no probe record.

Fakes only: no real CLI is started and no model is called."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwayi import routeplatform, routeswitch, routetable, seats, taskqueue


class TrialTableTests(unittest.TestCase):
    def test_status_words(self):
        self.assertEqual(routeplatform.TRIAL, ("cursor", "grok", "hermes", "bedrock", "bedrock-aider"))  # G-0548: Bedrock joined; G-0557: the Aider route  # G-0398 (Q-1163): amp, gemini, kimi are off the free rule
        for n in routeplatform.BUILT:
            self.assertEqual(routeplatform.status(n), "built")
        for n in routeplatform.TRIAL:
            self.assertEqual(routeplatform.status(n), "trial")
            self.assertTrue(routeplatform.is_startable(n))
            self.assertFalse(routeplatform.is_built(n))
        for n in ("auggie", "qwen", "amp", "gemini", "kimi"):
            self.assertEqual(routeplatform.status(n), "refused")
            self.assertFalse(routeplatform.is_startable(n))
            with self.assertRaises(ValueError):
                routeplatform.exec_argv(n, "/x/" + n, "P")

    def test_readers_use_the_cli_own_read_only_words(self):
        a = routeplatform.exec_argv
        self.assertEqual(a("cursor", "/x/agent", "P"), ["/x/agent", "--trust", "--mode", "ask", "-p", "P", "--output-format", "json"])
        self.assertEqual(a("grok", "/x/grok", "P")[3:5], ["--permission-mode", "plan"])

    def test_no_read_only_word_means_no_reader(self):
        with self.assertRaises(ValueError) as cm:
            routeplatform.exec_argv("hermes", "/x/hermes", "P")
        self.assertIn("no read only words", str(cm.exception))
        self.assertTrue(routeplatform.exec_argv("hermes", "/x/hermes", "P", write=True))
        with self.assertRaises(ValueError) as cm2:  # G-0398: amp is off the free rule, so even a builder is refused
            routeplatform.exec_argv("amp", "/x/amp", "P", write=True)
        self.assertIn("free rule", str(cm2.exception))

    def test_builders_get_the_write_words(self):
        a = routeplatform.exec_argv
        self.assertIn("--force", a("cursor", "/x/agent", "P", write=True))
        self.assertIn("--always-approve", a("grok", "/x/grok", "P", write=True))
        with self.assertRaises(ValueError):
            a("kimi", "/x/kimi", "P", write=True)  # G-0398: off the free rule

    def test_resume_words(self):
        sid = "0f8fad5b-d9cb-469f-a165-70867728950e"
        self.assertIn("--resume", routeplatform.exec_argv("hermes", "/x/h", "P", sid, True, True))

    def test_check_detail(self):
        self.assertEqual(routeplatform.check_detail("copilot"), "a start is allowed")
        self.assertIn("trial", routeplatform.check_detail("grok"))
        self.assertEqual(routeplatform.check_detail("qwen"), "not built yet (no session shape)")


class TrialSeatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".umwayi").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_accepted_trial_cli_has_a_seat_without_a_probe(self):
        self.assertFalse(routeswitch.trial_seat(self.root, "grok"))
        (self.root / ".umwayi" / "routes-accepted.txt").write_text("accept grok\naccept codex\n")
        self.assertTrue(routeswitch.trial_seat(self.root, "grok"))
        self.assertFalse(routeswitch.trial_seat(self.root, "codex"))  # a built CLI still needs its probe
        self.assertIn("grok", routeswitch.pool(self.root))
        self.assertNotIn("codex", routeswitch.pool(self.root))

    def test_a_failure_swaps_at_once_and_the_helper_stays_used_up(self):
        (self.root / ".umwayi" / "routes-accepted.txt").write_text("accept grok\naccept kimi\n")
        routeswitch.fill_seats(self.root, 1000)
        state = routeswitch.read_state(self.root)
        seated = [s for s in state["seats"][1:] if s]
        self.assertTrue(seated)
        first = seated[0]
        got = seats.builder_failed(self.root, first, 2000)
        self.assertIn("failed with no limit message", got["line"] or "")
        state = routeswitch.read_state(self.root)
        self.assertGreater(state["used_up"].get(first, 0), 2000)
        self.assertNotIn(first, [s for s in state["seats"][1:] if s])

    def test_no_seat_no_line(self):
        self.assertEqual(seats.builder_failed(self.root, "not-a-helper", 5), {"line": None})
        self.assertEqual(seats.builder_failed(self.root, "claude-code", 5), {"line": None})


class GapRowTests(unittest.TestCase):
    def test_title_and_words(self):
        title = taskqueue.gap_title("G-0100", "T-01", "helper_failed")
        self.assertEqual(taskqueue.gap_of(title), "helper_failed")
        self.assertTrue(taskqueue.asks_the_owner(title))
        text = taskqueue.gap_recommendation("G-0100", "T-01", "helper_failed", "grok")
        self.assertIn("helper CLI grok", text)
        self.assertNotIn("|", title + text)
        self.assertIn("helper CLI unknown", taskqueue.gap_recommendation("G-0100", "T-01", "helper_failed", "x y; rm"))


if __name__ == "__main__":
    unittest.main()
