"""N30 (Q-1927, Q-1928, Q-1929): gaps of the end step that marks a draft pull request ready (N29).

Q-1927: a draft opened in a panel step (publish after a merge) was marked ready only at the next slice end.
Q-1928: the wait was capped by the slice deadline, not by the reserve; the still-a-draft warning and the 240 s wait repeated at each slice end.
Q-1929: each poll made about three gh reads; now one.
GitHub is faked at `goalpr._gh`, as in test_n29_ready_at_slice_end.
"""

import types
import unittest
from unittest import mock

from deploy import driver as dr
from tests import test_loop_ready_draft as base
from tests.test_n29_ready_at_slice_end import EndCase
from umwayi import goalloop, goalpr

READY, PR = base.READY, base.PR


class PanelStepPublishTests(EndCase):
    def stub(self, left=1000):
        stub = types.SimpleNamespace(root=self.root, out=self.out.append, now=lambda: self.clock(), sleep=self.end_sleep,
                                     mono=lambda: self.tick, stop_asked=lambda: False, deadline_left=lambda: left,
                                     _reserve_s=600)
        stub.ready_at_slice_end = types.MethodType(dr.Driver.ready_at_slice_end, stub)
        return stub

    def test_a_draft_opened_in_the_panel_step_is_marked_ready_there(self):
        stub = self.stub()
        with mock.patch("umwayi.goal.make_ctx", lambda *a, **k: self.ctx()):
            got = dr.Driver.publish_after_merge(stub, 590, publish=lambda n: ("G-0001", "T-01"))
        self.assertEqual(got, ("G-0001", "T-01"))
        self.assertEqual(self.github.ready, [READY], self.said())
        self.assertEqual(len(self.ready_lines()), 1)

    def test_nothing_published_means_no_ready_step_and_it_never_raises(self):
        stub = self.stub()
        seen = []
        stub.ready_at_slice_end = lambda: seen.append(1)
        self.assertIsNone(dr.Driver.publish_after_merge(stub, 590, publish=lambda n: None))
        self.assertEqual(seen, [])
        self.assertIsNone(dr.Driver.publish_after_merge(stub, 590, publish=lambda n: 1 / 0))
        self.assertEqual(seen, [])

    def test_the_slice_end_step_after_it_marks_nothing_twice(self):
        stub = self.stub()
        with mock.patch("umwayi.goal.make_ctx", lambda *a, **k: self.ctx()):
            dr.Driver.publish_after_merge(stub, 590, publish=lambda n: ("G-0001", "T-01"))
            self.assertEqual(stub.ready_at_slice_end(), 0)
        self.assertEqual(self.github.ready, [READY])
        self.assertEqual(len(self.ready_lines()), 1)


class WaitCapTests(unittest.TestCase):
    def cap(self, **kw):
        seen = []
        stub = types.SimpleNamespace(stop_asked=lambda: False, deadline_left=lambda: kw.get("left", 10000), **{k: v for k, v in kw.items() if k != "left"})
        dr.Driver.ready_at_slice_end(stub, ready=lambda wait: seen.append(wait) or 0)
        return seen[0]

    def test_the_wait_takes_a_share_of_the_reserve_not_the_whole_slice_left(self):
        self.assertEqual(self.cap(_reserve_s=400), int(400 * dr.READY_RESERVE_SHARE))
        self.assertEqual(self.cap(_reserve_s=4000), goalloop.READY_END_WAIT_S)
        self.assertEqual(self.cap(_reserve_s=400, left=100), 40)  # the deadline less the margin still cuts it
        self.assertEqual(self.cap(), goalloop.READY_END_WAIT_S)  # no reserve known: the old cap


class SayOnceTests(EndCase):
    def test_the_still_a_draft_warning_is_said_once_and_the_wait_is_not_repeated(self):
        self.github.view["statusCheckRollup"] = [base.run("QUEUED")]
        self.assertEqual(self.end(wait_s=30, look_s=10), 0)
        self.assertEqual(len(self.ready_lines()), 1, self.said())
        self.assertIn("said once", self.ready_lines()[0])
        slept = list(self.sleeps)
        self.assertTrue(slept)
        del self.out[:], self.err[:]
        self.assertEqual(self.end(wait_s=30, look_s=10), 0)  # the next slice end
        self.assertEqual(self.sleeps, slept, "it waited again")
        self.assertEqual(self.ready_lines(), [], self.said())
        self.assertEqual(self.github.ready, [])

    def test_the_second_try_still_marks_it_when_the_runs_ended_meanwhile(self):
        self.github.view["statusCheckRollup"] = [base.run("QUEUED")]
        self.end(wait_s=20, look_s=10)
        self.github.view["statusCheckRollup"] = [base.run("COMPLETED", "SKIPPED")]
        n = len(self.sleeps)
        self.assertEqual(self.end(wait_s=20, look_s=10), 1, self.said())
        self.assertEqual(self.sleeps, self.sleeps[:n])
        self.assertEqual(self.github.ready, [READY])

    def test_the_record_is_written_once_per_pull_request(self):
        self.github.view["statusCheckRollup"] = [base.run("QUEUED")]
        self.end(wait_s=10, look_s=10)
        self.assertTrue(goalpr.ready_waited(self.root, self.goal, base.T1, PR))
        self.assertFalse(goalpr.ready_waited(self.root, self.goal, base.T1, PR + 1))


class OneReadPerPollTests(EndCase):
    def gh_reads(self):
        return [a for a in self.github.calls if a[1:3] == ["pr", "view"]]

    def setUp(self):
        super().setUp()
        self.github.calls = []
        inner = self.github.__call__

        def counted(argv):
            self.github.calls.append(argv)
            return inner(argv)

        self.counter = mock.patch.object(goalpr, "_gh", counted)
        self.counter.start()
        self.addCleanup(self.counter.stop)

    def test_a_marking_poll_reads_the_pull_request_once(self):
        self.assertEqual(self.end(), 1, self.said())
        self.assertEqual(len(self.gh_reads()), 1, self.github.calls)

    def test_each_waiting_poll_reads_it_once(self):
        self.github.view["statusCheckRollup"] = [base.run("QUEUED")]
        self.end(wait_s=30, look_s=10)
        polls = len(self.sleeps) + 1
        self.assertEqual(len(self.gh_reads()), polls, (polls, self.github.calls))

    def test_a_given_view_is_used_with_no_call(self):
        view = dict(self.github.view)
        before = len(self.github.calls)
        self.assertTrue(goalpr.is_draft(base.REPO, PR, self.branch, view=view))
        self.assertTrue(goalpr.idle_draft(base.REPO, PR, self.branch, view=view))
        self.assertEqual(len(self.github.calls), before)


if __name__ == "__main__":
    unittest.main()
