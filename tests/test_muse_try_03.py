"""Muse try 3 (2026-12-14): three shadow-mode faults seen live after try 2 merged.

Q-0542: a task branch cut before the merge-tool fix runs its own old copy of
tools/merge_main.py. Every task-worktree merge (the tester merge, `goal
publish`, the merge of an open pull request) now runs the copy of the root
that umwayi itself runs from, with the task's worktree as its folder.

Q-0543: a task in review whose publish says the merge of main conflicts went
straight to the owner at every pass. The loop now starts one fix try on the
task's own branch first, once for a task and tip, and asks the owner after.

Q-0541: a pull request body said the tester passed 7 of 4 acceptance checks.
The body now counts each check once, by its latest verdict.
"""

import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.goal.fakeroot import REPO as SOURCE_REPO
from umwayi import goallog, goalloop, goalpr, goalpush, goalrun as gr, goalstate as gs

T1 = "T-01"
REPO = "owner/project"
CHECK = "python3 -m unittest tests.test_mine passes"
PUBLISH_YES = """  - id: publish-yes
    title: goal branches may be published
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_publish
"""

ROOT = os.path.realpath(os.path.join(os.path.dirname(gr.__file__), ".."))


class RootMergeToolTests(unittest.TestCase):
    """Q-0542: the tester merge, `goal publish` and the merge of an open pull
    request all run the root's own copy of the tool with the worktree as cwd."""

    def start(self, starter, worktree):
        seen = []

        def fake_spawn(argv, cwd, environ, **kw):
            seen.append((list(argv), cwd))
            proc = mock.Mock()
            proc.communicate.return_value = (b"", b"")
            proc.returncode = 0
            return proc

        with mock.patch.object(gr, "_spawn", side_effect=fake_spawn):
            self.assertEqual(starter(worktree, {"PYTHONDONTWRITEBYTECODE": "1"}), 0)
        [(argv, cwd)] = seen
        return argv, cwd

    def check_argv(self, argv, worktree):
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(len(argv), 2)  # fixed: no word of a packet, a goal or a helper is in it
        self.assertTrue(os.path.isabs(argv[1]), argv)
        self.assertEqual(os.path.realpath(argv[1]), os.path.join(ROOT, "tools", "merge_main.py"))
        self.assertEqual(worktree, "/tmp/wt")
        with open(argv[1], encoding="utf-8") as f:
            self.assertIn("limits_number_resolution", f.read())  # the fix the old copy lacks

    def test_the_tester_merge_runs_the_roots_copy(self):
        self.check_argv(*self.start(gr._merge_main, "/tmp/wt"))

    def test_the_publish_merge_runs_the_roots_copy(self):
        self.check_argv(*self.start(goalpush._merge_tool, "/tmp/wt"))


