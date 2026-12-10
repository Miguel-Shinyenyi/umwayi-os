"""G-0093 T-01: `goal publish` goes on when the task branch moved past the reviewed tip only by commits of the pull request
number step: it merges main and pushes to the open pull request. Every other move is still `moved`.

`origin` is a local bare repo, GitHub, the number tool and the merge tool are doubles, and nothing here uses the network.
The number commits of the passing cases are made by the real number step (`goalpush.number_pr`). Modules are imported
whole so that their own tests do not run again here."""
import io
import json
import os
import time
import unittest
from unittest import mock

from umwayi import goal as gl, goalcommit, goalpr, goalpush, kill, logbook
from tests import test_goalpublish_number as number_tests
from tests import test_goalpublish_tests as publish_tests
from tests.test_goalpush import BRANCH, GOAL, REF, REPO, TASK, WHEN

OWN = 7
PART = "docs-parts/status-log/G-0002-T-01.md"
LOG = "docs/status-log.md"
MESSAGE = f"{goalcommit.AUTHOR}: the number {OWN} of the pull request of {BRANCH}"
SUPERVISOR = ("-c", f"user.name={goalcommit.AUTHOR}", "-c", "user.email=umwayi-os@invalid")


class AfterNumber(number_tests.Number):
    def setUp(self):
        super().setUp()
        self.gh_calls = []

    def published(self):
        """A task in review whose reviewed tip is on origin and has an open pull request in the logbook."""
        self.in_review()
        self.git(self.root, "push", "--quiet", "origin", f"{self.tip}:{REF}")
        self.log(logbook.Entry(WHEN, goalpush.SOURCE, f"Goal {GOAL} task {TASK}: draft pull request attempt ended",
                               f"Pull requests asked for: 1. Opened as a draft: 1, number {OWN}.", "Nothing was merged."))
        self.order.clear()

    def gh(self, argv):
        self.gh_calls.append(list(argv))
        if argv[1:3] == ["pr", "list"]:
            return 0, json.dumps([{"number": OWN}]).encode()
        return 1, b""

    def publish_open(self):
        """`goal publish` with GitHub faked: the one open pull request is the task's own."""
        out, err = io.StringIO(), io.StringIO()
        ctx = gl.make_ctx(self.root, out=lambda line: out.write(line + "\n"), err=lambda line: err.write(line + "\n"),
                          now=int(time.time()))
        with mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: True), \
                mock.patch.object(goalpr.shutil, "which", lambda name: "/usr/local/bin/gh"), \
                mock.patch.object(goalpr, "_gh", self.gh):
            code = gl.publish(ctx, GOAL, TASK, REPO)
        return code, out.getvalue(), err.getvalue()

    def branch(self):
        return self.git(self.root, "rev-parse", REF)

    def write(self, path, text="x\n"):
        full = os.path.join(self.worktree, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)

    def by_hand(self, paths, message=MESSAGE, who=SUPERVISOR):
        """A commit on the task branch that the number step did not run."""
        for path in paths:
            self.write(path, f"{message}\n")
            self.git(self.worktree, "add", "--", path)
        self.git(self.worktree, *who, "commit", "--quiet", "-m", message)

    def moved(self):
        """Publish says `moved`: nothing is merged or pushed and neither branch changes."""
        local, remote = self.branch(), self.remote_tip()
        self.origin_ahead()
        self.tool(0, merge=True)
        self.order.clear()
        code, _out, err = self.publish_open()
        self.assertEqual(code, 2, err)
        self.assertIn("(moved)", err)
        self.assertEqual(self.order, [])
        self.assertEqual((self.branch(), self.remote_tip()), (local, remote))


class MergedAndPushedTests(AfterNumber):
    def merged_and_pushed(self, commits):
        number_tip = self.branch()
        self.assertEqual(self.git(self.root, "rev-list", "--count", f"{self.tip}..{number_tip}"), str(commits))
        main = self.origin_ahead()
        self.tool(0, merge=True)
        self.order.clear()
        code, out, err = self.publish_open()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", "push"])
        new = self.branch()
        self.assertEqual(self.remote_tip(), new)
        self.git(self.root, "merge-base", "--is-ancestor", number_tip, new)
        self.git(self.root, "merge-base", "--is-ancestor", main, new)
        self.assertIn(f"Pull request #{OWN}", out)
        self.assertEqual([c[2] for c in self.gh_calls], ["list"])  # no new pull request, nothing merged or readied

    def number_writes(self, *paths):
        """The real number step, with a tool that writes only `paths`."""
        def tool(worktree, environ, number):
            for path in paths:
                self.write(path, f"pr: {number}\n")
            return 0
        with mock.patch.object(goalpush, "_pr_number_tool", tool):
            self.assertEqual(self.number(OWN), "numbered")
        self.assertEqual(self.git(self.root, "show", "--name-only", "--format=", REF).split(), sorted(paths))

    def test_a_number_commit_on_the_status_part(self):
        self.published()
        self.number_writes(PART)
        self.merged_and_pushed(1)

    def test_a_number_commit_on_the_status_log(self):
        self.published()
        self.number_writes(LOG)
        self.merged_and_pushed(1)

    def test_two_number_commits_on_both_files(self):
        self.published()
        self.number_writes(PART)
        self.number_writes(LOG)
        self.merged_and_pushed(2)

    def test_a_number_commit_that_never_reached_origin_is_pushed_when_main_is_not_ahead(self):
        self.published()
        self.by_hand([PART])
        self.order.clear()
        code, _out, err = self.publish_open()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["push"])
        self.assertEqual(self.remote_tip(), self.branch())


