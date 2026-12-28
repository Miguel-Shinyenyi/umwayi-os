"""G-0722c (owner order 2026-12-28): the deploy workflow runs at midnight UTC or by hand, never on a push.
The workflow is read as text, as in test_g0304_deploy.py; a real scheduled run cannot be tried here."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEXT = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
CODE = "\n".join(line for line in TEXT.splitlines() if not line.lstrip().startswith("#"))
ON = re.search(r"^on:\n((?:  .*\n)+)", CODE, re.M).group(1)
DEPLOY_JOB = CODE.split("\n  deploy:\n")[1]
CHECK = DEPLOY_JOB.split("- name: The tests passed for this commit")[1].split("- uses:")[0]


class TriggerTests(unittest.TestCase):
    def test_the_triggers_are_exactly_schedule_and_workflow_dispatch(self):
        self.assertEqual(re.findall(r"^  (\w+):", ON, re.M), ["schedule", "workflow_dispatch"])

    def test_the_cron_is_midnight_utc(self):
        self.assertEqual(re.findall(r"- cron: (.*)", ON), ['"0 0 * * *"'])
        self.assertIn("UTC", TEXT.split("\non:")[0])

    def test_no_push_no_pull_request_no_workflow_run(self):
        for word in ("workflow_run", "pull_request", "push:"):
            self.assertNotIn(word, CODE.split("\njobs:")[0], word)

    def test_the_ref_input_is_required_and_the_checkout_uses_it(self):
        self.assertRegex(ON, r"ref:\n\s+description: .*\n\s+required: true\n\s+type: string")
        self.assertIn("ref: ${{ inputs.ref || github.sha }}", CODE)
        self.assertIn("git merge-base --is-ancestor HEAD origin/main", CODE)


class CheckStepTests(unittest.TestCase):
    def test_the_check_is_the_first_step_and_runs_only_for_a_schedule(self):
        self.assertTrue(DEPLOY_JOB.split("steps:\n")[1].lstrip().startswith("- name: The tests passed for this commit"))
        self.assertIn("if: github.event_name == 'schedule'", CHECK)

    def test_it_asks_for_the_tests_run_of_that_exact_commit(self):
        self.assertIn('gh run list --workflow tests --commit "$COMMIT" --event push', CHECK)
        self.assertIn("COMMIT: ${{ github.sha }}", CHECK)
        self.assertIn("GH_TOKEN: ${{ github.token }}", CHECK)
        self.assertNotIn("${{", CHECK.split("run: |")[1])

    def test_a_missing_success_says_deploy_skipped_and_ends_red(self):
        run = CHECK.split("run: |")[1]
        self.assertIn("Deploy skipped:", run)
        self.assertIn('"$GITHUB_STEP_SUMMARY"', run)
        self.assertIn("::error::$line", run)
        self.assertTrue(run.rstrip().endswith("exit 1"))

    def test_the_job_adds_only_actions_read(self):
        perms = re.search(r"    permissions:\n((?:      .*\n)+)", DEPLOY_JOB).group(1)
        self.assertEqual(re.findall(r"^      (\w+): (\w+)", perms, re.M), [("contents", "read"), ("actions", "read")])
        self.assertRegex(CODE, r"\npermissions:\n  contents: read\n")


class KeptTests(unittest.TestCase):
    def test_the_modal_tokens_appear_in_one_step_only(self):
        self.assertEqual(CODE.count("secrets.MODAL_TOKEN_ID"), 1)
        self.assertEqual(CODE.count("secrets.MODAL_TOKEN_SECRET"), 1)
        self.assertNotIn("MODAL_TOKEN", CHECK)

    def test_there_is_no_skipped_job(self):
        self.assertEqual(re.findall(r"^  (\w+):\n    (?:if|runs-on)", CODE, re.M), ["deploy"])
        self.assertNotIn("\n  skipped:", CODE)

    def test_concurrency_and_pins_stay(self):
        self.assertRegex(CODE, r"concurrency:\n  group: deploy\n  cancel-in-progress: false")
        for use in re.findall(r"^\s*-?\s*uses:\s*(\S+)", CODE, re.M):
            self.assertRegex(use, r"^[\w./-]+@[0-9a-f]{40}$")


if __name__ == "__main__":
    unittest.main()