class PublishConflictCase(cs.CmdCase):
    """Q-0543: a task in review, no pull request open anywhere, whose branch
    conflicts with main on a changed line, so `goal publish` cannot push it."""

    base = "first\nlast\n"
    ours = "first, changed by the task\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first, changed by main\nlast\n"}
    checks = (CHECK,)

    def write(self, top, name, text):
        path = Path(top) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def setUp(self):
        super().setUp()
        for name in ("tools/__init__.py", "tools/merge_main.py", "tools/generated_files.py"):
            self.write(self.root, name, (SOURCE_REPO / name).read_text(encoding="utf-8"))
        self.write(self.root, "tools/generated_files.json", '{"version": 1, "files": []}\n')
        self.write(self.root, "tests/__init__.py", "")
        self.write(self.root, "tests/test_mine.py", MINE)
        self.write(self.root, "lines.txt", self.base)
        rs.git(self.root, "config", "user.name", "test")
        rs.git(self.root, "config", "user.email", "test@example.invalid")
        rs.git(self.root, "config", "commit.gpgsign", "false")
        rs.git(self.root, "add", "tools", "tests", "lines.txt")
        rs.git(self.root, "commit", "-q", "-m", "the base")
        self.bare = self.root.parent / "remote" / "owner" / "project.git"
        self.bare.mkdir(parents=True)
        rs.git(self.bare, "init", "-q", "--bare", "-b", "main")
        rs.git(self.root, "remote", "add", "origin", str(self.bare))
        rs.git(self.root, "push", "-q", "origin", "main")
        with open(self.root / "rules.yaml", "a", encoding="utf-8") as f:
            f.write(PUBLISH_YES)

        self.goal = self.make_goal()
        scripts = [{"steps": rs.builder_steps(files={"lines.txt": self.ours}), "spend": 10},
                   {"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}]
        self.assertEqual(self.run_task(self.goal, T1, scripts).state, "in review", self.out)
        self.head = gs.read_task(self.root, self.goal, T1)["tip"]
        self.branch = f"umwayi/{self.goal.lower()}-t-01"
        rs.git(self.root, "push", "-q", "origin", self.branch)
        self.main = self.move_main(self.theirs)
        rs.git(self.root, "fetch", "-q", "origin")  # the tester saw main move; the branch is now behind
        del self.out[:], self.err[:]

        self.github = FakeGitHub()
        real_which = shutil.which
        for p in (mock.patch.object(goalpr, "_gh", self.github),
                  mock.patch.object(shutil, "which", lambda n, *a, **k: "/fake/gh" if n == "gh" else real_which(n, *a, **k)),
                  mock.patch.object(goalpush, "origin_repo", lambda root: REPO),
                  mock.patch.object(goalpr, "_origin_on_github", lambda root, repo: True)):
            p.start()
            self.addCleanup(p.stop)

    def make_goal(self):
        plan = {"tasks": [{"goal": "Add one line to the list of lines now.", "context": [], "checks": list(self.checks),
                           "size": 40, "files": ["lines.txt"]}]}
        steps = [{"result": "UMWAYI-PLAN", "body": plan}]
        self.assertEqual(self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": steps, "spend": 5}]), 0,
                         self.err)
        goal = gs.list_goals(self.root)[-1]
        self.assertEqual(self.g_approve(goal), 0, self.err)
        return goal

    def move_main(self, files):
        other = self.root.parent / "other"
        rs.git(self.root.parent, "clone", "-q", str(self.bare), str(other))
        for name, text in files.items():
            self.write(other, name, text)
        rs.git(other, "add", "-A")
        rs.git(other, "-c", "user.name=other", "-c", "user.email=o@example.invalid", "-c", "commit.gpgsign=false",
               "commit", "-q", "-m", "main moves on")
        rs.git(other, "push", "-q", "origin", "main")
        return rs.git(other, "rev-parse", "HEAD")

    def loop(self, passes=1):
        return goalloop.run_loop(self.ctx(), self.goal, 1, passes, lambda s: None)

    def results(self):
        path = gs.events_path(self.root, self.goal, T1)
        data = path.read_bytes() if path.exists() else b""
        return [e["data"]["result"] for e in goallog.read(data)[0] if e["kind"] == goallog.MAIN_MERGE_KIND]

    def text(self):
        return "\n".join(self.out) + "\n" + "\n".join(self.err)


class FakeGitHub:
    """GitHub with no open pull request: `pr list` is empty, anything else is refused."""

    def __call__(self, argv):
        if argv[1:3] == ["pr", "list"]:
            return 0, b"[]"
        raise AssertionError(f"an unexpected gh call: {argv[1:]}")


MINE = """import pathlib, unittest


class T(unittest.TestCase):
    def test_lines(self):
        text = pathlib.Path("lines.txt").read_text()
        self.assertIn("from the task", text)
        self.assertNotIn("<<<<", text)
"""


class PublishConflictFixTryTests(PublishConflictCase):
    def test_one_fix_try_before_the_owner_is_asked_and_none_after(self):
        self.assertEqual(self.head, rs.git(self.root, "rev-parse", self.branch))
        self.loop(passes=1)
        self.assertEqual(self.children.started(), 1, self.text())  # the one fix try ran first
        self.assertEqual(rs.git(self.root, "rev-parse", self.branch), self.head)  # nothing was pushed
        self.assertEqual(self.results(), ["try", "asked"])
        first = self.text()
        self.assertIn("merging origin/main conflicts", first)  # the push asked, as before
        self.assertIn("after its one fix try", first)  # only after the try ran
        self.assertEqual(first.count("after its one fix try"), 1)
        self.loop(passes=3)
        self.assertEqual(self.children.started(), 0, self.text())  # no second try for the same tip
        self.assertEqual(self.results(), ["try", "asked"])
        self.assertEqual(self.text().count("after its one fix try"), 1)  # the line is said once for a tip
        self.assertIn("It waits for you.", self.text())


FOUR_CHECKS = ("First check passes.", "Second check passes.", "Third check passes.", "Fourth check passes.")


def pr_body(verdicts):
    t = {"packet": {"goal": "Do one small documented thing now.", "checks": list(FOUR_CHECKS)},
         "tip": "a" * 40, "spent_uu": 3}
    g = {"builder": "b", "tester": "t", "guide": "g"}
    return goalpr.pr_text("G-0007", "T-01", t, g, tuple(verdicts), 2)[1]


class VerdictCountTests(unittest.TestCase):
    """Q-0541: the pull request body counts each acceptance check once, by its latest verdict."""

    def test_repeated_verdicts_count_once(self):
        body = pr_body([(1, "pass"), (2, "pass"), (1, "pass"), (2, "pass"), (3, "pass"), (4, "pass"),
                        (1, "fail"), (3, "pass")])
        self.assertIn("- The tester's verdicts: 3 of 4 pass.", body)  # checks 2, 3 and 4 pass; 1 fails at last
        self.assertNotIn("6 of 4", body)
        self.assertIn("and passed 3 of them", body)

    def test_the_latest_verdict_wins(self):
        self.assertIn("- The tester's verdicts: 1 of 4 pass.", pr_body([(1, "fail"), (1, "pass")]))
        self.assertIn("- The tester's verdicts: 0 of 4 pass.", pr_body([(1, "pass"), (1, "fail")]))
        self.assertIn("- The tester's verdicts: 0 of 4 pass.", pr_body([]))


if __name__ == "__main__":
    unittest.main()
