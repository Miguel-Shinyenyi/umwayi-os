"""G-0501 (e2e thirteen): the driver names the seconds left to each loop it starts, and does not interrupt the loop again for a pull
request whose checks still run once the panel passed it over in this slice. Real Driver.run with a fake clock."""
import dataclasses
import unittest
from unittest import mock

from deploy import driver, rootstate
from tests import test_g0483_loop_interrupt as t83
from tests.test_deploy_driver import Case, PROJECT, needs_usr1


@needs_usr1
class LeftWordTests(Case):
    def test_the_loop_gets_the_seconds_left_before_its_deadline(self):
        d = self.driver(PROJECT, slice_s=400)
        self.modes("drain")
        d._reserve_start = None
        d.run()
        word = self.spawned[0][1][driver.LEFT_ENV]
        self.assertTrue(0 < int(word) <= 400, word)


class OneInterruptPerHeadTests(t83.LoopInterruptTests):
    def setUp(self):
        super().setUp()
        self.head = ["h1"]
        p = mock.patch("deploy.panelstep._gh_head", lambda root, number: self.head[0])
        p.start()
        self.addCleanup(p.stop)

    def test_running_checks_interrupt_until_the_panel_passed_the_pull_request_over(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = {7}
        self.assertTrue(d.loop_interrupted(10))
        self.assertTrue(d.loop_interrupted(20))  # nothing passed over yet: unchanged
        self.assertTrue(d.checks_still_run(7, lambda root, number: True))  # the panel step looks once
        self.assertFalse(d.loop_interrupted(30))  # the restarted loop is not cut at once

    def test_a_new_head_interrupts_again(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = {7}
        d.checks_still_run(7, lambda root, number: True)
        self.head[0] = "h2"
        self.assertTrue(d.loop_interrupted(30))

    def test_finished_checks_still_interrupt_after_a_pass_over(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = {7}
        d.checks_still_run(7, lambda root, number: True)
        self.ci_runs = set()
        self.assertTrue(d.loop_interrupted(30))
        self.assertEqual((d._work_pr, d._work_done), (7, True))

    def test_a_new_slice_forgets_the_pass_over(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = {7}
        d.checks_still_run(7, lambda root, number: True)
        d._passed_over = {}  # what `run` does at its start
        self.assertTrue(d.loop_interrupted(30))


if __name__ == "__main__":
    unittest.main()
