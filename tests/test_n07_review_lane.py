"""N-07 (Q-1885, Q-1874 rest, Q-1898, Q-1863; e2e51 and e2e52: the review lane waited on CI in series, an answer that arrived during the wait
was served late, and a green accepted pull request stayed open at the slice end). Fakes only: a fake clock, no network, no helper.
Each test fails on the code of 32f911ce.

1. A fake pull request whose checks end at second N and an answer that arrives at second M < N: the answer is served at M, not at N.
2. The wait ends when the checks end, also past CI_WAIT_MAX_S while no other work can start; with other work that can start the cap ends it.
3. The watch polls in a side thread and its end is read at once (`own_ci_done`) with no new look at GitHub.
"""
import tempfile
import threading
import time
import unittest
from pathlib import Path

from deploy import driver, projects as pj

PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")
CI_END_S = 200.0  # the second the checks of the fake pull request end
ANSWER_S = 60.0  # the second an answer starts to wait


class Case(unittest.TestCase):
    def make(self, waits_from=None, others=()):
        self.clock = [0.0]
        self.said = []
        self.slept = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = driver.Driver(PROJECT, Path(tmp.name), 3000, out=self.said.append, mono=lambda: self.clock[0],
                          sleep=lambda s: (self.slept.append(s), self.clock.__setitem__(0, self.clock[0] + s)))
        d._slice_deadline = 3000.0
        d._in_review_lane = True
        d._something_waits = lambda: waits_from is not None and self.clock[0] >= waits_from
        d.open_pull_numbers = lambda: set(others)
        return d


class IdleLaneTests(Case):
    def stub_lane(self, d, order, ci_end):
        d.merge_green_first = d.vote_early = d.save_review_phases = lambda *a, **k: None
        d.amend_lane = d.say_order = lambda *a, **k: None
        d.judge_new = lambda *a, **k: 0
        d.pull_waits_in_lane = lambda: False
        d.own_pr_pass = lambda *a, **k: 0
        d.merge_judged = lambda *a, **k: order.append(("checks", d.checks_still_run(601, lambda root, n: self.clock[0] < ci_end), self.clock[0])) or 0
        d.vote_waiting = lambda *a, **k: order.append(("answers", self.clock[0])) or 2

    def test_an_answer_that_arrives_during_the_wait_is_served_at_once(self):
        d = self.make(waits_from=ANSWER_S)
        order = []
        self.stub_lane(d, order, CI_END_S)
        d.review_steps()
        served = [o for o in order if o[0] == "answers"][0][1]
        self.assertLessEqual(served, ANSWER_S + 10, (order, "old code: the answers ran at the end of the checks, 210 s"))
        self.assertTrue(any("an answer or a plan arrived" in l for l in self.said), self.said)


class WaitTests(Case):
    def test_the_wait_returns_when_something_starts_to_wait(self):
        d = self.make(waits_from=ANSWER_S)
        self.assertTrue(d.wait_for_checks(601, lambda root, n: self.clock[0] < CI_END_S))
        self.assertLessEqual(self.clock[0], ANSWER_S + 10)

    def test_with_nothing_else_the_wait_goes_past_the_cap_and_ends_when_the_checks_end(self):
        d = self.make()
        self.assertFalse(d.wait_for_checks(601, lambda root, n: self.clock[0] < 900.0))  # old code: True at 600 s, the pull request stayed open
        self.assertGreaterEqual(self.clock[0], 900.0)
        self.assertTrue(any("ended after" in l for l in self.said), self.said)

    def test_with_other_work_that_can_start_the_cap_ends_the_wait_and_says_so(self):
        d = self.make(others={"pr:700"})
        self.assertTrue(d.wait_for_checks(601, lambda root, n: True))
        self.assertGreaterEqual(self.clock[0], driver.CI_WAIT_MAX_S)
        self.assertLess(self.clock[0], driver.CI_WAIT_MAX_S + 60)
        self.assertTrue(any("cap of 600 s" in l and "other work can start" in l for l in self.said), self.said)

    def test_the_wait_without_other_work_stops_at_the_slice_end_less_the_margin(self):
        d = self.make()
        self.assertTrue(d.wait_for_checks(601, lambda root, n: True))
        self.assertLessEqual(self.clock[0], 3000.0 - driver.CI_WAIT_MARGIN_S + 5)
        self.assertGreater(self.clock[0], 2900.0)


class WatchTests(Case):
    def test_the_side_thread_sets_the_event_when_the_checks_end(self):
        calls = []

        def check(root, n):
            calls.append(threading.current_thread().name)
            return len(calls) < 3

        watch = driver.CiWatch(check, "root", 601, sleep=lambda s: time.sleep(0.01), mono=time.monotonic, poll_s=0.0)
        watch.start()
        self.assertTrue(watch.ended.wait(5))
        watch.stop()
        self.assertTrue(all(name != threading.current_thread().name for name in calls), calls)  # polled in the side thread

    def test_an_ended_watch_is_read_by_own_ci_done_with_no_new_look_at_github(self):
        d = self.make()
        d._ci_threaded = False
        watch = d.ci_watch(601, lambda root, n: False)
        self.clock[0] = 31.0
        watch.step()
        d._passed_over = {601: "abc"}
        d.pr_batch = lambda: (_ for _ in ()).throw(AssertionError("GitHub was looked at again"))
        d._own_ci_look = -1000.0
        import deploy.shadow as shadow
        was = shadow.read_rows
        shadow.read_rows = lambda path: []
        try:
            self.assertTrue(d.own_ci_done())
        finally:
            shadow.read_rows = was


if __name__ == "__main__":
    unittest.main()
