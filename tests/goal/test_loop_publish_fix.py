"""G-0090: a goal loop pass publishes a passed fix try to its open pull request with `goal publish`, once per tip.

GitHub is faked at `goalpr._gh`. Git is real, `origin` is a local bare repo, the supervisor is real with fake helpers and
the merge tool is the repo's own tools/merge_main.py. Nothing uses the network. A task is run to review, pushed and
recorded as published, then one fix try passes, as after a failed CI run.
"""

import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.goal.fakeroot import REPO as SOURCE_REPO
from umwayi import goalci, goalloop, goalpr, goalpush, goalrun as gr, goalstate as gs, kill, logbook

T1 = "T-01"
REPO = "owner/project"
PR = 7
PUBLISH_YES = """  - id: publish-yes
    title: goal branches may be published
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_publish
"""


class FakeGitHub:
    """Answers reads only. Any other gh call (create, merge, ready, reopen) is kept in `writes` and refused."""

    def __init__(self, bare, branch):
        self.bare, self.branch = bare, branch
        self.stale_head = None
        self.on_view = None
        self.writes = []

    def head(self):
        return rs.git(self.bare, "rev-parse", "refs/heads/" + self.branch)

    def __call__(self, argv):
        words = argv[1:]
        if words[:2] == ["pr", "list"]:
            return 0, json.dumps([{"number": PR}]).encode()
        if words[:2] == ["pr", "view"]:
            if self.on_view:
                self.on_view()
            return 0, json.dumps({"state": "OPEN", "headRefName": self.branch, "mergeable": "MERGEABLE",
                                  "headRefOid": self.stale_head or self.head()}).encode()
        if words[:2] == ["run", "list"]:
            return 0, b"[]"
        self.writes.append(words)
        return 1, b""


class Case(cs.CmdCase):
    def write(self, top, name, text):
        path = Path(top) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def setUp(self):
        super().setUp()
        for name in ("tools/__init__.py", "tools/merge_main.py", "tools/generated_files.py"):
            self.write(self.root, name, (SOURCE_REPO / name).read_text(encoding="utf-8"))
        self.write(self.root, "tools/generated_files.json", '{"version": 1, "files": []}\n')
        rs.git(self.root, "config", "user.name", "test")
        rs.git(self.root, "config", "user.email", "test@example.invalid")
        rs.git(self.root, "config", "commit.gpgsign", "false")
        rs.git(self.root, "add", "tools")
        rs.git(self.root, "commit", "-q", "-m", "the base")
        self.bare = self.root.parent / "remote" / "owner" / "project.git"
        self.bare.mkdir(parents=True)
        rs.git(self.bare, "init", "-q", "--bare", "-b", "main")
        rs.git(self.root, "remote", "add", "origin", str(self.bare))
        rs.git(self.root, "push", "-q", "origin", "main")
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(PUBLISH_YES)

        self.goal = self.approved(n=1)
        self.assertEqual(self.run_task(self.goal, T1, self.good_scripts()).state, "in review", self.out)
        self.branch = f"umwayi/{self.goal.lower()}-t-01"
        rs.git(self.root, "push", "-q", "origin", self.branch)
        self.old = rs.git(self.root, "rev-parse", self.branch)
        logbook.append(self.root, logbook.Entry(
            self.when, goalpr.SOURCE, f"Goal {self.goal} task {T1}: draft pull request attempt ended",
            f"Pull requests asked for: 1. Opened as a draft: 1, number {PR}.", "Nothing was merged."))

        self.github = FakeGitHub(self.bare, self.branch)
        self.pushes = []
        self.push_fails = False
        real_which, real_git = shutil.which, goalpush._git

        def git(argv, **kw):
            if "push" in argv:
                self.pushes.append(argv[-1])
                if self.push_fails:
                    return 1, b""
            return real_git(argv, **kw)

        for p in (mock.patch.object(goalpr, "_gh", self.github),
                  mock.patch.object(shutil, "which", lambda n, *a, **k: "/fake/gh" if n == "gh" else real_which(n, *a, **k)),
                  mock.patch.object(goalpush, "origin_repo", lambda root: REPO),
                  mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: True),
                  mock.patch.object(goalpush, "_git", git)):
            p.start()
            self.addCleanup(p.stop)
        self.new = self.pass_a_fix_try()

    def pass_a_fix_try(self):
        scripts = [{"steps": rs.builder_steps(files={"umwayi/piece1.py": "x = 2\n"}), "spend": 1},
                   {"steps": rs.tester_steps(("pass",)), "spend": 1}, {"steps": rs.check_steps(), "spend": 1}]
        env = self.ctx(scripts).env()
        with gr.run_lock(self.root):
            outcome = gr.run_fix_try(env, self.goal, T1, ci_head=self.old)
        self.assertEqual(outcome.state, "in review", self.out)
        tip = rs.git(self.root, "rev-parse", self.branch)
        self.assertNotEqual(tip, self.old)
        self.assertEqual(self.github.head(), self.old)
        del self.out[:], self.err[:]
        return tip

    def loop(self, passes=1):
        code = goalloop.run_loop(self.ctx(), self.goal, 1, passes, lambda s: None)
        self.assertEqual(self.children.started(), 0)
        return code

    def said(self):
        return "\n".join(self.out + self.err)

    def assert_nothing_pushed(self):
        self.assertEqual(self.pushes, [])
        self.assertEqual(self.github.head(), self.old)


