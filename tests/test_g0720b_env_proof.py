"""G-0720b (guide review G-0414 note 2): `check_env_tmp` is a free restart only on proof. The failing check runs once more in a fresh
private TMPDIR with the real runner (`_run_test`, stubbed here). Same phrase again: free. Anything else: a counted `check_failed`."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from tests.goal.test_fix_try_runner import FixCase, fix_builder
from tests.test_g0719e_check_env_tmp import PHRASE, env_steps
from umwayi import goalfix as gf, goallog, goalpacket as gp, goalrun as gr

CHECKS = ["python3 -m unittest tests.test_x passes", "the page reads well"]


class Proof(unittest.TestCase):
    def run_proof(self, ran, checks=CHECKS, failing=(1,)):
        with mock.patch.object(gr, "_run_test", return_value=ran) as run:
            return gr.env_tmp_proof("/wt", checks, list(failing)), run

    def test_same_phrase_again_is_proven_and_tmpdir_is_new(self):
        seen = {}

        def fake(mods, wt, environ, limit=None):
            seen.update(tmp=environ["TMPDIR"], empty=os.listdir(environ["TMPDIR"]), mods=mods, wt=wt)
            return 1, PHRASE.encode()
        with mock.patch.object(gr, "_run_test", side_effect=fake):
            ok, line = gr.env_tmp_proof("/wt", CHECKS, [1])
        self.assertTrue(ok, line)
        self.assertIn("proven", line)
        self.assertEqual((seen["mods"], seen["wt"], seen["empty"]), (["tests.test_x"], "/wt", []))
        self.assertFalse(os.path.exists(seen["tmp"]), "the folder is removed")

    def test_other_output_passing_timeout_and_no_module_are_not_proven(self):
        for ran, word in [((1, b"AssertionError: 1 != 2"), "other output"), ((0, b"OK"), "passed"), ((None, b""), "did not finish")]:
            (ok, line), _ = self.run_proof(ran)
            self.assertFalse(ok)
            self.assertIn("check_env_tmp not proven: the rerun with a fresh TMPDIR", line)
            self.assertIn(word, line)
        (ok, line), run = self.run_proof((1, PHRASE.encode()), checks=["the page reads well"])
        self.assertFalse(ok)
        run.assert_not_called()
        self.assertIn("not proven", line)

    def test_a_fault_in_the_rerun_never_raises(self):
        with mock.patch.object(gr, "_run_test", side_effect=RuntimeError("boom")):
            ok, line = gr.env_tmp_proof("/wt", CHECKS, [1])
        self.assertFalse(ok)
        self.assertIn("raised RuntimeError", line)


class Flow(FixCase):
    def env_try(self, goal, n):
        return self.fix(goal, [{"steps": fix_builder(n), "spend": 1}, {"steps": env_steps(), "spend": 1}])

    def test_not_proven_counts_and_says_why(self):
        goal = self.failed_task()
        before = gf.failed_tries(self.events(goal))
        with mock.patch.object(gp, "check_modules", return_value=["tests.x"]), mock.patch.object(gr, "_run_test", return_value=(1, b"AssertionError: no")):
            self.env_try(goal, 1)
        events = self.events(goal)
        self.assertEqual(gf.failed_tries(events), before + 1)
        self.assertNotIn(goallog.FREE_RESTART_KIND, [e["kind"] for e in events])
        self.assertTrue(any("check_env_tmp not proven: the rerun with a fresh TMPDIR" in line for line in self.out), self.out)

    def test_proven_is_free(self):
        goal = self.failed_task()
        before = gf.failed_tries(self.events(goal))
        with mock.patch.object(gp, "check_modules", return_value=["tests.x"]), mock.patch.object(gr, "_run_test", return_value=(1, PHRASE.encode())):
            self.env_try(goal, 1)
        self.assertEqual(gf.failed_tries(self.events(goal)), before)
        self.assertTrue(any("check_env_tmp proven" in line for line in self.out), self.out)


if __name__ == "__main__":
    unittest.main()
