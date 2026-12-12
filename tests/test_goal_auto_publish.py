"""Auto publish (owner, 2026-12-08): after `goal run`, every task in review that is not yet published is pushed and opened as a draft
pull request with no command from the owner, only when `origin` is one GitHub repo and the rules say Yes. `origin` is a local bare repo
here, so `origin_repo` is replaced to name it, and the one gh call is replaced: nothing here reaches GitHub."""
import io
import json
import time
import unittest
from unittest import mock

from umwayi import goal as gl, goalpr, goalpush
from tests.test_goalpush import BRANCH, GOAL, REF, REPO, TASK, Base, rules_text


class OriginRepoTests(unittest.TestCase):
    def says(self, out, code=0):
        with mock.patch.object(goalpush, "_git", lambda argv: (code, out.encode())), \
                mock.patch.object(goalpush.gg, "real_root", lambda root: "/x"):
            return goalpush.origin_repo("/x")

    def test_the_github_forms_give_owner_and_name(self):
        for url in ("https://github.com/owner/project", "https://github.com/owner/project.git",
                    "git@github.com:owner/project.git", "ssh://git@github.com/owner/project.git"):
            self.assertEqual(self.says(url + "\n"), "owner/project", url)

    def test_anything_else_gives_none(self):
        for out in ("/srv/git/owner/project.git\n", "https://example.invalid/owner/project.git\n", "",
                    "https://github.com/owner/project\nhttps://github.com/owner/other\n", "https://github.com/owner/a/b\n",
                    "https://github.com/owner/project.git.git\n"):
            self.assertIsNone(self.says(out), repr(out))
        self.assertIsNone(self.says("https://github.com/owner/project\n", code=1))


class AutoPublishTests(Base):
    open_prs = []

    def ctx(self):
        self.out, self.err = io.StringIO(), io.StringIO()
        return gl.make_ctx(self.root, out=lambda line: self.out.write(line + "\n"),
                           err=lambda line: self.err.write(line + "\n"), now=int(time.time()))

    def auto(self, repo=REPO):
        """Run auto publish with the one gh call replaced: it answers with the URL of pull request 7. Returns the gh calls."""
        calls = []

        def gh(argv):
            if "list" in argv:
                return 0, json.dumps(self.open_prs).encode()
            calls.append(argv)
            return 0, f"https://github.com/{REPO}/pull/7\n".encode()

        with mock.patch.object(goalpush, "origin_repo", lambda root: repo), \
                mock.patch.object(goalpr, "_origin_on_github", lambda root, r: True), \
                mock.patch.object(goalpr.shutil, "which", lambda name: "/usr/local/bin/gh"), \
                mock.patch.object(goalpr, "_gh", gh), \
                mock.patch.object(goalpr.gs, "read_goal", lambda root, goal: {}), \
                mock.patch.object(goalpr.gs, "read_task", lambda root, goal, task: {"tip": None, "base": None, "state": "in review"}), \
                mock.patch.object(goalpr, "pr_text", lambda *a, **kw: ("title", "body")):
            gl.auto_publish(self.ctx(), GOAL)
        return [(c[c.index("--head") + 1], c[c.index("--repo") + 1]) for c in calls]

    def test_a_task_in_review_is_pushed_and_opened_with_no_command(self):
        self.in_review()
        self.assertEqual(self.auto(), [(BRANCH, REPO)])
        self.assertEqual(self.refs(), f"{REF} {self.tip}")
        self.assertIn(f"Auto publish: goal {GOAL} task {TASK} is in review", self.out.getvalue())
        self.assertIn("Opened draft pull request #7", self.out.getvalue())

    def test_no_github_origin_publishes_nothing_and_says_nothing(self):
        self.in_review()
        self.assertEqual(self.auto(repo=None), [])
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.out.getvalue(), "")

    def test_no_yes_rule_pushes_nothing_and_says_why(self):
        self.in_review()
        (self.root / "rules.yaml").write_text(rules_text(None), encoding="utf-8")
        self.assertEqual(self.auto(), [])
        self.assertEqual(self.refs(), "")
        self.assertIn("no Yes rule for goal_publish", self.err.getvalue())

    def test_a_task_already_published_is_not_published_again(self):
        self.in_review()
        self.assertEqual(len(self.auto()), 1)
        self.assertEqual(self.auto(), [])

    def test_a_goal_with_no_task_in_review_is_left_alone(self):
        self.assertEqual(self.auto(), [])
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.out.getvalue(), "")



class OnePullRequestAtATimeTests(AutoPublishTests):
    """Owner, 2026-12-08: one pull request at a time, so two branches never race to main and nothing reruns its tests for a conflict."""

    def test_an_open_pull_request_holds_the_publish_and_nothing_is_pushed(self):
        self.open_prs = [{"number": 296}]
        self.in_review()
        self.assertEqual(self.auto(), [])
        self.assertEqual(self.refs(), "")
        self.assertIn("waits: pull request #296 is open", self.err.getvalue())
        self.assertIn("one pull request at a time", self.err.getvalue())

    def test_an_unreadable_list_holds_it_too(self):
        self.open_prs = {"not": "a list"}
        self.in_review()
        self.assertEqual(self.auto(), [])
        self.assertEqual(self.refs(), "")
        self.assertIn("could not be read", self.err.getvalue())

    def test_the_list_question_is_read_only_and_fixed(self):
        self.assertEqual(goalpr.list_argv("/usr/local/bin/gh", REPO),
                         ["/usr/local/bin/gh", "pr", "list", "--repo", REPO, "--state", "open", "--json", "number,headRefName", "--limit", "20"])
        with self.assertRaises(ValueError):
            goalpr.list_argv("gh", REPO)


if __name__ == "__main__":
    unittest.main()
