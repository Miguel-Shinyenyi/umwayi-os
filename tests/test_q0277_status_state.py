"""Q-0277: a check entry carrying both status and state has one defined verdict.

GitHub lists two kinds of entries. A check run carries `status` plus
`conclusion`. A commit status carries `state`. One entry can carry both
`status` and `state` (plus a conclusion). The verdict is always defined:
success in one field never hides failure or running in another. Failure
or running in any field keeps the list red. This holds for the required
`result` job and for ordinary entries.
"""
from __future__ import annotations

import unittest

from deploy import shadow


def result_job(**extra) -> dict:
    base = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"}
    base.update(extra)
    return base


def ordinary(**extra) -> dict:
    base = {"context": "preview", "state": "SUCCESS"}
    base.update(extra)
    return base


class BothFieldsVerdictTests(unittest.TestCase):
    def test_both_success_is_green(self):
        entry = result_job(state="SUCCESS")
        self.assertTrue(shadow.checks_green([entry]))

    def test_failure_state_beats_success_conclusion(self):
        entry = result_job(state="FAILURE")
        self.assertFalse(shadow.checks_green([entry]))

    def test_failure_conclusion_beats_success_state(self):
        entry = result_job(conclusion="FAILURE", state="SUCCESS")
        self.assertFalse(shadow.checks_green([entry]))

    def test_completed_status_with_failure_state_is_never_green(self):
        entry = result_job(status="COMPLETED", conclusion="SUCCESS", state="FAILURE")
        self.assertFalse(shadow.checks_green([entry]))

    def test_running_status_beats_success_state(self):
        entry = result_job(status="IN_PROGRESS", conclusion=None, state="SUCCESS")
        self.assertFalse(shadow.checks_green([entry]))

    def test_ordinary_entry_with_both_fields_resolves(self):
        good = ordinary(status="COMPLETED", conclusion="SUCCESS", state="SUCCESS")
        self.assertTrue(shadow.checks_green([good, result_job()]))
        bad = ordinary(status="COMPLETED", conclusion="SUCCESS", state="FAILURE")
        self.assertFalse(shadow.checks_green([bad, result_job()]))
        running = ordinary(status="QUEUED", conclusion=None, state="SUCCESS")
        self.assertFalse(shadow.checks_green([running, result_job()]))

    def test_conflicting_values_never_leave_verdict_undefined(self):
        cases = [
            result_job(state="SUCCESS"),
            result_job(state="FAILURE"),
            result_job(conclusion="FAILURE", state="SUCCESS"),
            result_job(conclusion="SUCCESS", state="FAILURE"),
            result_job(status="COMPLETED", conclusion="SUCCESS", state="FAILURE"),
            result_job(status="COMPLETED", conclusion="FAILURE", state="SUCCESS"),
            result_job(status="IN_PROGRESS", conclusion=None, state="SUCCESS"),
            result_job(status="COMPLETED", conclusion="SUCCESS", state="PENDING"),
            ordinary(status="COMPLETED", conclusion="SUCCESS", state="SUCCESS"),
            ordinary(status="COMPLETED", conclusion="SUCCESS", state="FAILURE"),
            ordinary(status="COMPLETED", conclusion="FAILURE", state="SUCCESS"),
            ordinary(status="QUEUED", conclusion=None, state="SUCCESS"),
        ]
        for entry in cases:
            with self.subTest(entry=entry):
                verdict = shadow.checks_green([entry] if entry.get("name") == "result" else [entry, result_job()])
                self.assertIsInstance(verdict, bool)
                self.assertIn(verdict, (True, False))


if __name__ == "__main__":
    unittest.main()
