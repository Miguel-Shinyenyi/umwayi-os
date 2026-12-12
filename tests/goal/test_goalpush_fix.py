"""G-0056 T-01: publish of a fixed task. The task already has a draft pull request (the logbook says so). Publish pushes its branch as a
fast-forward, does not wait for that pull request while it is open, reopens it when it is closed, and opens no new one. `origin` is a
local bare repo and the one gh call is replaced, so nothing here reaches GitHub."""
import io
import json
import time
import unittest
from unittest import mock

from umwayi import goal as gl, goalpr, goalpush, logbook
from tests.test_goalpush import BRANCH, GOAL, REF, REPO, TASK, WHEN, Base

OWN = 7


class FixedTaskBase(Base):
    open_prs = []
    own_state = "OPEN"

    def setUp(self):
        super().setUp()
        self.old = self.tip
        self.git(self.root, "push", "--quiet", "origin", f"{self.old}:{REF}")  # the first publish, before the fix
        self.commit("fix")
        self.git(self.root, "update-ref", REF, "HEAD")
        self.tip = self.git(self.root, "rev-parse", REF)
        self.gh_calls = []

    def earlier_pr(self, number=OWN):
        self.log(logbook.Entry(WHEN, goalpush.SOURCE, f"Goal {GOAL} task {TASK}: draft pull request attempt ended",
                               f"Pull requests asked for: 1. Opened as a draft: 1, number {number}.", "Nothing was merged."))

    def ctx(self):
        self.out, self.err = io.StringIO(), io.StringIO()
        return gl.make_ctx(self.root, out=lambda line: self.out.write(line + "\n"),
                           err=lambda line: self.err.write(line + "\n"), now=int(time.time()))

    def gh(self, argv):
        self.gh_calls.append(list(argv))
        if argv[1:3] == ["pr", "list"]:
            return 0, json.dumps(self.open_prs).encode()
        if argv[1:3] == ["pr", "view"]:
            return 0, json.dumps({"state": self.own_state}).encode()
        if argv[1:3] == ["pr", "reopen"]:
            return 0, b""
        return 0, f"https://github.com/{REPO}/pull/9\n".encode()

    def publish(self):
        with mock.patch.object(goalpr, "_origin_on_github", lambda root, r: True), \
                mock.patch.object(goalpr.shutil, "which", lambda name: "/usr/local/bin/gh"), \
                mock.patch.object(goalpr, "_gh", self.gh), \
                mock.patch.object(goalpr.gs, "read_goal", lambda root, goal: {}), \
                mock.patch.object(goalpr.gs, "read_task", lambda root, goal, task: {"tip": None, "base": None, "state": "in review"}), \
                mock.patch.object(goalpr, "pr_text", lambda *a, **kw: ("title", "body")):
            return gl.publish(self.ctx(), GOAL, TASK, REPO)

    def kinds(self):
        return [c[2] for c in self.gh_calls if c[1] == "pr"]

    def remote_tip(self):
        return self.git(self.bare, "rev-parse", REF)


class FixedTaskPushTests(FixedTaskBase):
    def test_the_push_is_a_fast_forward_of_the_old_remote_tip_with_no_force(self):
        self.in_review()
        self.earlier_pr()
        calls = self.spy()
        self.assertEqual(self.publish(), 0)
        pushes = self.pushes(calls)
        self.assertEqual(len(pushes), 1)
        argv = pushes[0]
        self.assertEqual(argv[-1], f"{self.tip}:{REF}")
        self.assertFalse(argv[-1].startswith("+") or ":+" in argv[-1])
        for word in argv:
            self.assertNotIn(word, ("-f", "--force", "--mirror", "--delete"))
            self.assertFalse(word.startswith("--force"), word)
        self.assertEqual(self.remote_tip(), self.tip)
        self.assertNotEqual(self.old, self.tip)
        ancestor = self.git(self.bare, "merge-base", self.old, self.tip)
        self.assertEqual(ancestor, self.old)  # the old tip is inside the new history: nothing was rewritten

    def test_a_push_that_would_rewrite_the_remote_is_refused_by_git(self):
        self.in_review()
        self.earlier_pr()
        other = self.git(self.bare, "commit-tree", f"{self.old}^{{tree}}", "-m", "elsewhere")  # a remote tip the branch does not hold
        self.git(self.bare, "update-ref", REF, other)
        before = self.refs()
        self.assertEqual(self.publish(), 2)
        self.assertEqual(self.refs(), before)
        self.assertEqual(self.remote_tip(), other)


class OwnPullRequestOpenTests(FixedTaskBase):
    def test_its_own_open_pull_request_does_not_stop_the_publish(self):
        self.open_prs = [{"number": OWN}]
        self.in_review()
        self.earlier_pr()
        self.assertEqual(self.publish(), 0)
        self.assertEqual(self.remote_tip(), self.tip)
        self.assertNotIn("waits", self.err.getvalue())

    def test_it_opens_no_new_pull_request_and_no_second_draft(self):
        self.open_prs = [{"number": OWN}]
        self.in_review()
        self.earlier_pr()
        self.assertEqual(self.publish(), 0)
        self.assertEqual(self.kinds(), ["list"])
        self.assertFalse(any("create" in c or "--draft" in c for c in self.gh_calls))
        self.assertIn(f"Pull request #{OWN}", self.out.getvalue())
        self.assertIn("no new one was opened", self.out.getvalue())


