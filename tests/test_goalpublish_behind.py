"""G-0043 T-02: `umwayi goal publish` runs the repo's merge tool in the task's worktree before the push when the task branch
does not hold origin/main. `origin` is a local bare repo and the merge tool is a double (or a stub file), so nothing here uses
the network. The set up is the one of tests/test_goalpush.py, plus the task's worktree."""
import os
import sys
import unittest
from unittest import mock

from umwayi import goalgit as gg, goalpr, goalpush, goalrun as gr
from tests.test_goalpublish_cmd import Cmd
from tests.test_goalpush import BRANCH, GOAL, REF, TASK

ORIGIN_MAIN = "refs/remotes/origin/main"


class Behind(Cmd):
    def setUp(self):
        super().setUp()
        (self.root / "tools").mkdir()
        # a stub tool; tools/__init__.py makes it a regular package, so `-m tools.merge_main` in the worktree finds it first
        (self.root / "tools" / "__init__.py").write_text("", encoding="utf-8")
        (self.root / "tools" / "merge_main.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
        self.git(self.root, "add", "tools")
        self.git(self.root, "commit", "--quiet", "-m", "the merge tool")
        self.git(self.root, "update-ref", REF, "HEAD")
        self.tip = self.git(self.root, "rev-parse", REF)
        # the worktree root is a sibling of the root inside the same temporary folder, so its cleanup removes it
        os.mkdir(gg.worktree_root_of(gg.real_root(self.root)), 0o700)
        self.worktree = gg.worktree_path(gg.real_root(self.root), GOAL, TASK)
        self.git(self.root, "worktree", "add", "--quiet", self.worktree, BRANCH)
        self.order = []
        self.seen = []
        self.prs = []
        real_git = goalpush._git

        def spy_git(argv, **kw):
            if "push" in argv:
                self.order.append("push")
            return real_git(argv, **kw)
        for patcher in (mock.patch.object(goalpush, "_git", spy_git),
                        mock.patch.object(goalpr, "open_draft", self._open_draft)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _open_draft(self, *args, **kw):
        self.prs.append(args)
        return "local", None

    def origin_ahead(self):
        """origin/main gets a commit the task branch lacks. The root's main and HEAD do not move."""
        sha = self.git(self.root, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "two on main")
        self.git(self.root, "update-ref", ORIGIN_MAIN, sha)
        return sha

    def tool(self, code, merge=False):
        """A merge tool double: records where it ran, may merge origin/main in the worktree, returns `code`."""
        def merge_main(worktree, environ):
            self.order.append("merge")
            self.seen.append((worktree, environ.get("PYTHONDONTWRITEBYTECODE")))
            if merge:
                self.git(worktree, "merge", "--quiet", "--no-ff", "--no-edit", ORIGIN_MAIN)
            return code
        patcher = mock.patch.object(goalpush, "_merge_tool", merge_main)
        patcher.start()
        self.addCleanup(patcher.stop)

    def remote_tip(self):
        out = self.refs()
        return out.split(" ")[1] if out else None

    def entry_words(self):
        return [e.added.split(": ", 1)[1] for e in self.entries()]


class RunsWhenBehindTests(Behind):
    def test_the_merge_tool_runs_in_the_task_worktree_before_the_push(self):
        main = self.origin_ahead()
        self.in_review()
        self.tool(0, merge=True)
        code, out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.order, ["merge", "push"])
        [(where, nobytecode)] = self.seen
        self.assertEqual(os.path.realpath(where), os.path.realpath(self.worktree))
        self.assertEqual(nobytecode, "1")
        merged = self.git(self.root, "rev-parse", REF)
        self.assertNotEqual(merged, self.tip)
        self.assertEqual(self.remote_tip(), merged)  # the pushed tip is the merged one
        self.git(self.root, "merge-base", "--is-ancestor", main, merged)
        self.git(self.root, "merge-base", "--is-ancestor", self.tip, merged)
        self.assertEqual(self.entry_words(), ["merge tool starts", "merge tool ended", "push attempt starts",
                                              "push attempt ended"])
        self.assertEqual(len(self.prs), 1)
        self.assertIn("pushed branch", out)


class NotRunWhenCurrentTests(Behind):
    def test_a_branch_that_holds_origin_main_runs_no_merge_tool(self):
        self.git(self.root, "update-ref", ORIGIN_MAIN, self.tip)
        self.in_review()
        self.tool(2, merge=True)
        code, _out, err = self.publish()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.seen, [])
        self.assertEqual(self.order, ["push"])
        self.assertEqual(self.remote_tip(), self.tip)
        self.assertEqual(self.entry_words(), ["push attempt starts", "push attempt ended"])

    def test_a_branch_ahead_of_origin_main_runs_no_merge_tool(self):
        older = self.git(self.root, "rev-parse", "HEAD~1")
        self.git(self.root, "update-ref", ORIGIN_MAIN, older)
        self.in_review()
        self.tool(2, merge=True)
        self.assertEqual(self.publish()[0], 0)
        self.assertEqual(self.seen, [])
        self.assertEqual(self.remote_tip(), self.tip)

    def test_a_root_without_origin_main_runs_no_merge_tool(self):
        self.in_review()
        self.tool(2, merge=True)
        self.assertEqual(self.publish()[0], 0)
        self.assertEqual(self.seen, [])


