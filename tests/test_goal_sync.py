"""`umwayi goal sync --repo OWNER/NAME` (umwayi/goal.py, umwayi/goalpr.py): record the task pull requests merged on GitHub as merged
(observed), then publish the oldest task in review with no opened draft when no pull request is open.

Every gh call is replaced: `goalpr._gh` is a fake from setUp on, so no test here starts the real gh or reaches GitHub. `origin` is not
on GitHub in these roots, so `goalpr._origin_on_github` is replaced too, and `goal.publish` is replaced to see what sync asks of it.
"""
import json
import os
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl, goalgit as gg, goalpr, goalstate as gs, kill, logbook

REPO = "owner/project"
GH = "/usr/local/bin/gh"


def sync_args(repo=REPO):
    return cs.ns(goal_command="sync", repo=repo)


class SyncCase(cs.CmdCase):
    def setUp(self):
        super().setUp()
        self.gh_calls = []
        self.open_prs = []
        self.merged = {}  # branch -> the JSON answer of gh for its merged pull requests
        self.publish_calls = []
        self.publish_code = 0
        patcher = mock.patch.object(goalpr, "_gh", self.fake_gh)  # never the real gh, from the first line of every test
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_gh(self, argv):
        self.gh_calls.append(list(argv))
        state = argv[argv.index("--state") + 1]
        if state == "open":
            return 0, json.dumps(self.open_prs).encode()
        if state == "merged":
            return 0, json.dumps(self.merged.get(argv[argv.index("--head") + 1], [])).encode()
        return 1, b""

    def fake_publish(self, ctx, goal, task, repo):
        self.publish_calls.append((goal, task, repo))
        ctx.say(f"Goal {goal} task {task}: pushed branch {gs.gp.branch_name(goal, task)} to {repo}.")
        ctx.say(f"Opened draft pull request #7 on {repo}.")
        return self.publish_code

    def sync(self, repo=REPO, origin=True):
        self.out.clear()
        self.err.clear()
        with mock.patch.object(goalpr, "_origin_on_github", lambda root, r: origin), \
                mock.patch.object(goalpr.shutil, "which", lambda name: GH), \
                mock.patch.object(gl, "publish", self.fake_publish):
            return gl.dispatch(self.ctx(), sync_args(repo))

    def scripts(self, goal, task):
        return [{"steps": rs.builder_steps(goal, task), "spend": 3}, {"steps": rs.tester_steps()}, {"steps": rs.check_steps()}]

    def in_review(self):
        """One more goal with its one task T-01 in review. Returns the goal id."""
        goal = self.g_approved()
        self.assertEqual(self.call("run", goal, scripts=self.scripts(goal, "T-01")), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.gh_calls.clear()
        return goal

    def merged_answer(self, goal, task, number=12, oid="c" * 40):
        branch = gs.gp.branch_name(goal, task)
        self.merged[branch] = [{"number": number, "headRefName": branch, "mergeCommit": {"oid": oid} if oid else None}]
        return branch

    def opened_draft(self, goal, task):
        goalpr._log(self.root, self.when, goal, task, "draft pull request attempt ended",
                    "Pull requests asked for: 1. Opened as a draft: 1, number 7.", "Nothing was merged and nothing was marked ready.")


class MergedTests(SyncCase):
    def test_a_merged_pull_request_records_the_task_merged_observed_like_goal_merged(self):
        goal = self.in_review()
        # G-0061 T-02: the worktree went at review; make it again on the branch, as a fix try would, to test the cleanup
        gg.make_fix(self.root, gs.read_task(self.root, goal, "T-01")["branch"])
        self.merged_answer(goal, "T-01")
        self.assertEqual(self.sync(), 0, self.err)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"], t["commit"]), ("merged", "observed", "c" * 40))
        tv = gs.view(self.root)[goal].tasks["T-01"]
        self.assertEqual((tv.state, tv.reason, tv.commit), ("merged", "observed", "c" * 40))
        added = [e.added for e in logbook.read_checked(self.root) if e.source == gs.SOURCE]
        self.assertIn(f"Goal {goal} task T-01: in review to merged (reason observed), commit {'c' * 40}", added)
        self.assertIn(f"Goal {goal} task T-01: worktree removed after merged (observed)", added)
        self.assertFalse(os.path.exists(str(self.root) + "-worktrees/g-0001-t-01"))
        self.assertIn(f"Goal {goal} task T-01 is merged (observed: pull request #12 on {REPO}", "\n".join(self.out))
        self.assertEqual(self.publish_calls, [])  # nothing is left in review

    def test_a_merge_with_no_commit_from_github_records_the_reviewed_tip(self):
        goal = self.in_review()
        tip = gs.read_task(self.root, goal, "T-01")["tip"]
        self.merged_answer(goal, "T-01", oid=None)
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["commit"], tip)

    def test_no_merged_pull_request_leaves_the_task_in_review(self):
        goal = self.in_review()
        self.opened_draft(goal, "T-01")
        self.open_prs = [{"number": 7}]
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")

    def test_merged_pull_requests_are_asked_only_with_the_read_only_list(self):
        goal = self.in_review()
        branch = self.merged_answer(goal, "T-01")
        self.sync()
        merged = [c for c in self.gh_calls if "merged" in c]
        self.assertEqual(merged, [goalpr.merged_argv(GH, REPO, branch)])
        self.assertEqual(merged[0][:3], [GH, "pr", "list"])
        self.assertEqual(merged[0][merged[0].index("--state") + 1], "merged")
        self.assertEqual(merged[0][merged[0].index("--head") + 1], branch)
        for c in self.gh_calls:
            self.assertEqual(c[1:3], ["pr", "list"], c)
            for word in ("create", "merge", "ready", "edit", "close"):
                self.assertNotIn(word, c[1:3])

    def test_the_merged_argument_list_is_fixed(self):
        self.assertEqual(goalpr.merged_argv(GH, REPO, "umwayi/g-0001-t-01"),
                         [GH, "pr", "list", "--repo", REPO, "--state", "merged", "--head", "umwayi/g-0001-t-01", "--json",
                          "number,headRefName,mergeCommit", "--limit", "5"])
        for gh, repo, branch in (("gh", REPO, "umwayi/g-0001-t-01"), (GH, "bad", "umwayi/g-0001-t-01"), (GH, REPO, "main"),
                                 (GH, REPO, "umwayi/g-0001-t-01\n")):
            with self.assertRaises(ValueError):
                goalpr.merged_argv(gh, repo, branch)

    def test_an_answer_for_another_branch_or_of_another_shape_is_unknown(self):
        with mock.patch.object(goalpr.shutil, "which", lambda name: GH):
            for answer in ([{"number": 3, "headRefName": "umwayi/g-0001-t-02"}], {"not": "a list"}, [{"number": "3"}]):
                with mock.patch.object(goalpr, "_gh", lambda argv, a=answer: (0, json.dumps(a).encode())):
                    self.assertIsNone(goalpr.merged_prs(REPO, "umwayi/g-0001-t-01"), answer)
            with mock.patch.object(goalpr, "_gh", lambda argv: (1, b"")):
                self.assertIsNone(goalpr.merged_prs(REPO, "umwayi/g-0001-t-01"))
        with mock.patch.object(goalpr.shutil, "which", lambda name: None):
            self.assertIsNone(goalpr.merged_prs(REPO, "umwayi/g-0001-t-01"))

    def test_an_unreadable_merged_answer_is_ask_me_first_and_publishes_nothing(self):
        goal = self.in_review()
        self.merged[gs.gp.branch_name(goal, "T-01")] = {"not": "a list"}
        self.assertEqual(self.sync(), 3)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")
        self.assertEqual(self.publish_calls, [])
        self.assertIn("could not be read", "\n".join(self.err))


