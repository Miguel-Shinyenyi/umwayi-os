"""G-0081: a goal loop pass merges main into its one open published pull request when GitHub says it is CONFLICTING.

GitHub is faked at `goalpr._gh`. Git is real, `origin` is a local bare repo, the supervisor is real with fake helpers, the
merge tool is the repo's own tools/merge_main.py and the task's check is a real unittest module. Nothing uses the network.
The local `origin/main` is stale in every test: main moves on in a second clone after the task was published.
"""

import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from tests.goal.fakeroot import REPO as SOURCE_REPO
from umwayi import goalconflict, goalgit as gg, goalloop, goalpr, goalpush, goalrun as gr, goalstate as gs, kill
from umwayi import logbook, taskqueue

T1 = "T-01"
REPO = "owner/project"
PR = 7
CHECK = "python3 -m unittest tests.test_mine passes"
PUBLISH_YES = """  - id: publish-yes
    title: goal branches may be published
    text: Allowed.
    verdict: yes
    matchers:
      type: goal_publish
"""
MINE = """import pathlib, unittest


class T(unittest.TestCase):
    def test_lines(self):
        text = pathlib.Path("lines.txt").read_text()
        self.assertIn("from the task", text)
        self.assertNotIn("<<<<", text)
        self.assertFalse(pathlib.Path("breaks.txt").exists())
"""


class FakeGitHub:
    def __init__(self, bare, branch):
        self.bare, self.branch = bare, branch
        self.mergeable = "CONFLICTING"
        self.runs = []  # (status, conclusion)
        self.broken = set()

    def head(self):
        return rs.git(self.bare, "rev-parse", "refs/heads/" + self.branch)

    def __call__(self, argv):
        words = argv[1:]
        what = ("list" if words[:2] == ["pr", "list"] else "view" if words[:2] == ["pr", "view"] else
                "runs" if words[:2] == ["run", "list"] else None)
        if what is None:
            raise AssertionError(f"an unexpected gh call: {words}")
        if what in self.broken:
            return 1, b""
        if what == "list":
            return 0, json.dumps([{"number": PR}]).encode()
        if what == "view":
            answer = {"state": "OPEN", "headRefName": self.branch, "headRefOid": self.head(), "mergeable": self.mergeable}
            return 0, json.dumps(answer).encode()
        return 0, json.dumps([{"status": s, "conclusion": c, "databaseId": 100 + i, "attempt": 1, "headSha": self.head(),
                               "workflowName": f"w{i}"} for i, (s, c) in enumerate(self.runs)]).encode()


