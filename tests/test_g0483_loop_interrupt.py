"""G-0483 A: a pull request with finished checks interrupts the builder loop at the first look (G-0468), with the real Driver
code and a fake clock. A pull request whose checks still run and whose head has a kept vote does not."""
import dataclasses
import json
import unittest
from unittest import mock

from deploy import driver, rootstate, shadow
from tests.test_deploy_driver import Case, PROJECT, needs_usr1


class LoopInterruptTests(Case):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(driver, "MAX_LOOP_RESTARTS", 0)  # G-0496: these tests pin the first interrupt; restarts have their own tests
        patch.start()
        self.addCleanup(patch.stop)
        self.project = dataclasses.replace(PROJECT, panel=("a", "b", "c"), panel_merges=True)
        self.home.mkdir(parents=True, exist_ok=True)
        self.state = rootstate.RootState(False, 0, (), {("G-0001", "T-01"): "in review", ("G-0001", "T-02"): "queued"}, (),
                                         {("G-0001", "T-01"): 7})

    def real_panel_work(self, d):
        """The real panel_work and loop_interrupted; only GitHub, the root state and the goal file are stood in."""
        from umwayi import goalstate as gs
        for p in (mock.patch.object(rootstate, "read", return_value=self.state),
                  mock.patch.object(gs, "read_goal", return_value={"builder": "b", "guide": "a"}),
                  mock.patch.object(gs, "builder_of", return_value="b")):
            p.start()
            self.addCleanup(p.stop)
        d.panel_ok = lambda: True
        d.seated = lambda name: True

    def keep_vote(self):
        ok = {"verdict": "accept", "codes": ["ok"], "line": ""}
        (self.home / shadow.VOTES).write_text(json.dumps({"pr": 7, "head": "h1", "round": 1, "votes": [ok, ok]}) + "\n",
                                              encoding="utf-8")

    def test_finished_checks_interrupt_before_the_half_share(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = set()
        self.assertTrue(d.loop_interrupted(10))  # 10 s of 400: far before LOOP_MIN_SHARE
        self.assertEqual((d._work_kind, d._work_pr, d._work_done), ("pull", 7, True))

    def test_running_checks_with_a_vote_kept_do_not_interrupt_at_any_time(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = {7}
        self.keep_vote()
        self.assertFalse(d.loop_interrupted(10))
        self.assertFalse(d.loop_interrupted(399))

    def test_running_checks_with_no_vote_are_read_meanwhile_by_design(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = {7}
        self.assertTrue(d.loop_interrupted(10))
        self.assertEqual((d._work_pr, d._work_done), (7, False))

    @needs_usr1
    def test_the_slice_ends_at_the_first_look_and_logs_the_line_and_the_seconds(self):
        d = self.driver(self.project, slice_s=400)
        self.real_panel_work(d)
        self.ci_runs = set()
        self.modes("drain")
        for name in ("judge_new", "merge_judged"):
            p = mock.patch.object(d, name, lambda: 0)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(d, "vote_waiting", lambda **kw: 0)
        p.start()
        self.addCleanup(p.stop)
        r = d.run()
        self.assertEqual(r.reason, "panel_work", self.out)
        self.assertLess(self.clock, 0.5 * 400)
        self.assertIn("Loop: interrupted for pull request #7 (checks finished)", self.out)
        self.assertTrue(any(line.startswith("Slice: loop ") and " s, panel " in line for line in self.out), self.out)


if __name__ == "__main__":
    unittest.main()
