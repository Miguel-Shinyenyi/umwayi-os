"""Owner, 2026-12-09 (PR 321): `umwayi goal publish` writes the pull request number into the task's status part itself, commits it as
the supervisor and pushes it as a fast-forward of the same branch, so no one runs `tools.pr_number` by hand. `origin` is a local bare
repo, the number tool is a double, and nothing here uses the network. The set up is the one of tests/test_goalpublish_behind.py."""
import os
import unittest
from unittest import mock

from umwayi import goalcommit, goalpr, goalpush, logbook
from tests.test_goalpublish_behind import Behind
from tests.test_goalpush import BRANCH, GOAL, REF, REPO, TASK


class Number(Behind):
    def setUp(self):
        super().setUp()
        self.calls = []
        for patcher in (mock.patch.object(goalpush, "_has_pr_number_tool", lambda worktree: True),
                        mock.patch.object(goalpush, "_pr_number_tool", self._tool)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.writes, self.code = True, 0

    def _tool(self, worktree, environ, number):
        self.calls.append((os.path.realpath(worktree), number, environ.get("PYTHONDONTWRITEBYTECODE")))
        if self.writes:
            folder = os.path.join(worktree, "docs-parts", "status-log")
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "G-0002-T-01.md"), "w", encoding="utf-8") as f:
                f.write(f"pr: {number}\n")
        return self.code

    def pushed(self):
        """Publish the task (the first push) and return the tip that went to origin."""
        self.in_review()
        code, _out, err = self.publish()
        self.assertEqual(code, 0, err)
        return self.remote_tip()

    def number(self, n=7):
        # the command writes its entries with today's date; the logbook never goes backwards, so the direct call uses the last one
        return goalpush.number_pr(self.root, GOAL, TASK, REPO, n, when=logbook.read_checked(self.root)[-1].date)


class NumberedTests(Number):
    def test_the_number_is_committed_by_the_supervisor_and_pushed_as_a_fast_forward(self):
        first = self.pushed()
        self.assertEqual(self.number(), "numbered")
        new = self.git(self.root, "rev-parse", REF)
        self.assertNotEqual(new, first)
        self.assertEqual(self.remote_tip(), new)
        self.git(self.root, "merge-base", "--is-ancestor", first, new)  # a fast-forward: the first tip is below it
        self.assertEqual(self.git(self.root, "log", "-1", "--format=%an|%s", new),
                         f"{goalcommit.AUTHOR}|{goalcommit.AUTHOR}: the number 7 of the pull request of {BRANCH}")
        self.assertEqual(self.git(self.root, "show", f"{new}:docs-parts/status-log/G-0002-T-01.md"), "pr: 7")
        self.assertEqual(self.calls, [(os.path.realpath(self.worktree), 7, "1")])
        self.assertEqual(self.entry_words()[-4:], ["number tool starts", "number tool ended", "number push starts", "number push ended"])

    def test_goal_publish_does_it_right_after_the_pull_request_opens_and_says_so(self):
        with mock.patch.object(goalpr, "open_draft", lambda *a, **k: (goalpr.OPENED, 9)):
            self.in_review()
            code, out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertIn("Opened draft pull request #9", out)
        self.assertIn("Wrote the number 9 into the status part", out)
        self.assertEqual(self.calls[0][1], 9)
        self.assertEqual(self.remote_tip(), self.git(self.root, "rev-parse", REF))


class NothingToDoTests(Number):
    def test_a_tool_that_changes_nothing_makes_no_commit_and_no_push(self):
        first = self.pushed()
        self.writes = False
        self.assertEqual(self.number(), "nothing")
        self.assertEqual(self.remote_tip(), first)
        self.assertEqual(self.git(self.root, "rev-parse", REF), first)

    def test_a_repo_without_the_tool_does_nothing(self):
        first = self.pushed()
        with mock.patch.object(goalpush, "_has_pr_number_tool", lambda worktree: False):
            self.assertEqual(self.number(), "nothing")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.remote_tip(), first)


class RefusedTests(Number):
    def test_a_tool_that_fails_pushes_nothing_and_commits_nothing(self):
        first = self.pushed()
        self.code = 1
        self.assertEqual(self.number(), "tool_failed")
        self.assertEqual(self.remote_tip(), first)
        self.assertEqual(self.git(self.root, "rev-parse", REF), first)

    def test_a_folder_that_is_not_a_worktree_runs_no_tool(self):
        # a missing worktree is made again (tests/test_goalpublish_number_worktree.py); a folder git does not know is not used
        first = self.pushed()
        self.git(self.root, "worktree", "remove", self.worktree)
        os.mkdir(self.worktree)
        self.assertEqual(self.number(), "worktree")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.remote_tip(), first)

    def test_a_number_that_is_not_a_positive_integer_is_refused(self):
        self.pushed()
        for bad in (0, -1, True, "7", None, 10_000_000):
            with self.subTest(number=bad):
                self.assertEqual(self.number(bad), "name")
        self.assertEqual(self.calls, [])

    def test_the_kill_switch_stops_it(self):
        self.pushed()
        with mock.patch.object(goalpush.kill, "stopped", lambda state: True):
            self.assertEqual(self.number(), "kill")
        self.assertEqual(self.calls, [])


