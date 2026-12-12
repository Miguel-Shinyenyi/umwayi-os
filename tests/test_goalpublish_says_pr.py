"""G-0100: `goal publish` prints the number of a draft pull request that was opened, and reports a failed open only when the task
branch has no open pull request. `origin` is a local bare repo that is taken to be on GitHub and `gh` is a double, so nothing here
uses the network. The set up is the one of tests/test_goalpublish_cmd.py."""
import json
import shutil
import unittest
from types import SimpleNamespace
from unittest import mock

from umwayi import goalpr
from tests.test_goalpublish_cmd import Cmd
from tests.test_goalpush import BRANCH, GOAL, REPO, TASK

GH = "/fake/gh"
NO_DRAFT = "no draft pull request was opened"


def prs(*numbers, head=BRANCH, fork=False):
    return 0, json.dumps([{"number": n, "headRefName": head, "isCrossRepository": fork} for n in numbers]).encode()


class SaysPr(Cmd):
    def setUp(self):
        super().setUp()
        self.gh_calls = []
        self.create, self.lookup = (1, b""), prs()
        which = shutil.which
        # the base set up has no task file or goal file, so goalpr alone gets empty records; the states come from the real logbook
        records = SimpleNamespace(view=goalpr.gs.view, read_task=lambda *a: {}, read_goal=lambda *a: {})
        for patcher in (mock.patch.object(shutil, "which", lambda name, *a, **k: GH if name == "gh" else which(name, *a, **k)),
                        mock.patch.object(goalpr, "_gh", self._gh),
                        mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: True),
                        mock.patch.object(goalpr, "gs", records),
                        mock.patch.object(goalpr, "pr_text", lambda *a, **kw: ("title", "body\n"))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _gh(self, argv):
        self.gh_calls.append(argv)
        if argv[1:3] == ["pr", "create"]:
            return self.create
        if "--head" in argv:
            return self.lookup
        return 0, b"[]"  # no pull request is open before the push

    def go(self):
        self.in_review()
        self.gh_calls.clear()
        code, out, err = self.publish()
        self.assertEqual([a[1:3] for a in self.gh_calls][:2], [["pr", "list"], ["pr", "create"]], out + err)
        return code, out, err

    def unrecorded(self):
        real = goalpr._log

        def log(root, when, goal, task, what, *rest):
            return False if what == "draft pull request attempt ended" else real(root, when, goal, task, what, *rest)
        patcher = mock.patch.object(goalpr, "_log", log)
        patcher.start()
        self.addCleanup(patcher.stop)


class FailedOpenTests(SaysPr):
    def test_an_open_pull_request_on_the_branch_is_printed_and_exit_0(self):
        self.lookup = prs(41)
        code, out, err = self.go()
        self.assertEqual(code, 0, err)
        self.assertIn("Pull request #41 is open", out)
        self.assertNotIn(NO_DRAFT, out + err)

    def test_no_open_pull_request_says_no_draft_was_opened_and_exit_2(self):
        code, _out, err = self.go()
        self.assertEqual(code, 2)
        self.assertIn(NO_DRAFT, err)

    def test_a_list_that_cannot_be_read_gives_the_failure_line_and_exit_2(self):
        for answer in ((1, b""), (0, b"not json"), (0, b"{}"), (0, b"\xff"), prs(41, head="umwayi/g-0009-t-09")):
            with self.subTest(answer=answer):
                self.lookup = answer
                self.assertIsNone(goalpr.branch_open_numbers(REPO, BRANCH))
        self.lookup = (1, b"")
        code, out, err = self.go()
        self.assertEqual(code, 2)
        self.assertIn(NO_DRAFT, err)
        self.assertNotIn("#", out + err)

    def test_a_pull_request_from_a_fork_is_not_taken(self):
        self.lookup = prs(41, fork=True)
        code, _out, err = self.go()
        self.assertEqual(code, 2)
        self.assertIn(NO_DRAFT, err)


class UnrecordedTests(SaysPr):
    def test_the_number_is_printed_with_the_logbook_failure(self):
        self.create = (0, f"https://github.com/{REPO}/pull/52\n".encode())
        self.unrecorded()
        code, out, err = self.go()
        self.assertEqual(code, 2)
        self.assertIn("pull request #52 is open", err)
        self.assertIn("logbook entry of the attempt could not be written", err)
        self.assertNotIn(NO_DRAFT, out + err)
        self.assertFalse([a for a in self.gh_calls[2:]], "the number is known, so nothing is looked up")

    def test_without_a_number_the_branch_is_looked_up(self):
        self.lookup = prs(53)
        self.unrecorded()
        code, out, err = self.go()
        self.assertEqual(code, 2)
        self.assertIn("pull request #53 is open", err)
        self.assertIn("logbook entry of the attempt could not be written", err)
        self.assertNotIn(NO_DRAFT, out + err)


class LookupTests(unittest.TestCase):
    def test_the_lookup_only_lists_the_open_pull_requests_of_the_branch(self):
        argv = goalpr.branch_open_argv(GH, REPO, BRANCH)
        self.assertEqual(argv, [GH, "pr", "list", "--repo", REPO, "--state", "open", "--head", BRANCH,
                                "--json", "number,headRefName,isCrossRepository", "--limit", "5"])

    def test_it_runs_that_one_command_and_nothing_else(self):
        calls = []
        with mock.patch.object(shutil, "which", lambda name: GH), \
                mock.patch.object(goalpr, "_gh", lambda argv: calls.append(argv) or prs(7, 3)):
            self.assertEqual(goalpr.branch_open_numbers(REPO, BRANCH), [3, 7])
        self.assertEqual(calls, [goalpr.branch_open_argv(GH, REPO, BRANCH)])

    def test_another_branch_shape_is_refused(self):
        for bad in ("main", "feature/x", f"{GOAL}-{TASK}", None):
            with self.assertRaises(ValueError):
                goalpr.branch_open_argv(GH, REPO, bad)


if __name__ == "__main__":
    unittest.main()