class PublishTests(SyncCase):
    def test_an_open_pull_request_publishes_nothing(self):
        goal = self.in_review()
        self.open_prs = [{"number": 296}]
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(self.publish_calls, [])
        self.assertEqual(self.out, [f"Goal sync waits: pull request #296 is open on {REPO}, and umwayi-os opens one pull request at "
                                    "a time. Nothing was published. Nothing was merged or marked ready."])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")

    def test_an_unreadable_open_list_publishes_nothing_and_asks_first(self):
        self.in_review()
        self.open_prs = {"not": "a list"}
        self.assertEqual(self.sync(), 3)
        self.assertEqual(self.publish_calls, [])

    def test_with_no_open_pull_request_only_the_oldest_in_review_is_published(self):
        first, second = self.in_review(), self.in_review()
        self.assertNotEqual(first, second)
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(self.publish_calls, [(first, "T-01", REPO)])
        self.assertEqual(len(self.out), 1)  # one line for the one action
        self.assertIn(f"Goal sync published goal {first} task T-01, the oldest in review:", self.out[0])
        self.assertIn("Opened draft pull request #7", self.out[0])

    def test_oldest_is_the_first_to_reach_review_in_the_logbook(self):
        first, second = self.in_review(), self.in_review()
        order = gl._review_order(self.ctx())
        self.assertLess(order[(first, "T-01")], order[(second, "T-01")])

    def test_a_task_with_an_opened_draft_is_passed_over(self):
        first, second = self.in_review(), self.in_review()
        self.opened_draft(first, "T-01")
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(self.publish_calls, [(second, "T-01", REPO)])

    def test_a_merge_then_the_next_task_is_published_in_the_same_run(self):
        first, second = self.in_review(), self.in_review()
        self.opened_draft(first, "T-01")
        self.merged_answer(first, "T-01")
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(gs.read_task(self.root, first, "T-01")["state"], "merged")
        self.assertEqual(self.publish_calls, [(second, "T-01", REPO)])
        self.assertEqual(len(self.out), 2)  # one line for the merge, one for the publish

    def test_nothing_in_review_says_so_in_one_line(self):
        self.g_approved()
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(self.publish_calls, [])
        self.assertEqual(len(self.out), 1)
        self.assertIn("no task in review waits to be published", self.out[0])

    def test_a_stopped_goal_is_not_published(self):
        goal = self.in_review()
        gs.stop_goal(self.root, goal, "owner", when=self.when, now=self.clock(), queued_too=True)
        self.assertEqual(self.sync(), 0, self.err)
        self.assertEqual(self.publish_calls, [])

    def test_the_code_of_publish_is_the_code_of_sync(self):
        for code in (2, 3):
            with self.subTest(code=code):
                self.setUp()
                self.in_review()
                self.publish_code = code
                self.assertEqual(self.sync(), code)
                self.assertEqual(len(self.err), 1)


