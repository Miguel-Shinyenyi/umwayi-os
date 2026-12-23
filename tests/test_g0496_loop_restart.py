"""G-0496 (e2e twelve): the panel took a turn at 574 s of a 1800 s slice and the rest of the slice was not used while work waited.
Now the loop starts again after the panel step when time and work are left. The real Driver.run with a fake clock and a fake loop."""
import dataclasses
import unittest
from unittest import mock

from deploy import driver
from tests.test_deploy_driver import Case, PROJECT, needs_usr1

AGAIN = "Loop: started again for the rest of the slice"


@needs_usr1
class LoopRestartTests(Case):
    def build(self, interrupt, panel_s, work=True, slice_s=1800, modes=6):
        d = self.driver(dataclasses.replace(PROJECT, panel=("a", "b", "c")), slice_s=slice_s)
        self.modes(*["drain"] * modes)
        self.panel_runs = 0
        d._work_kind, d._work_pr, d._work_done = None, None, False

        def judge():
            self.panel_runs += 1
            self.clock += panel_s

        patches = [mock.patch.object(d, "loop_interrupted", lambda ran_s: interrupt(ran_s)),
                   mock.patch.object(d, "loop_has_work", lambda: work),
                   mock.patch.object(d, "judge_new", judge),
                   mock.patch.object(d, "merge_judged", lambda: 0),
                   mock.patch.object(d, "vote_waiting", lambda **kw: 0)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return d

    def again(self):
        return [line for line in self.out if line.startswith(AGAIN)]

    def test_the_loop_starts_again_when_time_and_work_remain(self):
        seen = []

        def interrupt(ran_s):
            if not seen and ran_s >= 600:
                seen.append(1)
                return True
            return False
        d = self.build(interrupt, 160)
        r = d.run()
        self.assertEqual(len(self.spawned), 2, self.out)
        self.assertEqual(len(self.again()), 1, self.out)
        self.assertRegex(self.again()[0], r"\(\d+ s left\)$")
        self.assertEqual(self.panel_runs, 2)
        self.assertEqual(r.reason, "slice_end")
        self.assertGreater(self.clock, 1000)  # today the slice ended near 760 s

    def test_no_restart_with_less_than_the_minimum_left(self):
        d = self.build(lambda ran_s: ran_s >= 700, 480)  # loop deadline 1260: about 100 s left after the panel
        r = d.run()
        self.assertEqual((len(self.spawned), self.again(), r.reason), (1, [], "panel_work"), self.out)

    def test_at_most_three_restarts_in_one_slice(self):
        d = self.build(lambda ran_s: ran_s >= 5, 1)
        d.run()
        self.assertEqual(len(self.spawned), 1 + driver.MAX_LOOP_RESTARTS, self.out)
        self.assertEqual(len(self.again()), driver.MAX_LOOP_RESTARTS)

    def test_no_restart_when_the_loop_has_no_work(self):
        d = self.build(lambda ran_s: ran_s >= 5, 1, work=False)
        d.run()
        self.assertEqual((len(self.spawned), self.again()), (1, []), self.out)

    def test_constants(self):
        self.assertEqual((driver.MIN_LOOP_RESTART_S, driver.MAX_LOOP_RESTARTS), (120, 3))


if __name__ == "__main__":
    unittest.main()
