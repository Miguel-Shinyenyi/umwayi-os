"""G-0719e (E47-01, e2e47 G-M0162 T-01): a check that failed because the machine had no usable temporary directory is a free restart
(`check_env_tmp`), not a failed try. Real code in planted roots, as tests/test_g0711b_t2.py."""
from __future__ import annotations

from unittest import mock

from tests.goal import runsupport as rs
from tests.goal.test_fix_try_runner import FixCase, fix_builder
from umwayi import goalfix as gf, goallog, goalpacket as gp, goalrun as gr

PHRASE = "tests errored during setup: tempfile could not find a usable directory among ['/x', '/tmp']"
CPYTHON = "FileNotFoundError: [Errno 2] No usable temporary directory found in ['/x', '/tmp', '/var/tmp']"


def env_steps(text=PHRASE):
    return [{"result": "UMWAYI-RESULT", "body": {"checks": [{"n": 1, "verdict": "fail", "evidence": text}]}}]


class Words(FixCase):
    def test_both_phrases_and_only_all_failing_checks_count(self):
        self.assertTrue(gr.env_tmp_fault([PHRASE]))
        self.assertTrue(gr.env_tmp_fault([CPYTHON, PHRASE]))
        self.assertFalse(gr.env_tmp_fault([PHRASE, "AssertionError: 1 != 2"]))
        self.assertFalse(gr.env_tmp_fault([]))

    def test_the_cause_has_a_state_and_reason(self):
        self.assertEqual(gp.reason_for("check_env_tmp"), ("failed", "tests"))


PROVEN = (True, "check_env_tmp proven: the rerun with a fresh TMPDIR failed again with the same phrase (exit 1).")  # G-0720b: the rerun is stubbed


class FreeRestart(FixCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(gr, "env_tmp_proof", return_value=PROVEN)
        patch.start()
        self.addCleanup(patch.stop)

    def env_try(self, goal, n):
        return self.fix(goal, [{"steps": fix_builder(n), "spend": 1}, {"steps": env_steps(), "spend": 1}])

    def test_the_try_is_free_and_names_the_cause(self):
        goal = self.failed_task()
        before = gf.failed_tries(self.events(goal))
        self.env_try(goal, 1)
        events = self.events(goal)
        self.assertEqual(gf.failed_tries(events), before, "no counted try")
        self.assertIn(goallog.FREE_RESTART_KIND, [e["kind"] for e in events])
        self.assertTrue(any("check_env_tmp" in line for line in self.out), self.out)

    def test_a_real_failure_still_counts(self):
        goal = self.failed_task()
        before = gf.failed_tries(self.events(goal))
        self.failing_try(goal, 1)
        self.assertEqual(gf.failed_tries(self.events(goal)), before + 1)

    def test_the_fourth_in_a_row_counts(self):
        goal = self.failed_task()
        before = gf.failed_tries(self.events(goal))
        for n in range(1, 4):
            self.env_try(goal, n)
        self.assertEqual(gf.failed_tries(self.events(goal)), before)
        self.env_try(goal, 4)
        self.assertEqual(gf.failed_tries(self.events(goal)), before + 1)