class NotTheNumberStepTests(AfterNumber):
    def test_another_author_and_message_on_the_status_part(self):
        self.published()
        self.by_hand([PART], message="a later fix", who=())
        self.moved()

    def test_the_message_with_another_author(self):
        self.published()
        self.by_hand([PART], who=())
        self.moved()

    def test_the_author_with_another_message(self):
        for message in ("a later fix", MESSAGE + " and more", MESSAGE + "\n\nmore",
                        MESSAGE.replace(BRANCH, "umwayi/g-0002-t-02")):
            with self.subTest(message=message):
                self.setUp()
                self.published()
                self.by_hand([PART], message=message)
                self.moved()

    def test_an_earlier_commit_under_a_number_commit(self):
        self.published()
        self.by_hand([PART], message="a later fix", who=())
        self.assertEqual(self.number(OWN), "numbered")
        self.moved()

    def test_a_number_commit_that_also_changes_another_file(self):
        for other in ("README.md", "umwayi/x.py", "docs-parts/status-log/G-0002-T-02.md"):
            with self.subTest(other=other):
                self.setUp()
                self.published()
                self.by_hand([PART, other])
                self.moved()

    def test_a_number_commit_that_makes_the_status_part_a_link(self):
        self.published()
        os.makedirs(os.path.dirname(os.path.join(self.worktree, PART)), exist_ok=True)
        os.symlink("/etc/hosts", os.path.join(self.worktree, PART))
        self.git(self.worktree, "add", "--", PART)
        self.git(self.worktree, *SUPERVISOR, "commit", "--quiet", "-m", MESSAGE)
        self.moved()


class NotADescendantTests(AfterNumber):
    def elsewhere(self, message, who):
        """Move the branch to a commit on the parent of the reviewed tip, with the status part."""
        self.git(self.worktree, "reset", "--quiet", "--hard", self.tip + "^")
        self.by_hand([PART], message=message, who=who)
        self.assertNotIn(self.tip, self.git(self.root, "rev-list", REF).split())

    def test_another_history(self):
        self.published()
        self.elsewhere("another history", ())
        self.moved()

    def test_a_number_commit_on_another_history(self):
        self.published()
        self.elsewhere(MESSAGE, SUPERVISOR)
        self.moved()

    def test_a_branch_behind_the_reviewed_tip(self):
        self.published()
        self.git(self.worktree, "reset", "--quiet", "--hard", self.tip + "^")
        self.moved()


class KillTests(AfterNumber):
    def test_the_kill_switch_pushes_nothing(self):
        self.published()
        self.assertEqual(self.number(OWN), "numbered")
        local, remote = self.branch(), self.remote_tip()
        self.origin_ahead()
        self.tool(0, merge=True)
        self.order.clear()
        kill.turn_on(self.root, logbook.read_checked(self.root)[-1].date)
        code, _out, err = self.publish_open()
        self.assertEqual(code, 3, err)
        self.assertEqual(self.order, [])
        self.assertEqual((self.branch(), self.remote_tip()), (local, remote))


class FailedTestAfterMergeTests(publish_tests.Publish):
    """The real supervisor and real test files, as in tests/test_goalpublish_tests.py."""

    def test_a_failing_task_test_pushes_nothing_and_fails_the_task(self):
        goal = self.reviewed()
        reviewed = self.branch_tip(goal)
        part = f"docs-parts/status-log/{goal}-T-01.md"

        def tool(worktree, environ, number):
            with open(os.path.join(worktree, part), "a", encoding="utf-8") as f:
                f.write(f"pr: {number}\n")
            return 0

        with mock.patch.object(goalpush, "_has_pr_number_tool", lambda worktree: True), \
                mock.patch.object(goalpush, "_pr_number_tool", tool):
            self.assertEqual(goalpush.number_pr(self.root, goal, publish_tests.T1, publish_tests.REPO, OWN,
                                                when=logbook.read_checked(self.root)[-1].date), "numbered")
        number_tip, remote = self.branch_tip(goal), self.remote()
        self.assertNotEqual(number_tip, reviewed)
        self.order.clear()
        code, _out, err = self.publish(goal)
        self.assertEqual(code, 2, err)
        self.assertIn("(tests_failed)", err)
        self.assertEqual(self.order, ["merge", publish_tests.FIRST_ID, publish_tests.SECOND_ID])
        self.assertEqual(self.remote(), remote)
        self.assertEqual(self.prs, [])
        t = self.record(goal)
        self.assertEqual((t["state"], t["reason"], t["tip"]), ("failed", "tests", self.branch_tip(goal)))
        self.assertEqual(self.tries(goal), [(1, "failed")])


if __name__ == "__main__":
    unittest.main()
