"""G-0481: a judge run that timed out is the class `timeout`, not an empty reply. Fakes only: a fake child that sleeps past a fake clock."""
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import judgelog, judgeprime, judgeslice, shadow
from umwayi import panel, verdictwhy

NONCE = "0123456789abcdef"
PROMPT = f"You are a judge. You only read.\nEnd with exactly one line: {panel.TAG} {NONCE} {{...}}\nNonce: {NONCE}"


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class TimeoutTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.clock, self.calls, self.out = Clock(), [], []
        shadow.forget_outcome()
        for p in (mock.patch.object(shadow.time, "monotonic", self.clock), mock.patch.object(shadow, "_proc", self.proc),
                  mock.patch.object(judgeprime, "_session", lambda root, helper: None)):
            p.start()
            self.addCleanup(p.stop)

    def proc(self, root, helper, text):
        """The fake child: it sleeps 20 s of the fake clock and the run ends past its deadline."""
        self.calls.append(text)
        self.clock.t += 20.0
        raise subprocess.TimeoutExpired(["umwayi"], 20, output=b"working")  # G-0486: it had printed: a slow answer, not a slow start

    def log(self):
        return judgelog.JudgeLog(self.out.append, clock=self.clock)

    def test_the_word_and_the_class_are_named(self):
        self.assertEqual(verdictwhy.why_not("", NONCE, "TimeoutExpired"), "timeout")
        self.assertEqual(verdictwhy.why_not("", NONCE), "empty_reply")
        self.assertIn("timeout", verdictwhy.WORDS)
        self.assertIn("timeout", verdictwhy.EXIT_CLASSES)

    def test_a_timeout_says_the_class_and_the_seconds_and_is_not_an_empty_reply(self):
        log = self.log()
        self.assertEqual(log.run(self.root, "u-opencode", PROMPT, user_text=False), "")
        text = "\n".join(self.out)
        self.assertIn("why timeout", text)
        self.assertNotIn("why empty_reply", text)
        self.assertIn("Panel judge u-opencode: its run timed out after 20.0 s (primer 0.0 s, ask 20.0 s).", text)

    def test_the_judge_is_not_asked_again_in_the_same_vote(self):
        log = self.log()
        log.run(self.root, "u-opencode", PROMPT, user_text=False)
        log.run(self.root, "u-opencode", PROMPT, user_text=False)
        self.assertEqual(len(self.calls), 1, "the second ask of the same vote never starts the slow call again")

    def test_two_timeouts_in_one_slice_put_the_judge_out_for_the_slice(self):
        judgeslice.begin(self.root, "s1")
        for _ in range(2):
            self.log().run(self.root, "u-opencode", PROMPT, user_text=False)  # one JudgeLog per vote
        self.assertIn("u-opencode", judgeslice.out_slice(self.root))
        n = len(self.calls)
        self.log().run(self.root, "u-opencode", PROMPT, user_text=False)
        self.assertEqual(len(self.calls), n, "out for the slice: no process starts")

    def test_one_timeout_is_not_out_for_the_slice(self):
        judgeslice.begin(self.root, "s1")
        self.log().run(self.root, "u-opencode", PROMPT, user_text=False)
        self.assertNotIn("u-opencode", judgeslice.out_slice(self.root))

    def test_a_primer_that_timed_out_sends_no_ask(self):
        resume = shadow.JUDGE_RESUME_PLATFORMS
        found = ("copilot", "k")
        with mock.patch.object(judgeprime, "_session", lambda root, helper: found), \
                mock.patch.object(shadow, "JUDGE_RESUME_PLATFORMS", ("copilot",)), \
                mock.patch.object(judgeprime.helpersession, "read_record", lambda root, key: None):
            log = self.log()
            log.run(self.root, "u-opencode", PROMPT, user_text=False)
        self.assertEqual(len(self.calls), 1, "the primer timed out: the ask of the same size is not sent")
        self.assertIn("timed out after 20.0 s (primer 20.0 s, ask 0.0 s)", "\n".join(self.out))
        self.assertTrue(resume)


