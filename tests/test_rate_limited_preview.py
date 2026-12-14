"""The owner, 2026-12-14: the panel passes over a preview deploy that failed only because the host's free build limit for
the day was used up. Seen live on pull requests 407, 409 and 410: every test passed, two judges accepted, and the one
red check was the commit status "Vercel" with "Deployment rate limited, retry in 24 hours".
"""
from __future__ import annotations

import json
import unittest
from unittest import mock

from deploy import shadow

LIMITED = {"__typename": "StatusContext", "context": "Vercel", "startedAt": "2026-12-14T03:53:48Z", "state": "FAILURE",
           "targetUrl": "https://vercel.com/some-team?upgradeToPro=build-rate-limit"}  # the shape GitHub gave for 410
RAN = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"}
SKIPPED = {"workflowName": "tests", "name": "plan", "status": "COMPLETED", "conclusion": "SKIPPED"}
FAILED = {"workflowName": "tests", "name": "test (3.13, shard 3/6)", "status": "COMPLETED", "conclusion": "FAILURE"}
COMMENTS = {"context": "Vercel Preview Comments", "state": "SUCCESS"}


class TheOneCheckTests(unittest.TestCase):
    def test_the_status_seen_live_is_the_rate_limited_preview(self):
        self.assertTrue(shadow.rate_limited_preview(LIMITED))

    def test_anything_that_differs_in_one_point_is_not(self):
        for name, change in (
                ("another context", {"context": "Vercel Preview Comments"}),
                ("a context that only starts the same", {"context": "Vercel2"}),
                ("it passed", {"state": "SUCCESS"}),
                ("it still runs", {"state": "PENDING"}),
                ("an error state", {"state": "ERROR"}),
                ("a build error has another link", {"targetUrl": "https://vercel.com/some-team/app/abc123"}),
                ("no link", {"targetUrl": None}),
                ("an empty link", {"targetUrl": ""}),
                ("the word in the path, not the query", {"targetUrl": "https://vercel.com/upgradeToPro=build-rate-limit"}),
                ("another word", {"targetUrl": "https://vercel.com/t?upgradeToPro=seats"}),
                ("the word twice", {"targetUrl": "https://vercel.com/t?upgradeToPro=build-rate-limit&upgradeToPro=x"}),
                ("another host", {"targetUrl": "https://example.com/t?upgradeToPro=build-rate-limit"}),
                ("a host that ends the same", {"targetUrl": "https://evilvercel.com/t?upgradeToPro=build-rate-limit"}),
                ("a sub host", {"targetUrl": "https://x.vercel.com/t?upgradeToPro=build-rate-limit"}),
                ("the host as a user name", {"targetUrl": "https://vercel.com@example.com/t?upgradeToPro=build-rate-limit"}),
                ("a port", {"targetUrl": "https://vercel.com:8443/t?upgradeToPro=build-rate-limit"}),
                ("not https", {"targetUrl": "http://vercel.com/t?upgradeToPro=build-rate-limit"}),
                ("a link that cannot be read", {"targetUrl": "https://[vercel.com/t?upgradeToPro=build-rate-limit"}),
                ("a very long link", {"targetUrl": "https://vercel.com/" + "a" * 300 + "?upgradeToPro=build-rate-limit"}),
                ("a link that is not text", {"targetUrl": 7}),
                ("a job of a workflow with that name", {"workflowName": "Vercel"}),
                ("a check run with a conclusion", {"conclusion": "FAILURE"}),
                ("a check run with a status", {"status": "COMPLETED"})):
            with self.subTest(name):
                self.assertFalse(shadow.rate_limited_preview(dict(LIMITED, **change)))
        for other in (None, "Vercel", [], 7):
            self.assertFalse(shadow.rate_limited_preview(other))


class GreenTests(unittest.TestCase):
    def test_the_tests_passed_and_only_the_preview_was_rate_limited_so_the_list_is_green(self):
        self.assertTrue(shadow.checks_green([SKIPPED, RAN, COMMENTS, LIMITED]))
        self.assertTrue(shadow.checks_green([LIMITED, RAN]))
        self.assertFalse(shadow.checks_running([SKIPPED, RAN, COMMENTS, LIMITED]))

    def test_every_other_check_must_still_end_well(self):
        self.assertFalse(shadow.checks_green([RAN, FAILED, LIMITED]))                      # a test failed
        self.assertFalse(shadow.checks_green([RAN, dict(LIMITED, targetUrl="https://vercel.com/t/app/abc")]))  # a build error
        self.assertFalse(shadow.checks_green([RAN, LIMITED, {"workflowName": "tests", "status": "IN_PROGRESS"}]))
        self.assertFalse(shadow.checks_green([RAN, LIMITED, {"context": "other", "state": "FAILURE"}]))

    def test_a_list_with_nothing_else_or_with_no_test_run_is_not_green(self):
        self.assertFalse(shadow.checks_green([LIMITED]))            # no check ended well
        self.assertFalse(shadow.checks_green([SKIPPED, LIMITED]))   # a draft: its jobs were all skipped, no test ran
        self.assertFalse(shadow.checks_green([]))


