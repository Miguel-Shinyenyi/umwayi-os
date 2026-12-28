"""Q-1876 (e2e51 lines 176, 180, 187, 199: a route limit refusal was logged `NOT counted`, and the task was still failed and its goal halted).
Real fix tries and builds in planted roots (fake agents as child processes, real git), as in tests/test_g0713c_try_economy.py. Each test fails on
the code of 32f911ce."""
from __future__ import annotations

from unittest import mock

from tests.goal.test_fix_try_runner import T1
from tests.test_g0710a_already_done import LOGGED, Idle, satisfied
from umwayi import goalfix as gf, goalrun as gr, goalstate as gs

STEPS = [{"print": LOGGED}, {"print": LOGGED}, {"exit": 0}]
RUNS = [{"steps": STEPS, "spend": 1}] * 3  # the build and the two asks of the options re-ask print the refusal as their last line


class FirstBuild(Idle):
    def test_a_first_build_that_the_proxy_refused_goes_back_to_queued_and_records_no_failed_task(self):
        goal = self.approved(n=1)
        with mock.patch("umwayi.roleseats.mark_body_refused", return_value=True):
            out = self.run_task(goal, T1, RUNS)
        t = gs.read_task(self.root, goal, T1)
        self.assertEqual((t["state"], t["reason"]), ("queued", "resumed"), (out, self.out))
        self.assertEqual(out.word, "proxy_body")
        said = "\n".join(self.out)
        self.assertIn("no failed task is recorded", said)
        self.assertNotIn("this try is counted", said)

    def test_the_free_builds_are_bounded(self):
        goal = self.approved(n=1)
        with mock.patch("umwayi.roleseats.mark_body_refused", return_value=True), \
                mock.patch.object(gr._Run, "proxy_body_agents", return_value=["u-x"] * gr._Run.PROXY_BUILD_FREE):
            self.run_task(goal, T1, RUNS)
        self.assertEqual(gs.read_task(self.root, goal, T1)["state"], "failed", "past the bound the build ends as before")


class FixTryOfATaskInReview(Idle):
    def test_the_task_in_review_keeps_its_state_when_the_line_says_not_counted(self):
        goal = self.in_review_task()
        with satisfied(), mock.patch("umwayi.roleseats.mark_body_refused", return_value=True):
            self.fix(goal, [{"steps": STEPS, "spend": 1}])
        t = gs.read_task(self.root, goal, T1)
        said = "\n".join(self.out)
        self.assertIn("this try is NOT counted", said)
        self.assertEqual((t["state"], t["reason"]), ("in review", "checked"), said)
        self.assertEqual(gf.failed_tries(self.events(goal)), 0, "no counted try")

    def test_a_start_that_cannot_keep_its_state_says_counted(self):
        goal = self.in_review_task()
        with satisfied(), mock.patch("umwayi.roleseats.mark_body_refused", return_value=True), \
                mock.patch.object(gr._Run, "proxy_free_mode", return_value=None):
            self.fix(goal, [{"steps": STEPS, "spend": 1}])
        said = "\n".join(self.out)
        self.assertNotIn("NOT counted", said)
        self.assertIn("this try is counted", said)


if __name__ == "__main__":
    import unittest
    unittest.main()