class SliceTests(TimeoutTests):
    """G-0481: the slice deadline is not a timeout of the judge."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(shadow, "DEADLINE", None)
        p.start()
        self.addCleanup(p.stop)

    def test_after_the_deadline_no_process_starts_and_the_judge_is_not_marked(self):
        shadow.DEADLINE = self.clock.t - 1  # the deadline has passed
        judgeslice.begin(self.root, "s1")
        for _ in range(3):
            self.log().run(self.root, "u-opencode", PROMPT, user_text=False)
        self.assertEqual(self.calls, [], "zero processes start")
        self.assertEqual(judgeslice.out_slice(self.root), set())
        self.assertNotIn("timed out", "\n".join(self.out))
        self.assertIn("slice time is used up", "\n".join(self.out))

    def test_an_ask_cut_by_the_deadline_is_slice_over_and_does_not_count(self):
        shadow.DEADLINE = self.clock.t + 5  # 5 s left: the ask is capped to the 20 s floor, shorter than a full turn
        judgeslice.begin(self.root, "s1")
        for _ in range(2):
            self.log().run(self.root, "u-opencode", PROMPT, user_text=False)
            shadow.DEADLINE = self.clock.t + 5
        self.assertEqual(judgeslice.out_slice(self.root), set())
        self.assertNotIn("timed out", "\n".join(self.out))

    def test_an_ask_cut_by_the_deadline_is_named_slice_over_and_is_no_silent_ask(self):  # G-0717y (E44-12: told as `silent ask, cause unclear`)
        shadow.DEADLINE = self.clock.t + 5
        judgeslice.begin(self.root, "s1")
        log = self.log()
        log.run(self.root, "u-opencode", PROMPT, user_text=False)
        text = "\n".join(self.out)
        self.assertNotIn("silent ask", text)
        self.assertNotIn("cause unclear", text)
        self.assertNotIn("u-opencode", log.silent)
        self.assertEqual(log.why_word.get("u-opencode"), "slice_over")

    def test_a_timeout_with_the_full_time_still_counts(self):
        shadow.DEADLINE = self.clock.t + 10_000  # plenty left: the ask had its full allowed time
        judgeslice.begin(self.root, "s1")
        for _ in range(2):
            self.log().run(self.root, "u-opencode", PROMPT, user_text=False)
        self.assertIn("u-opencode", judgeslice.out_slice(self.root))
        self.assertIn("its run timed out", "\n".join(self.out))

    def test_a_revote_checks_the_time_before_each_round(self):
        from deploy import panelstep
        rounds, left = [], [True, False]
        roles = SimpleNamespace(judges=("a", "b"))
        new = SimpleNamespace(judges=("a", "c"))
        def ask(r):
            rounds.append(r)
            return panel.Verdict("accept", ("ok",), "x"), None, 2
        with mock.patch.object(shadow, "_reseated", side_effect=[new, SimpleNamespace(judges=("a", "d"))]):
            with self.assertRaises(panelstep.Waits):
                panelstep._revote(self.root, "x", [], roles, panel.Verdict("accept", ("ok",), "x"), None, 1, "plan", self.out.append, ask,
                                  more=2, time_ok=lambda: left.pop(0))
        self.assertEqual(len(rounds), 1, "round one ran, round two did not start")
        self.assertIn("Panel: vote of the plan waits for the next slice (the slice time is used up)", self.out)

    def test_a_revote_with_no_time_asks_nobody(self):
        from deploy import panelstep
        roles = SimpleNamespace(judges=("a", "b"))
        with mock.patch.object(shadow, "_reseated", return_value=SimpleNamespace(judges=("a", "c"))):
            with self.assertRaises(panelstep.Waits):
                panelstep._revote(self.root, "x", [], roles, panel.Verdict("accept", ("ok",), "x"), None, 1, "plan", self.out.append,
                                  lambda r: self.fail("asked"), time_ok=lambda: False)


if __name__ == "__main__":
    unittest.main()