class Case(cs.CmdCase):
    base = "first\nlast\n"
    ours = "first\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first\nfrom main\nlast\n"}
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
        self.reviewed = gs.read_task(self.root, self.goal, T1)["tip"]
        self.branch = f"umwayi/{self.goal.lower()}-t-01"
        self.tree = gg.worktree_path(gg.real_root(self.root), self.goal, T1)
        gg.make_fix(self.root, self.branch)  # publish adds the pull request number commit above the reviewed tip
        rs.git(self.tree, "commit", "-q", "--allow-empty", "-m", "the pull request number")
        rs.git(self.root, "worktree", "remove", self.tree)
        rs.git(self.root, "push", "-q", "origin", self.branch)
        self.head = rs.git(self.root, "rev-parse", self.branch)
        logbook.append(self.root, logbook.Entry(
            self.when, goalpr.SOURCE, f"Goal {self.goal} task {T1}: draft pull request attempt ended",
            f"Pull requests asked for: 1. Opened as a draft: 1, number {PR}.", "Nothing was merged."))
        self.main = self.move_main(self.theirs)
        self.stale = rs.git(self.root, "rev-parse", "refs/remotes/origin/main")
        self.assertNotEqual(self.stale, self.main)

        self.github = FakeGitHub(self.bare, self.branch)
        self.order = []
        real_which, real_tool, real_check, real_git = shutil.which, goalpush._merge_tool, goalconflict._run_check, goalpush._git

        def tool(*a):
            self.order.append("tool")
            return real_tool(*a)

        def check(*a):
            code = real_check(*a)
            self.order.append("check passed" if code == 0 else "check failed")
            return code

        def git(argv, **kw):
            if "push" in argv:
                self.order.append("push")
            return real_git(argv, **kw)

        for p in (mock.patch.object(goalpr, "_gh", self.github),
                  mock.patch.object(shutil, "which", lambda n, *a, **k: "/fake/gh" if n == "gh" else real_which(n, *a, **k)),
                  mock.patch.object(goalpush, "origin_repo", lambda root: REPO),
                  mock.patch.object(goalpush, "_merge_tool", tool),
                  mock.patch.object(goalconflict, "_run_check", check),
                  mock.patch.object(goalpush, "_git", git)):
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

    # ---- running

    def loop(self, passes=1, helpers=0):
        code = goalloop.run_loop(self.ctx(), self.goal, 1, passes, lambda s: None)
        self.assertEqual(self.children.started(), helpers)
        return code

    def rows(self):
        if not (self.root / "queue.md").exists():
            return []
        return [r for r in taskqueue.list_rows(self.root) if "conflicts with main" in r.title]

    def entry_words(self):
        words = [e.added.split(": ", 1)[1] for e in logbook.read_checked(self.root) if e.source == goalpush.SOURCE]
        return [w for w in words if not w.startswith("draft pull request")]  # the entry of the set up

    def assert_unmoved(self):
        self.assertNotIn("push", self.order)
        self.assertEqual(self.github.head(), self.head)
        self.assertEqual(rs.git(self.root, "rev-parse", self.branch), self.head)

    def assert_nothing_done(self):
        self.assert_unmoved()
        self.assertEqual(self.order, [])
        self.assertEqual(self.entry_words(), [])
        self.assertEqual(self.rows(), [])
        self.assertEqual(rs.git(self.root, "rev-parse", "refs/remotes/origin/main"), self.stale)

    def assert_merged_and_pushed(self):
        new = self.github.head()
        self.assertNotEqual(new, self.head, self.out + self.err)
        self.assertEqual(rs.git(self.root, "rev-parse", self.branch), new)
        self.assertEqual(rs.git(self.root, "rev-parse", f"{new}^1", f"{new}^2").split(), [self.head, self.main])
        self.assertEqual(self.rows(), [])
        return new


class AddedLinesTests(Case):
    def test_main_is_merged_both_sides_are_kept_and_the_branch_is_pushed_once(self):
        self.assertNotEqual(self.head, self.reviewed)  # the number commit is above the reviewed tip
        self.assertEqual(self.loop(passes=3), 0, self.err)
        new = self.assert_merged_and_pushed()
        self.assertEqual(rs.git(self.bare, "show", f"{new}:lines.txt"), "first\nfrom the task\nfrom main\nlast")
        self.assertEqual(self.order, ["tool", "check passed", "push"])  # also: GitHub still says CONFLICTING in passes 2, 3
        self.assertEqual(self.entry_words(), ["merge tool starts", "merge tool ended", "conflict resolution starts",
                                              "conflict resolution ended", "push attempt starts", "push attempt ended"])


class NoConflictLeftTests(Case):
    theirs = {"other.txt": "from main\n"}

    def test_the_tool_and_the_task_check_run_before_the_push(self):
        self.assertEqual(self.loop(), 0, self.err)
        new = self.assert_merged_and_pushed()
        self.assertEqual(rs.git(self.bare, "show", f"{new}:other.txt"), "from main")
        self.assertEqual(self.order, ["tool", "check passed", "push"])
        self.assertEqual(self.entry_words(), ["merge tool starts", "merge tool ended", "task check starts",
                                              "task check ended", "push attempt starts", "push attempt ended"])


class CheckFailsAfterCleanMergeTests(Case):
    theirs = {"breaks.txt": "main breaks the task's check\n"}

    def test_nothing_is_pushed_and_the_owner_is_asked_once(self):
        self.loop(passes=3)
        self.assertEqual(self.order, ["tool", "check failed"])
        self.assertEqual(self.github.head(), self.head)
        self.assertEqual(len(self.rows()), 1)


