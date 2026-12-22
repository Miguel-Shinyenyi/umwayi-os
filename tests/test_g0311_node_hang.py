"""G-0311: the node job hang of run a36c5da (a browser that was slow to start was never killed) and the two workflow lines.
The workflows are read as text; the browser fix itself is tested by ui/test/browserstart.test.mjs."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEPLOY = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
DEPLOY_CODE = "\n".join(line for line in DEPLOY.splitlines() if not line.lstrip().startswith("#"))
BROWSER = (REPO / "ui" / "tools" / "browser.mjs").read_text(encoding="utf-8")


def skipped_job():
    return DEPLOY_CODE.split("\n  skipped:\n")[1]


class SkippedDeployLineTests(unittest.TestCase):
    def test_a_second_job_runs_exactly_when_the_deploy_job_is_skipped_for_a_tests_run(self):
        job = skipped_job()
        self.assertIn("github.event_name == 'workflow_run'", job.split("runs-on")[0])
        self.assertIn("!(github.event.workflow_run.conclusion == 'success' && github.event.workflow_run.event == 'push')",
                      job.split("runs-on")[0])
        # the deploy job's own condition is the opposite for a workflow_run
        self.assertIn("github.event.workflow_run.conclusion == 'success' && github.event.workflow_run.event == 'push'",
                      DEPLOY_CODE.split("\n  deploy:\n")[1].split("\n  skipped:")[0])

    def test_the_line_is_one_visible_sentence_in_the_run_summary_and_says_nothing_was_deployed(self):
        job = skipped_job()
        self.assertIn('"$GITHUB_STEP_SUMMARY"', job)
        self.assertIn("Deploy skipped: the tests run on main for ${TESTS_SHA:0:7} ended ${TESTS_CONCLUSION}", job)
        self.assertIn("Nothing was deployed.", job)

    def test_a_skipped_deploy_ends_red_except_after_a_cancelled_tests_run(self):
        run = skipped_job().split("run: |")[1]
        self.assertIn('if [ "$TESTS_CONCLUSION" != "cancelled" ]; then', run)
        self.assertIn("::error::Deploy skipped", run)
        self.assertIn("exit 1", run)

    def test_the_job_has_no_secret_no_checkout_no_token_and_no_permission(self):
        job = skipped_job()
        self.assertNotIn("secrets.", job)
        self.assertNotIn("MODAL_TOKEN", job)
        self.assertNotIn("checkout", job)
        self.assertNotIn("uses:", job)
        self.assertIn("permissions: {}", job)
        self.assertIn("timeout-minutes: 5", job)

    def test_the_event_values_reach_the_script_only_through_the_environment(self):
        run = skipped_job().split("run: |")[1]
        self.assertNotIn("${{", run, "an expression inside the script text would be a shell injection point")
        self.assertEqual(len(re.findall(r"\$\{\{ github\.event\.workflow_run\.\w+ \}\}", skipped_job().split("run: |")[0])), 3)

    def test_the_old_rules_still_hold_a_manual_run_never_reaches_the_notice(self):
        self.assertNotIn("workflow_dispatch", skipped_job().split("runs-on")[0])


class BrowserLaunchSourceTests(unittest.TestCase):
    def test_every_way_out_of_launch_that_hands_nothing_over_kills_the_browser(self):
        launch = BROWSER.split("export async function launch")[1]
        self.assertIn("const dispose = () =>", launch)
        self.assertIn("child.kill('SIGKILL')", launch.split("const dispose")[1].split("};")[0])
        self.assertIn("child.stderr.destroy()", launch.split("const dispose")[1].split("};")[0])
        self.assertEqual(launch.count("dispose();"), 2, "the start path and the DevTools connection path")
        self.assertIn("catch (e) { dispose(); throw e; }", launch)

    def test_close_can_be_called_twice(self):
        self.assertIn("if (gone) return;", BROWSER.split("async close()")[-1])


if __name__ == "__main__":
    unittest.main()