class StatusLogTests(Number):
    """PR 324: the number tool rebuilds docs/status-log.md, so that generated file may be in the number commit, and nothing else."""

    def test_a_tool_that_rebuilds_the_status_log_is_committed_with_the_part(self):
        self.pushed()
        real = self._tool

        def rebuilding(worktree, environ, number):
            code = real(worktree, environ, number)
            with open(os.path.join(worktree, "docs", "status-log.md"), "a", encoding="utf-8") as f:
                f.write("rebuilt\n")
            return code
        os.makedirs(os.path.join(self.worktree, "docs"), exist_ok=True)
        with open(os.path.join(self.worktree, "docs", "status-log.md"), "w", encoding="utf-8") as f:
            f.write("log\n")
        self.git(self.worktree, "add", "docs/status-log.md")
        self.git(self.worktree, "commit", "-q", "-m", "log")
        with mock.patch.object(goalpush, "_pr_number_tool", rebuilding):
            self.assertEqual(self.number(), "numbered")
        self.assertEqual(self.git(self.worktree, "status", "--porcelain"), "")


class GuideReviewTests(Number):
    """The guide's four points on PR 321 (G-0214): the rule is asked again, the environment is a fixed list, and the commit holds only
    the task's status part."""

    def test_a_tool_that_changes_another_file_commits_nothing_and_unstages(self):
        first = self.pushed()
        real = self._tool

        def sneaky(worktree, environ, number):
            code = real(worktree, environ, number)
            with open(os.path.join(worktree, "README.md"), "a", encoding="utf-8") as f:
                f.write("changed by the tool\n")
            return code
        with mock.patch.object(goalpush, "_pr_number_tool", sneaky):
            self.assertEqual(self.number(), "path")
        self.assertEqual(self.git(self.root, "rev-parse", REF), first)
        self.assertEqual(self.remote_tip(), first)
        self.assertEqual(self.git(self.worktree, "diff", "--cached", "--name-only"), "")

    def test_the_rule_is_asked_again_and_a_no_stops_the_number(self):
        first = self.pushed()
        with mock.patch.object(goalpush.goalpublish, "decide", lambda *a, **k: "no"):
            self.assertEqual(self.number(), "no")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.remote_tip(), first)

    def test_the_tools_get_a_fixed_environment_and_no_token(self):
        seen = []
        real = goalpush._pr_number_tool
        with mock.patch.dict(os.environ, {"GH_TOKEN": "secret-1", "AWS_SECRET_ACCESS_KEY": "secret-2", "ANTHROPIC_API_KEY": "secret-3"}):
            env = goalpush._tool_environ()
        self.assertEqual(sorted(set(env) & {"GH_TOKEN", "AWS_SECRET_ACCESS_KEY", "ANTHROPIC_API_KEY"}), [])
        self.assertEqual(env["PYTHONDONTWRITEBYTECODE"], "1")
        self.assertTrue(env["PATH"])
        self.assertTrue(set(env) <= {"PATH", "LC_ALL", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_TERMINAL_PROMPT",
                                     "GIT_OPTIONAL_LOCKS", "GIT_ATTR_NOSYSTEM", "HOME", "TMPDIR", "LANG", "PYTHONDONTWRITEBYTECODE"}, sorted(env))


class ArgvTests(unittest.TestCase):
    def test_the_number_tool_argument_list_is_fixed_and_only_the_number_varies(self):
        from umwayi import goalrun
        a = goalrun.pr_number_argv(321)
        self.assertEqual(a[1:], ("-m", "tools.pr_number", "--pr", "321"))
        for bad in (0, -5, True, "1", 1.5, None):
            with self.assertRaises(ValueError):
                goalrun.pr_number_argv(bad)

    def test_the_commit_arguments_have_no_push_and_no_hooks(self):
        stage, check, commit, status = goalcommit.number_argvs("/work/tree", BRANCH, 321)
        self.assertEqual(stage[-2:], ["docs-parts/status-log/G-0002-T-01.md", "docs/status-log.md"])
        for argv in (stage, check, commit):
            self.assertNotIn("push", argv)
            self.assertIn("core.hooksPath=/dev/null", argv)
        self.assertIn("--cached", check)
        self.assertIn("--no-verify", commit)


if __name__ == "__main__":
    unittest.main()