class ChangedLineTests(Case):
    ours = "first, changed by the task\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first, changed by main\nlast\n"}

    def test_one_owner_ask_over_repeated_passes_and_restarts_and_the_branch_does_not_move(self):
        self.loop(passes=3, helpers=1)  # G-0127: one fix try first; this helper resolves nothing
        self.loop(passes=2)
        self.assert_unmoved()
        self.assertEqual(self.order, ["tool"])
        self.assertEqual([(r.kind, r.status) for r in self.rows()], [("decision", "open")])
        self.assertEqual(rs.git(self.tree, "status", "--porcelain", "--untracked-files=all"), "")

    def test_an_answered_ask_is_not_written_again_for_the_same_head(self):
        self.loop(helpers=1)
        taskqueue.answer(self.root, self.rows()[0].id, "I will do it.", self.when, revisit_if="none")
        self.loop(passes=2)
        self.assertEqual(len(self.rows()), 1)


class DeletedLineTests(Case):
    base = "first\nold\nlast\n"
    ours = "first\nfrom the task\nlast\n"
    theirs = {"lines.txt": "first\nold\nfrom main\nlast\n"}

    def test_a_deleted_line_asks_and_pushes_nothing(self):
        self.loop(passes=3, helpers=1)
        self.assert_unmoved()
        self.assertEqual(len(self.rows()), 1)


class NoUnittestCheckTests(Case):
    checks = ("A test shows that both lines are kept.",)

    def test_a_task_with_no_unittest_check_asks_before_any_merge(self):
        self.loop(passes=2)
        self.assert_unmoved()
        self.assertEqual(self.order, [])
        self.assertEqual(len(self.rows()), 1)


class GateTests(Case):
    def step(self):
        goalloop._conflict(self.ctx(), goalloop._State())

    def test_the_kill_switch_means_no_merge_no_push_and_no_ask(self):
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.loop(passes=2), 3)
        self.step()
        self.assert_nothing_done()

    def test_the_kill_switch_turned_on_by_the_merge_tool_step_pushes_and_asks_nothing(self):
        def check(argv, worktree):
            kill.turn_on(self.root, self.when)
            return 0
        with mock.patch.object(goalconflict, "_run_check", check):
            self.step()
        self.assert_unmoved()
        self.assertEqual(self.rows(), [])

    def test_no_yes_rule_for_goal_publish_means_no_merge_no_push_and_no_ask(self):
        path = self.root / "rules.yaml"
        path.write_text(path.read_text(encoding="utf-8").replace(PUBLISH_YES, ""), encoding="utf-8")
        self.loop(passes=3)
        self.assert_nothing_done()

    def test_a_try_that_published_nothing_says_one_line_over_later_passes(self):
        with mock.patch.object(goalpush, "merge_open", return_value="fetch") as merge:
            self.loop(passes=3)
        self.assertEqual(merge.call_count, 1)
        self.assertEqual(len([s for s in self.out + self.err if "Main merge" in str(s)]), 1, self.out)

    def test_a_mergeable_or_unknown_state_does_nothing(self):
        for state in ("MERGEABLE", "UNKNOWN", "", None):
            with self.subTest(state=state):
                self.github.mergeable = state
                self.loop()
                self.assert_nothing_done()

    def test_an_unreadable_answer_does_nothing(self):
        for what in ("list", "view", "runs"):
            with self.subTest(what=what):
                self.github.broken = {what}
                self.loop()
                self.assert_nothing_done()

    def test_a_ci_run_that_is_going_does_nothing(self):
        for status in ("in_progress", "queued"):
            with self.subTest(status=status):
                self.github.runs = [(status, "")]
                self.loop()
                self.assert_nothing_done()

    def test_a_goal_run_that_is_going_does_nothing(self):
        with gr.run_lock(self.root):
            self.step()
        self.assert_nothing_done()


if __name__ == "__main__":
    unittest.main()
