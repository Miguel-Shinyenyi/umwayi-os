"""Q-0277: green previews plus a missing required check is never green.

The required check is the job `result` of the workflow `tests`. Both places that give a green verdict are held to it:
the panel's `shadow.checks_green` and `tools.pr_green.verdict`. Each case also adds `result` back to the same list and
reads green, so the red comes from the missing check and not from something else in the list.
"""
from __future__ import annotations

import unittest

from deploy import shadow
from tools import pr_green

# Commit statuses, as GitHub lists a preview deploy: a `state`, no conclusion.
PREVIEW = {"context": "preview", "state": "SUCCESS"}
HOST = {"context": "Vercel", "state": "SUCCESS"}
COMMENTS = {"context": "Vercel Preview Comments", "state": "SUCCESS"}
PREVIEWS = [PREVIEW, HOST, COMMENTS]


def job(name: str) -> dict:
    return {"workflowName": "tests", "name": name, "status": "COMPLETED", "conclusion": "SUCCESS"}


RESULT = job("result")
OTHERS = [job("plan"), job("node"), job("test (3.13, shard 1/6)")]

SHA = "a" * 40


def run(name: str) -> dict:
    """One check run of the head commit, in the shape `pr_green.verdict` reads."""
    return {"name": name, "status": "completed", "conclusion": "success", "head_sha": SHA}


class PanelVerdictTests(unittest.TestCase):
    def test_green_previews_alone_are_never_green(self):
        for previews in ([PREVIEW], [HOST], [COMMENTS], PREVIEWS):
            with self.subTest(previews=[p["context"] for p in previews]):
                self.assertFalse(shadow.checks_green(previews))

    def test_a_missing_result_is_red_despite_green_previews_and_green_other_jobs(self):
        checks = PREVIEWS + OTHERS
        self.assertFalse(shadow.checks_green(checks))
        self.assertTrue(shadow.checks_green(checks + [RESULT]))

    def test_a_result_of_another_workflow_does_not_stand_in(self):
        other = dict(RESULT, workflowName="pages")
        self.assertFalse(shadow.checks_green(PREVIEWS + OTHERS + [other]))

    def test_a_commit_status_named_result_does_not_stand_in(self):
        status = {"context": "result", "state": "SUCCESS"}
        self.assertFalse(shadow.checks_green(PREVIEWS + [status]))


class PrGreenVerdictTests(unittest.TestCase):
    def test_green_previews_alone_are_never_green(self):
        for names in (["preview"], ["Vercel"], ["Vercel Preview Comments"],
                      ["preview", "Vercel", "Vercel Preview Comments"]):
            with self.subTest(previews=names):
                green, _ = pr_green.verdict(SHA, [run(n) for n in names])
                self.assertFalse(green)

    def test_a_missing_result_is_red_despite_green_previews_and_green_other_runs(self):
        runs = [run(n) for n in ("preview", "Vercel", "Vercel Preview Comments", "plan", "node")]
        self.assertEqual((False, "the `result` check is not there"), pr_green.verdict(SHA, runs))
        green, _ = pr_green.verdict(SHA, runs + [run("result")])
        self.assertTrue(green)


if __name__ == "__main__":
    unittest.main()