class PublishTests(Case):
    def test_a_loop_pass_fast_forwards_the_branch_of_the_pull_request_to_the_new_tip(self):
        self.assertEqual(self.loop(), 0, self.err)
        self.assertEqual(self.github.head(), self.new, self.said())
        self.assertEqual(self.pushes, [f"{self.new}:refs/heads/{self.branch}"])
        rs.git(self.bare, "merge-base", "--is-ancestor", self.old, self.new)  # fails the test when not a fast-forward

    def test_the_pass_that_publishes_goes_on_to_look_for_the_next_task(self):
        self.assertEqual(self.loop(), 0, self.err)
        self.assertEqual(self.github.head(), self.new, self.said())
        self.assertIn("no task can start now", self.said())

    def test_the_publish_opens_merges_and_readies_no_pull_request(self):
        main = rs.git(self.bare, "rev-parse", "main")
        self.loop(passes=3)
        self.assertEqual(self.github.head(), self.new, self.said())
        self.assertEqual(self.github.writes, [])
        self.assertEqual(rs.git(self.bare, "rev-parse", "main"), main)
        added = [e.added for e in logbook.read_checked(self.root)]
        self.assertEqual(len([a for a in added if a.endswith("draft pull request attempt ended")]), 1)  # the set up's
        self.assertFalse([a for a in added if "reopen" in a])

    def test_without_its_own_open_pull_request_the_loop_publish_pushes_and_opens_nothing(self):
        with mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: False):
            self.loop(passes=2)
        self.assert_nothing_pushed()
        self.assertEqual(self.github.writes, [])

    def test_a_branch_that_lacks_origin_main_gets_main_merged_before_the_push(self):
        other = self.root.parent / "other"
        rs.git(self.root.parent, "clone", "-q", str(self.bare), str(other))
        self.write(other, "other.txt", "from main\n")
        rs.git(other, "add", "other.txt")
        rs.git(other, "-c", "user.name=other", "-c", "user.email=o@example.invalid", "-c", "commit.gpgsign=false",
               "commit", "-q", "-m", "main moves on")
        rs.git(other, "push", "-q", "origin", "main")
        main = rs.git(other, "rev-parse", "HEAD")
        rs.git(self.root, "fetch", "-q", "origin")
        self.loop(passes=3)
        head = self.github.head()
        self.assertEqual(rs.git(self.bare, "rev-parse", f"{head}^1", f"{head}^2").split(), [self.new, main], self.said())
        self.assertEqual(self.pushes, [f"{head}:refs/heads/{self.branch}"])


class OnceTests(Case):
    def test_a_tip_is_published_once_over_later_passes_and_a_restarted_loop(self):
        self.loop(passes=3)
        self.loop(passes=2)
        self.assertEqual(len(self.pushes), 1)
        self.github.stale_head = self.old  # even if GitHub still shows the old head
        self.loop(passes=2)
        self.assertEqual(len(self.pushes), 1)

    def test_a_push_that_failed_is_not_tried_again_for_the_same_tip(self):
        self.push_fails = True
        self.loop(passes=3)
        self.loop(passes=2)
        self.assertEqual(len(self.pushes), 1)
        self.assertIn("does not try this tip again", self.said())


class GateTests(Case):
    def test_with_the_kill_switch_on_nothing_is_pushed_and_a_line_says_why(self):
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop(passes=2), 3)
        self.assert_nothing_pushed()
        self.assertIn("kill switch", self.said().lower())

    def test_a_kill_switch_turned_on_during_the_pass_pushes_nothing_and_a_line_says_why(self):
        self.github.on_view = lambda: kill.turn_on(self.root, self.when)
        said = []
        self.assertFalse(goalci.step(self.ctx(), said.append, set()))
        self.assert_nothing_pushed()
        self.assertIn("kill switch is on", "\n".join(said))

    def test_with_no_yes_rule_for_goal_publish_nothing_is_pushed_and_a_line_says_why(self):
        path = self.root / "rules.yaml"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(PUBLISH_YES, ""), encoding="utf-8")
        self.loop(passes=3)
        self.assert_nothing_pushed()
        self.assertIn("goal_publish rule did not say Yes", self.said())
        path.write_text(text, encoding="utf-8")
        self.loop()  # a refused tip is not marked: a restarted loop asks the rule again
        self.assertEqual(self.github.head(), self.new, self.said())
        self.assertEqual(gs.read_task(self.root, self.goal, T1)["state"], "in review")


if __name__ == "__main__":
    unittest.main()