class RefusalTests(SyncCase):
    def test_a_bad_repo_is_64_and_asks_nothing(self):
        for repo in ("bad", "owner/project.git", "owner/a b", "-x/y", None):
            with self.subTest(repo=repo):
                self.assertEqual(self.sync(repo=repo), 64)
        self.assertEqual(self.gh_calls, [])

    def test_no_terminal_is_2_and_asks_nothing(self):
        self.in_review()
        self.terminal = False
        self.assertEqual(self.sync(), 2)
        self.assertIn("needs a terminal", "\n".join(self.err))
        self.assertEqual((self.gh_calls, self.publish_calls), ([], []))

    def test_the_kill_switch_is_3_and_asks_nothing(self):
        self.in_review()
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.sync(), 3)
        self.assertEqual((self.gh_calls, self.publish_calls), ([], []))

    def test_an_origin_that_is_not_the_repo_on_github_is_2(self):
        goal = self.in_review()
        self.merged_answer(goal, "T-01")
        self.assertEqual(self.sync(origin=False), 2)
        self.assertEqual((self.gh_calls, self.publish_calls), ([], []))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "in review")

    def test_the_command_line_knows_sync_and_wrong_use_is_64(self):
        for argv in (["sync"], ["sync", "--repo", "bad"], ["sync", "--repo", "owner/project", "extra"]):
            with self.subTest(argv=argv):
                r = self.umwayi(*argv)
                self.assertEqual(r.returncode, 64, r.stdout + r.stderr)
        r = self.umwayi("sync", "--repo", REPO)  # a child process has no terminal: refused before anything is read
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("needs a terminal", r.stderr)


if __name__ == "__main__":
    unittest.main()