class DifferentPullRequestTests(FixedTaskBase):
    def test_a_different_open_pull_request_still_gives_ask_me_first(self):
        self.open_prs = [{"number": 296}]
        self.in_review()
        self.earlier_pr()
        before = self.refs()
        self.assertEqual(self.publish(), 3)
        self.assertEqual(self.refs(), before)
        self.assertEqual(self.remote_tip(), self.old)
        self.assertIn("Ask me first", self.err.getvalue())
        self.assertIn("waits: pull request #296 is open", self.err.getvalue())

    def test_its_own_and_a_different_one_open_together_still_wait(self):
        self.open_prs = [{"number": OWN}, {"number": 296}]
        self.in_review()
        self.earlier_pr()
        self.assertEqual(self.publish(), 3)
        self.assertEqual(self.remote_tip(), self.old)
        self.assertIn("#296", self.err.getvalue())

    def test_a_task_with_no_earlier_pull_request_waits_for_any_open_one(self):
        self.open_prs = [{"number": OWN}]
        self.in_review()
        self.assertEqual(self.publish(), 3)
        self.assertEqual(self.remote_tip(), self.old)


class OwnPullRequestClosedTests(FixedTaskBase):
    own_state = "CLOSED"

    def test_a_closed_own_pull_request_is_reopened_and_no_new_one_is_opened(self):
        self.in_review()
        self.earlier_pr()
        self.assertEqual(self.publish(), 0)
        self.assertEqual(self.remote_tip(), self.tip)
        self.assertEqual(self.kinds(), ["list", "view", "reopen"])
        reopen = [c for c in self.gh_calls if c[2] == "reopen"][0]
        self.assertEqual(reopen[3:], [str(OWN), "--repo", REPO])
        self.assertFalse(any("create" in c for c in self.gh_calls))
        self.assertIn(f"Reopened pull request #{OWN}", self.out.getvalue())

    def test_the_reopen_is_logged_before_and_after(self):
        self.in_review()
        self.earlier_pr()
        self.assertEqual(self.publish(), 0)
        added = [e.added for e in self.entries()]
        self.assertIn(f"Goal {GOAL} task {TASK}: pull request reopen attempt starts", added)
        self.assertIn(f"Goal {GOAL} task {TASK}: pull request reopen attempt ended", added)

    def test_a_reopen_that_fails_is_a_no_after_the_push(self):
        self.in_review()
        self.earlier_pr()
        real = self.gh
        self.gh = lambda argv: (1, b"") if argv[1:3] == ["pr", "reopen"] else real(argv)
        self.assertEqual(self.publish(), 2)
        self.assertEqual(self.remote_tip(), self.tip)
        self.assertIn("was not reopened", self.err.getvalue())

    def test_a_merged_own_pull_request_pushes_nothing(self):
        self.own_state = "MERGED"
        self.in_review()
        self.earlier_pr()
        self.assertEqual(self.publish(), 3)
        self.assertEqual(self.remote_tip(), self.old)
        self.assertEqual(self.kinds(), ["list", "view"])


class NoEarlierPullRequestTests(FixedTaskBase):
    def test_a_task_with_no_earlier_pull_request_opens_one_draft_as_before(self):
        self.in_review()
        self.assertEqual(self.publish(), 0)
        self.assertEqual(self.kinds(), ["list", "create"])
        create = [c for c in self.gh_calls if c[2] == "create"]
        self.assertEqual(len(create), 1)
        self.assertIn("--draft", create[0])
        self.assertEqual(create[0][create[0].index("--head") + 1], BRANCH)
        self.assertIn("Opened draft pull request #9", self.out.getvalue())


class NeverMergesTests(FixedTaskBase):
    def test_publish_never_merges_and_never_marks_ready(self):
        for state, prs in (("OPEN", [{"number": OWN}]), ("CLOSED", []), ("OPEN", [{"number": 296}])):
            with self.subTest(state=state, prs=prs):
                self.gh_calls = []
                self.own_state, self.open_prs = state, prs
                self.earlier_pr()
                self.publish()
                for argv in self.gh_calls:
                    self.assertNotIn("merge", argv)
                    self.assertNotIn("ready", argv)
                    self.assertNotIn("--auto", argv)
                    self.assertNotIn("--squash", argv)
                self.assertNotIn("merge", self.kinds())
                self.assertNotIn("ready", self.kinds())


class ReopenArgvTests(unittest.TestCase):
    def test_the_argument_lists_are_fixed(self):
        self.assertEqual(goalpr.reopen_argv("/usr/local/bin/gh", REPO, 7), ["/usr/local/bin/gh", "pr", "reopen", "7", "--repo", REPO])
        self.assertEqual(goalpr.view_argv("/usr/local/bin/gh", REPO, 7),
                         ["/usr/local/bin/gh", "pr", "view", "7", "--repo", REPO, "--json", "state"])
        for bad in (("gh", REPO, 7), ("/usr/local/bin/gh", "bad", 7), ("/usr/local/bin/gh", REPO, 0),
                    ("/usr/local/bin/gh", REPO, "7"), ("/usr/local/bin/gh", REPO, True)):
            with self.assertRaises(ValueError):
                goalpr.reopen_argv(*bad)


if __name__ == "__main__":
    unittest.main()
