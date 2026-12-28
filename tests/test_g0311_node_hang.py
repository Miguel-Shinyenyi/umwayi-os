"""G-0311: the node job hang of run a36c5da (a browser that was slow to start was never killed) and the two workflow lines.
The workflows are read as text; the browser fix itself is tested by ui/test/browserstart.test.mjs."""
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEPLOY = (REPO / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
DEPLOY_CODE = "\n".join(line for line in DEPLOY.splitlines() if not line.lstrip().startswith("#"))
BROWSER = (REPO / "ui" / "tools" / "browser.mjs").read_text(encoding="utf-8")


def check_step():
    """The step that says Deploy skipped (G-0722c moved it from the old second job into the deploy job)."""
    return DEPLOY_CODE.split("- name: The tests passed for this commit")[1].split("- uses:")[0]


class SkippedDeployLineTests(unittest.TestCase):
    def test_there_is_no_second_job_any_more(self):
        self.assertNotIn("\n  skipped:\n", DEPLOY_CODE)

    def test_the_line_is_one_visible_sentence_in_the_run_summary_and_says_nothing_was_deployed(self):
        step = check_step()
        self.assertIn('"$GITHUB_STEP_SUMMARY"', step)
        self.assertIn("Deploy skipped: the tests workflow has no successful run on main for ${COMMIT:0:7}", step)
        self.assertIn("Nothing was deployed.", step)

    def test_a_skipped_deploy_ends_red(self):
        step = check_step()
        self.assertIn("::error::$line", step)
        self.assertIn("exit 1", step)
        self.assertNotIn("cancelled\" ]", step)

    def test_the_event_values_reach_the_script_only_through_the_environment(self):
        run = check_step().split("run: |")[1]
        self.assertNotIn("${{", run, "an expression inside the script text would be a shell injection point")

    def test_a_manual_run_never_reaches_the_check(self):
        self.assertIn("if: github.event_name == 'schedule'", check_step())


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
