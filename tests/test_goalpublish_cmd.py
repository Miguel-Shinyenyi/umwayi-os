"""Goal publish step 3: the command `umwayi goal publish GOAL TASK --repo OWNER/NAME` (umwayi/goal.py, umwayi/cli.py).
It calls umwayi/goalpush.py and opens no pull request. `origin` is always a local bare repo, so nothing here uses the
network. The set up is the one of tests/test_goalpush.py."""
import contextlib
import io
import unittest

from umwayi import cli, goalpush, kill
from tests.test_goalpush import BRANCH, GOAL, REF, REPO, TASK, WHEN, Base, rules_text

NO_PR = "No pull request was opened"


class Cmd(Base):
    def run_cmd(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = cli.main(["--root", str(self.root), "goal", "publish", *argv], out=out)
        self.assertNotEqual(code, 1, msg=argv)
        return code, out.getvalue(), err.getvalue()

    def publish(self, goal=GOAL, task=TASK, repo=REPO):
        return self.run_cmd(goal, task, "--repo", repo)

    def nothing_pushed(self):
        self.assertEqual(self.refs(), "")


class PushedTests(Cmd):
    def test_exit_0_after_a_push_to_a_local_bare_repo_and_no_pull_request(self):
        self.in_review()
        code, out, _err = self.publish()
        self.assertEqual(code, 0)
        self.assertEqual(self.refs(), f"{REF} {self.tip}")
        self.assertIn(f"pushed branch {BRANCH} to {REPO}", out)
        self.assertIn(NO_PR, out)

    def test_the_two_logbook_entries_are_written(self):
        self.in_review()
        self.assertEqual(self.publish()[0], 0)
        self.assertEqual([e.added for e in self.entries()],
                         [f"Goal {GOAL} task {TASK}: push attempt starts", f"Goal {GOAL} task {TASK}: push attempt ended"])


class AskTests(Cmd):
    def test_an_ask_me_first_rule_is_exit_3(self):
        self.in_review()
        (self.root / "rules.yaml").write_text(rules_text("ask"), encoding="utf-8")
        code, _out, err = self.publish()
        self.assertEqual(code, 3)
        self.assertIn("Ask me first", err)
        self.assertIn(NO_PR, err)
        self.nothing_pushed()

    def test_no_rule_is_exit_3(self):
        self.in_review()
        (self.root / "rules.yaml").write_text(rules_text(None), encoding="utf-8")
        self.assertEqual(self.publish()[0], 3)
        self.nothing_pushed()

    def test_the_kill_switch_on_is_exit_3(self):
        self.in_review()
        kill.turn_on(self.root, WHEN)
        code, _out, err = self.publish()
        self.assertEqual(code, 3)
        self.assertIn("kill", err)
        self.nothing_pushed()


class NoTests(Cmd):
    def test_a_no_rule_is_exit_2(self):
        self.in_review()
        (self.root / "rules.yaml").write_text(rules_text("no"), encoding="utf-8")
        code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("No:"), err)
        self.nothing_pushed()

    def test_a_push_git_refuses_is_exit_2(self):
        self.in_review()
        self.commit("two")
        self.git(self.root, "push", "--quiet", "origin", "HEAD:" + REF)
        before = self.refs()
        code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertIn("(failed)", err)
        self.assertEqual(self.refs(), before)

    def test_a_failed_push_is_exit_2(self):
        self.in_review()
        self.spy(result=lambda: (1, b"SECRET-GIT-OUTPUT"))
        code, out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertNotIn("SECRET-GIT-OUTPUT", out + err)
        self.nothing_pushed()

    def test_a_task_not_in_review_is_exit_2(self):
        self.goal_entries()
        self.assertEqual(self.publish()[0], 2)
        self.nothing_pushed()

    def test_another_origin_is_exit_2(self):
        self.in_review()
        self.assertEqual(self.publish(repo="owner/other")[0], 2)
        self.nothing_pushed()


class UsageTests(Cmd):
    def usage(self, *argv):
        self.in_review()
        calls = self.spy()
        code, _out, _err = self.run_cmd(*argv)
        self.assertEqual(code, 64, msg=argv)
        self.assertEqual(calls, [])
        self.nothing_pushed()

    def test_a_bad_goal_id_is_exit_64(self):
        self.usage("G-12", TASK, "--repo", REPO)

    def test_a_goal_id_longer_than_the_push_takes_is_exit_64(self):
        self.usage("G-0000002", TASK, "--repo", REPO)

    def test_a_bad_task_id_is_exit_64(self):
        self.usage(GOAL, "T-1", "--repo", REPO)

    def test_a_bad_repo_is_exit_64(self):
        self.usage(GOAL, TASK, "--repo", "owner")

    def test_a_repo_ending_in_git_is_exit_64(self):
        self.usage(GOAL, TASK, "--repo", REPO + ".git")

    def test_a_repo_that_is_an_option_is_exit_64(self):
        self.usage(GOAL, TASK, "--repo=--force")

    def test_a_missing_repo_is_exit_64(self):
        self.usage(GOAL, TASK)

    def test_a_missing_task_is_exit_64(self):
        self.usage(GOAL, "--repo", REPO)


class WiringTests(unittest.TestCase):
    def test_publish_is_a_goal_command(self):
        self.assertIn("publish", cli.GOAL_COMMANDS)
        self.assertEqual(goalpush.SOURCE, "umwayi goal publish")


if __name__ == "__main__":
    unittest.main()
