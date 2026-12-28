"""N-05 (Q-1874, Q-1872; e2e51: the review lane waited 616 s for the checks of PR 599 while 6 overdue answers waited).
Fakes only: a fake clock, no real sleep, no network, no helper. Each test fails on the code of cee33188.

1. A review pass with a pending pull request and answers that wait takes the answers in the same pass and does not wait.
2. With nothing else waiting the wait is as before.
3. The wait line names the cap of waiting, not the slice.
"""
import tempfile
import unittest
from pathlib import Path

from deploy import driver, projects as pj

PROJECT = pj.Project("toy", "hackathon", "https://github.com/someone/toy", "umwayi/", "umwayi-project-toy", "queue.md", 50,
                     "0 */6 * * *", True, "MIT")


class Case(unittest.TestCase):
    def make(self, waits):
        self.clock = [0.0]
        self.said = []
        self.slept = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = driver.Driver(PROJECT, Path(tmp.name), 3000, out=self.said.append, mono=lambda: self.clock[0],
                          sleep=lambda s: (self.slept.append(s), self.clock.__setitem__(0, self.clock[0] + s)))
        d._slice_deadline = 3000.0
        d._something_waits = lambda: waits
        return d


class ReviewPassTests(Case):
    def stub_lane(self, d, order):
        d.merge_green_first = d.vote_early = d.save_review_phases = lambda *a, **k: None
        d.amend_lane = d.say_order = lambda *a, **k: None
        d.open_pull_numbers = lambda: set()
        d.judge_new = lambda *a, **k: 0
        d.pull_waits_in_lane = lambda: False
        d.own_pr_pass = lambda *a, **k: 0
        d.merge_judged = lambda *a, **k: order.append(("checks", d.checks_still_run(599, lambda root, n: True), self.clock[0])) or 0
        d.vote_waiting = lambda *a, **k: order.append(("answers", self.clock[0])) or 2

    def test_overdue_answers_are_taken_in_the_same_pass_and_the_wait_does_not_sleep(self):
        d = self.make(True)
        order = []
        self.stub_lane(d, order)
        d.review_steps()
        self.assertEqual(order, [("checks", True, 0.0), ("answers", 0.0)], order)  # old code: the answers ran at 600 s
        self.assertEqual(self.slept, [])
        self.assertTrue(any("not waiting for the checks of pull request #599" in l for l in self.said), self.said)

    def test_the_pull_request_is_read_again_when_its_checks_end(self):
        d = self.make(True)
        order = []
        self.stub_lane(d, order)
        d.review_steps()
        self.assertIn(599, d._passed_over)  # own_ci_done reads it again when the checks end
        d.pr_batch = lambda: type("B", (), {"ci_running": staticmethod(lambda root, n: False)})()
        d._own_ci_look = -1000.0
        d.open_pull_numbers = lambda: set()
        import deploy.shadow as shadow
        shadow_rows = shadow.read_rows
        shadow.read_rows = lambda path: []
        try:
            self.assertTrue(d.own_ci_done())
        finally:
            shadow.read_rows = shadow_rows


class StillWaitsTests(Case):
    def test_with_nothing_else_waiting_the_wait_is_as_before(self):
        d = self.make(False)
        d._in_review_lane = True
        answers = iter([True, True, False])
        self.assertFalse(d.wait_for_checks(599, lambda root, n: next(answers)))
        self.assertEqual(self.clock[0], 90.0)
        self.assertTrue(any("ended after 90 s" in l for l in self.said), self.said)

    def test_the_wait_line_names_the_cap_of_waiting_not_the_slice(self):
        d = self.make(False)
        d._in_review_lane = True
        d.wait_for_checks(599, lambda root, n: True)
        line = [l for l in self.said if "waiting for the checks of pull request #599 (pending)" in l][0]
        self.assertIn("at most 600 s of waiting for the checks", line)
        self.assertNotIn("of the slice", line)


if __name__ == "__main__":
    unittest.main()