class RequiredChecksTests(unittest.TestCase):
    def test_no_result_job_is_never_green_even_with_a_green_preview(self):
        preview = {"context": "preview", "state": "SUCCESS"}
        plan = {"workflowName": "tests", "name": "plan", "status": "COMPLETED", "conclusion": "SUCCESS"}
        self.assertFalse(shadow.checks_green([preview, plan]))
        self.assertFalse(shadow.checks_green([preview, plan, LIMITED]))
        shard = {"workflowName": "tests", "name": "test (3.13, shard 1/6)", "status": "COMPLETED",
                 "conclusion": "SUCCESS"}
        self.assertFalse(shadow.checks_green([preview, shard]))

    def test_a_skipped_or_neutral_result_is_never_green_without_a_success(self):
        preview = {"context": "preview", "state": "SUCCESS"}
        for conclusion in ("SKIPPED", "NEUTRAL"):
            with self.subTest(conclusion=conclusion):
                result = {"workflowName": "tests", "name": "result", "status": "COMPLETED",
                          "conclusion": conclusion}
                self.assertFalse(shadow.checks_green([preview, result]))
                self.assertFalse(shadow.checks_green([preview, result, LIMITED]))
        self.assertFalse(shadow.checks_green([preview,
                                              {"workflowName": "tests", "name": "result",
                                               "status": "COMPLETED", "conclusion": "SKIPPED"},
                                              {"workflowName": "tests", "name": "result",
                                               "status": "COMPLETED", "conclusion": "NEUTRAL"}]))

    def test_a_failed_or_running_shard_is_never_green_with_green_preview_and_result(self):
        preview = {"context": "preview", "state": "SUCCESS"}
        result = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"}
        failed = {"workflowName": "tests", "name": "test (3.13, shard 3/6)", "status": "COMPLETED",
                  "conclusion": "FAILURE"}
        self.assertFalse(shadow.checks_green([preview, result, failed]))
        running = {"workflowName": "tests", "name": "test (3.13, shard 3/6)", "status": "IN_PROGRESS"}
        self.assertFalse(shadow.checks_green([preview, result, running]))
        self.assertFalse(shadow.checks_green([preview, result, running, LIMITED]))
        skipped_shard = {"workflowName": "tests", "name": "test (3.13, shard 3/6)", "status": "COMPLETED",
                         "conclusion": "SKIPPED"}
        self.assertFalse(shadow.checks_green([preview, result, skipped_shard]))

    def test_an_entry_with_status_and_state_is_read_on_both(self):
        preview = {"context": "preview", "state": "SUCCESS"}
        result = {"workflowName": "tests", "name": "result", "status": "COMPLETED", "conclusion": "SUCCESS"}
        bad_state = {"workflowName": "tests", "name": "plan", "status": "COMPLETED", "conclusion": "SUCCESS",
                     "state": "FAILURE"}
        self.assertFalse(shadow.checks_green([preview, result, bad_state]))
        bad_conclusion = {"context": "other", "status": "COMPLETED", "conclusion": "FAILURE", "state": "SUCCESS"}
        self.assertFalse(shadow.checks_green([preview, result, bad_conclusion]))

    def test_the_facts_of_a_pull_request_and_the_drivers_read_say_green(self):
        answer = {"isDraft": False, "statusCheckRollup": [SKIPPED, RAN, COMMENTS, LIMITED]}
        with mock.patch.object(shadow.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=json.dumps(answer))):
            self.assertIs(shadow.ci_green_now(".", 7), True)
            self.assertIs(shadow.ci_running(".", 7), False)
        answer = dict(answer, isDraft=True)
        with mock.patch.object(shadow.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=json.dumps(answer))):
            self.assertIs(shadow.ci_green_now(".", 7), False)       # a draft is never green


if __name__ == "__main__":
    unittest.main()