class FailedToolTests(Behind):
    def test_an_exit_other_than_0_stops_with_no_push_and_no_pull_request(self):
        for code in (2, 3, 64, 1, None):
            with self.subTest(code=code):
                self.setUp()
                self.origin_ahead()
                self.in_review()
                self.tool(code, merge=True)
                exit_code, out, err = self.publish()
                self.assertEqual(exit_code, 2)
                self.assertIn("(merge_failed)", err)
                self.assertIn("No pull request was opened", err)
                self.assertEqual(self.order, ["merge"])  # no push
                self.assertEqual(self.refs(), "")
                self.assertEqual(self.prs, [])
                self.assertNotIn("pushed branch", out)
                self.assertEqual(self.entry_words(), ["merge tool starts", "merge tool ended"])

    def test_a_tool_that_exits_0_and_leaves_the_branch_behind_pushes_nothing(self):
        self.origin_ahead()
        self.in_review()
        self.tool(0, merge=False)
        code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertIn("(merge_moved)", err)
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.prs, [])

    def test_a_folder_that_is_not_a_worktree_runs_no_tool_and_pushes_nothing(self):
        # a missing worktree is made again (tests/test_goalpush_worktree.py); a folder in its place that git does not know is not
        self.origin_ahead()
        self.in_review()
        self.git(self.root, "worktree", "remove", self.worktree)
        os.mkdir(self.worktree)
        self.tool(0, merge=True)
        code, _out, err = self.publish()
        self.assertEqual(code, 2)
        self.assertIn("(worktree)", err)
        self.assertEqual(self.seen, [])
        self.assertEqual(self.refs(), "")
        self.assertEqual(self.prs, [])


class FixedArgvTests(Behind):
    def test_the_merge_tool_starts_with_the_fixed_argument_list_and_no_shell(self):
        self.origin_ahead()
        self.in_review()
        starts = []

        def fake_spawn(argv, cwd, environ, **kw):
            # Q-0542: the root's own copy runs with the worktree as its folder; the double exits 0 and merges nothing
            starts.append((argv, cwd, environ))
            proc = mock.Mock()
            proc.communicate.return_value = (b"", b"")
            proc.returncode = 0
            return proc
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONSAFEPATH")}
        with mock.patch.object(gr, "_spawn", side_effect=fake_spawn), mock.patch.dict(os.environ, env, clear=True):
            code, _out, err = self.publish()
        [(argv, cwd, environ)] = starts
        self.assertIsInstance(argv, list)
        self.assertEqual(argv, list(gr.MERGE_ARGV))
        self.assertEqual(argv[0], sys.executable)
        self.assertTrue(argv[1].endswith(os.path.join("tools", "merge_main.py")))
        self.assertEqual(os.path.realpath(cwd), os.path.realpath(self.worktree))
        self.assertEqual(environ.get("PYTHONDONTWRITEBYTECODE"), "1")
        # the double exits 0 and merges nothing, so the branch is still behind and nothing is pushed
        self.assertEqual(code, 2, err)
        self.assertIn("(merge_moved)", err)
        self.assertEqual(self.refs(), "")

    def test_the_hook_is_goalrun_merge_main(self):
        calls = []
        with mock.patch.object(gr, "_merge_main", lambda w, e: calls.append((w, e)) or 7):
            self.assertEqual(goalpush._merge_tool("/x", {"A": "1"}), 7)
        self.assertEqual(calls, [("/x", {"A": "1"})])


if __name__ == "__main__":
    unittest.main()
