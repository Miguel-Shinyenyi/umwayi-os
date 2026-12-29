"""G-0507 (e2e twelve: droid spent 60.6 s on a primer that ended in a 402 when its free pool was spent): fake clock and fake agent, no CLI.

1. The seconds: the fake agent takes 61 s and prints the 402 text; the log line splits them (primer 61 s, ask 0 s) and the one process is the primer.
2. An agent whose mark is in the future gets no primer and no ask (`precheck`).
3. A primer that is refused reads its return time from its own text and marks it.
4. A primer over PRIMER_SLOW_S that ends in a refusal ends the judge for the slice at once.
5. A second refusal with no return time inside 24 hours holds the agent out for 6 hours, with the fixed line.
"""
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from deploy import judgelimit, judgelog, judgeprime, judgeslice, shadow
from tests.test_g0415_judge_why import prompt
from umwayi import roleseats

PRIMED = ("droid", "droid-key")
TEXT_402 = 'Error during droid execution: 402 {"detail":"You\'re out of free usage.","code":"free_droid_core_unavailable"}'


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Run(unittest.TestCase):
    def go(self, root, text, seconds=61.0, code=2, procs=None):
        clock = Clock()

        def fake_proc(r, helper, t):
            if procs is not None:
                procs.append(t)
            clock.now += seconds
            return subprocess.CompletedProcess([], code, stdout="", stderr=text)
        lines = []
        judgeslice.begin(root, "s1")
        with mock.patch("time.monotonic", clock), mock.patch.object(shadow, "_proc", fake_proc), \
                mock.patch.object(judgeprime, "_session", return_value=PRIMED), \
                mock.patch.object(judgeprime.helpersession, "read_record", return_value=None), \
                mock.patch("deploy.seatwire.pick", return_value=None):
            log = judgelog.JudgeLog(lines.append, inner=shadow._agent_run, clock=clock)
            log.run(root, "u-droid", prompt())
        return lines, log

    def test_the_61_seconds_are_the_primer_and_the_ask_is_not_sent(self):
        root, procs = tempfile.mkdtemp(), []
        lines, _log = self.go(root, TEXT_402, procs=procs)
        self.assertEqual(len(procs), 1)
        self.assertIn(judgeprime.primer_text(), procs[0])
        joined = "\n".join(lines)
        self.assertIn("primer 61.0 s, ask 0 s", joined)
        print([x for x in lines if "primer" in x][:2])

    def test_a_slow_primer_that_ends_in_a_refusal_ends_the_judge_for_the_slice_and_marks_it(self):
        root = tempfile.mkdtemp()
        lines, log = self.go(root, TEXT_402)
        self.assertIn("u-droid", judgeslice.out_slice(root))
        self.assertIn("u-droid", judgelimit.out_today(root, now=time.time()))
        self.assertTrue(any(judgelog.LINE_SLOW_PRIMER_LIMIT % ("u-droid", 61.0) in x for x in lines), lines)

    def test_a_fast_primer_that_ends_in_a_refusal_is_marked_but_is_not_out_for_the_slice(self):
        root = tempfile.mkdtemp()
        lines, _log = self.go(root, TEXT_402, seconds=5.0)
        self.assertIn("u-droid", judgelimit.out_today(root, now=time.time()))
        self.assertNotIn("u-droid", judgeslice.out_slice(root))

    def test_the_return_time_of_the_primer_text_is_the_mark(self):
        root = tempfile.mkdtemp()
        later = time.gmtime(time.time() + 7200)
        stamp = time.strftime("%Y-%m-%d %H:%M", later)
        self.go(root, f"Agent u-droid: every model is used up until {stamp} UTC. Nothing was started. (exit 2)")
        back = roleseats.back_at(root, "u-droid")
        self.assertIsNotNone(back)
        self.assertGreater(back, time.time() + 3600)
        self.assertEqual(roleseats.read_until(root, judgeprime.REFUSED_FILE, "names"), {}, "a return time was read: no note of an unreadable one")

    def test_a_marked_agent_gets_no_primer_and_no_ask(self):
        root, procs = tempfile.mkdtemp(), []
        roleseats.mark_out(root, "u-droid", until=int(time.time()) + 3600)
        lines, _log = self.go(root, TEXT_402, procs=procs)
        self.assertEqual(procs, [])

    def test_precheck_skips_a_marked_agent_before_the_primer_runs(self):
        root, turns, lines = tempfile.mkdtemp(), [], []
        roleseats.mark_out(root, "u-droid", until=int(time.time()) + 3600)
        with mock.patch.object(judgeprime, "_session", return_value=PRIMED), \
                mock.patch.object(judgeprime.helpersession, "read_record", return_value=None):
            got = judgeprime.before_vote(root, "u-droid", "u-droid", prompt(), lambda t: turns.append(t) or 0, ("droid",), out=lines.append)
        self.assertEqual(turns, [])
        self.assertTrue(got.skipped)
        self.assertEqual(got.klass, "usage_limit")

    def test_a_second_refusal_with_no_return_time_holds_the_agent_for_six_hours(self):
        root, lines = tempfile.mkdtemp(), []  # N42 (E57-10): the note alone holds nobody; the second refusal does
        t0 = 1_800_000_000
        self.assertTrue(judgeprime.note_refusal(root, "u-droid", now=t0, out=lines.append))
        roleseats.set_mark(root, roleseats.LIMIT_FILE, "names", "u-droid", until=t0 + 3600, now=t0)
        self.assertEqual(judgeprime.precheck(root, ["u-droid"], lines.append, now=t0 + 60), t0 + 3600, "the first mark still stands")
        later = t0 + 3600 + 5
        self.assertIsNone(judgeprime.precheck(root, ["u-droid"], lines.append, now=later), "the first mark ended: the next ask is the probe")
        self.assertEqual(lines, [])
        self.assertTrue(judgeprime.note_refusal(root, "u-droid", now=later, out=lines.append))
        self.assertEqual(lines, ["Panel judge u-droid: held out for 6 hours after a refusal without a return time"])
        self.assertEqual(roleseats.read_until(root, roleseats.LIMIT_FILE, "names")["u-droid"], later + judgeprime.HOLD_S)
        after = later + judgeprime.HOLD_S + 1
        self.assertIsNone(judgeprime.precheck(root, ["u-droid"], lines.append, now=after))
        self.assertEqual(len(lines), 1)

    def test_a_note_older_than_24_hours_holds_nothing(self):
        root = tempfile.mkdtemp()
        t0 = 1_800_000_000
        judgeprime.note_refusal(root, "u-droid", now=t0)
        self.assertIsNone(judgeprime.precheck(root, ["u-droid"], lambda x: None, now=t0 + 25 * 3600))

    def test_a_refusal_run_with_no_return_time_writes_the_note(self):
        root = tempfile.mkdtemp()
        self.go(root, TEXT_402)
        self.assertIn("u-droid", roleseats.read_until(root, judgeprime.REFUSED_FILE, "names"))


if __name__ == "__main__":
    unittest.main()
