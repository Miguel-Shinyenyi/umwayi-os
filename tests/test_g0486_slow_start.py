"""G-0486: a judge run that prints nothing in the whole judge time is cut early and classed `slow_start`. Fakes only."""
import subprocess
import tempfile
import unittest
from unittest import mock

from deploy import judgelog, judgelimit, judgeprime, judgeslice, shadow
from umwayi import panel, roleseats, verdictwhy

NONCE = "0123456789abcdef"
PROMPT = f"You are a judge. You only read.\nEnd with exactly one line: {panel.TAG} {NONCE} {{...}}\nNonce: {NONCE}"


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class SlowStartTests(unittest.TestCase):
    output = None  # what the fake child had printed before it was cut

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.clock, self.calls, self.out, self.timeouts = Clock(), [], [], []
        shadow.forget_outcome()
        for p in (mock.patch.object(shadow.time, "monotonic", self.clock), mock.patch.object(shadow, "_proc", self.proc),
                  mock.patch.object(judgeprime, "_session", lambda root, helper: None),
                  mock.patch.object(roleseats, "eligible", lambda root, kind, environ=None: ["a", "b", "u-droid"])):  # G-0499: free helpers, fake
            p.start()
            self.addCleanup(p.stop)

    def proc(self, root, helper, text):
        self.calls.append(text)
        self.clock.t += 60.0
        raise subprocess.TimeoutExpired(["umwayi"], 60, output=self.output)

    def log(self):
        return judgelog.JudgeLog(self.out.append, clock=self.clock)

    def test_the_cap_is_above_every_valid_answer_seen_and_far_under_the_old_one(self):
        self.assertGreater(shadow.JUDGE_TIMEOUT_S, 47)  # the slowest valid answer of e2e 11 and 12
        self.assertLessEqual(shadow.JUDGE_TIMEOUT_S, 90)
        self.assertIn("slow_start", verdictwhy.EXIT_CLASSES)

    def test_one_judge_process_is_given_the_cap_and_no_more(self):
        seen = {}

        def fake_run(argv, **kw):
            seen["timeout"] = kw["timeout"]
            return subprocess.CompletedProcess(argv, 0, "", "")
        mock.patch.stopall()
        with mock.patch.object(shadow, "DEADLINE", None), mock.patch.object(shadow.subprocess, "run", fake_run):
            shadow._proc(self.root, "u-droid", "x")
        self.assertEqual(seen["timeout"], shadow.JUDGE_TIMEOUT_S)

    def test_no_output_is_slow_start_out_one_hour_and_no_timeout_counted(self):
        judgeslice.begin(self.root, "s1")
        for _ in range(2):  # two would be a breaker trip if they counted as timeouts (G-0481)
            log = self.log()
            self.assertEqual(log.run(self.root, "u-droid", PROMPT, user_text=False), "")
        text = "\n".join(self.out)
        self.assertIn("exit class slow_start", text)
        self.assertIn("no output at all in", text)
        self.assertNotIn("timed out after", text)
        self.assertNotIn("u-droid", judgeslice.out_slice(self.root), "slow_start never counts toward the slice breaker")
        self.assertIn("u-droid", judgelimit.out_today(self.root))
        self.assertEqual(len(self.calls), 1, "out for the hour: the second vote starts no process")

    def test_the_judge_is_not_asked_again_in_the_same_vote(self):
        log = self.log()
        log.run(self.root, "u-droid", PROMPT, user_text=False)
        log.run(self.root, "u-droid", PROMPT, user_text=False)
        self.assertEqual(len(self.calls), 1)

    def test_a_primer_with_no_output_ends_the_vote_without_an_ask(self):
        found = ("copilot", "k")
        with mock.patch.object(judgeprime, "_session", lambda root, helper: found), \
                mock.patch.object(shadow, "JUDGE_RESUME_PLATFORMS", ("copilot",)), \
                mock.patch.object(judgeprime.helpersession, "read_record", lambda root, key: None):
            self.log().run(self.root, "u-droid", PROMPT, user_text=False)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("exit class slow_start", "\n".join(self.out))
        self.assertIn("(primer 60.0 s", "\n".join(self.out))


class PartialOutputTests(SlowStartTests):
    """A run that had printed something is a slow answer, the `timeout` class of G-0481, and it counts."""
    output = b"working..."

    def test_the_cap_is_above_every_valid_answer_seen_and_far_under_the_old_one(self):
        pass

    def test_one_judge_process_is_given_the_cap_and_no_more(self):
        pass

    def test_no_output_is_slow_start_out_one_hour_and_no_timeout_counted(self):
        self.log().run(self.root, "u-droid", PROMPT, user_text=False)
        text = "\n".join(self.out)
        self.assertIn("timed out after", text)
        self.assertNotIn("slow_start", text)

    def test_the_judge_is_not_asked_again_in_the_same_vote(self):
        pass

    def test_a_primer_with_no_output_ends_the_vote_without_an_ask(self):
        pass


if __name__ == "__main__":
    unittest.main()
