"""G-0034: after the builder and the scope check, the supervisor runs `python -m tools.merge_main` in the task's worktree when
tools/merge_main.py is there, and the tester sees the merged tip. An exit other than 0 stops the task and nothing is published.
A root without the tool runs no new command."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.goal import runsupport as rs
from tests.goal.test_goalrun import StartCase
from umwayi import goalrun as gr
from umwayi import goalstate as gs


class MergeToolCase(StartCase):
    def add_tool(self):
        """The root's main holds tools/merge_main.py, so the task's worktree (made at main) holds it too."""
        (self.root / "tools").mkdir(exist_ok=True)
        (self.root / "tools" / "merge_main.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
        rs.git(self.root, "add", "tools/merge_main.py")
        rs.git(self.root, "commit", "-q", "-m", "the merge tool")

    def fake(self, code, commit=False):
        """A merge tool double: records the worktree and how many children had started, may commit, returns `code`."""
        self.seen = []

        def merge_main(worktree, environ):
            self.seen.append((worktree, self.children.started(), environ.get("PYTHONDONTWRITEBYTECODE")))
            if commit:
                rs.git(worktree, "commit", "-q", "--allow-empty", "-m", "merge origin/main")
            return code
        return merge_main

    def builder_tip(self):
        return rs.git(self.root, "rev-parse", "umwayi/g-0001-t-01")

    def in_review_entries(self):
        return [e for e in self.entries() if "running to in review" in e.added]


class MergeToolRunsTests(MergeToolCase):
    def test_a_tool_that_exits_0_moves_the_reviewed_tip_to_its_commit(self):
        self.add_tool()
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=self.fake(0, commit=True))
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"), out)
        [(worktree, _started, _b)] = self.seen
        branch = "umwayi/g-0001-t-01"  # G-0061 T-02: the worktree is removed at review, so ask the branch
        merged = rs.git(self.root, "rev-parse", branch)
        self.assertEqual(rs.git(self.root, "log", "-1", "--format=%s", branch), "merge origin/main")
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["tip"], merged)
        [entry] = self.in_review_entries()
        self.assertIn(f"tip {merged}", entry.added)
        self.assertEqual(self.builder_tip(), merged)  # the branch the owner reviews is at the merge tool's commit

    def test_the_tool_runs_after_the_builder_and_the_scope_check_and_before_the_tester(self):
        self.add_tool()
        goal = self.approved(1)
        order = []
        real_scope = gr._Run.scope_check

        def scope(run):
            real_scope(run)
            order.append("scope")
        fake = self.fake(0, commit=True)

        def merge_main(worktree, environ):
            order.append("merge")
            return fake(worktree, environ)
        from unittest import mock
        with mock.patch.object(gr._Run, "scope_check", scope):
            out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=merge_main)
        self.assertEqual(out.exit, 0, out)
        self.assertEqual(order, ["scope", "merge"])
        [(worktree, started, nobytecode)] = self.seen
        self.assertEqual(started, 1)  # only the builder had started when the tool ran
        self.assertEqual(self.children.started(), 3)  # the tester and the check came after it
        self.assertEqual(os.path.realpath(worktree), os.path.realpath(self.port.worktree_path(self.root, goal, "T-01")))
        self.assertEqual(nobytecode, "1")

    def test_the_tester_is_told_the_merged_tip(self):
        self.add_tool()
        goal = self.approved(1)
        prompts = []
        real = gr.tester_prompt

        def spy(packet, branch, tip, nonce, **kw):
            prompts.append(tip)
            return real(packet, branch, tip, nonce, **kw)
        from unittest import mock
        with mock.patch.object(gr, "tester_prompt", spy):
            out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=self.fake(0, commit=True))
        self.assertEqual(out.exit, 0, out)
        self.assertEqual(prompts, [self.builder_tip()])

    def test_a_tool_that_exits_0_and_makes_no_commit_leaves_the_tip_as_it_was(self):
        self.add_tool()
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=self.fake(0))
        self.assertEqual(out.exit, 0, out)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["tip"], self.builder_tip())


class MergeToolFailsTests(MergeToolCase):
    def test_an_exit_other_than_0_stops_the_task_with_a_fixed_reason_and_nothing_is_published(self):
        for code in (2, 3, 64, 1, None):
            with self.subTest(code=code):
                self.setUp()
                self.add_tool()
                goal = self.approved(1)
                out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=self.fake(code))
                self.assertEqual((out.exit, out.state, out.reason, out.word), (3, "needs owner", "stale", "main_behind_origin"))
                self.assertEqual(self.task_state(goal), ("needs owner", "stale"))
                self.assertEqual(self.children.started(), 1)  # no tester, no check
                self.assertEqual(self.in_review_entries(), [])
                rows = [r for r in self.rows() if "T-01" in r.title or "T-01" in r.recommendation]
                self.assertEqual(len(rows), 1)
                self.assertIn("tools.merge_main", rows[0].recommendation)

    def test_a_failed_scope_check_never_runs_the_tool(self):
        self.add_tool()
        goal = self.approved(1)
        scripts = [{"steps": rs.builder_steps(files={"umwayi/other.py": "x\n"}), "spend": 3}]
        out = self.run_task(goal, "T-01", scripts, merge_main=self.fake(0, commit=True))
        self.assertEqual((out.state, out.reason), ("failed", "scope"))
        self.assertEqual(self.seen, [])


class NoMergeToolTests(MergeToolCase):
    def test_a_root_without_the_tool_runs_no_new_command_and_goes_on_as_before(self):
        goal = self.approved(1)
        out = self.run_task(goal, "T-01", self.good_scripts(), merge_main=self.fake(2, commit=True))
        self.assertEqual((out.exit, out.state, out.reason), (0, "in review", "checked"), out)
        self.assertEqual(self.seen, [])
        self.assertEqual(self.children.started(), 3)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["tip"], self.builder_tip())
        self.assertEqual(rs.git(self.root, "log", "-1", "--format=%s", "umwayi/g-0001-t-01"), "work")

    def test_a_link_or_a_folder_named_like_the_tool_is_not_the_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "tools").mkdir()
            self.assertFalse(gr.has_merge_tool(tmp))
            (Path(tmp) / "elsewhere.py").write_text("x\n")
            (Path(tmp) / "tools" / "merge_main.py").symlink_to(Path(tmp) / "elsewhere.py")
            self.assertFalse(gr.has_merge_tool(tmp))
            (Path(tmp) / "tools" / "merge_main.py").unlink()
            (Path(tmp) / "tools" / "merge_main.py").mkdir()
            self.assertFalse(gr.has_merge_tool(tmp))
        self.assertFalse(gr.has_merge_tool(None))


class DefaultRunnerTests(unittest.TestCase):
    """The default `Env.merge_main`: the fixed argument list, started through `_spawn` in the worktree, its exit code returned."""

    def test_the_argument_list_is_fixed_and_the_env_uses_it_by_default(self):
        # Q-0542: the root's own copy runs, not the worktree's; the worktree is only the folder it works in
        self.assertEqual(gr.MERGE_ARGV[0], sys.executable)
        self.assertTrue(os.path.isabs(gr.MERGE_ARGV[1]))
        self.assertEqual(os.path.realpath(gr.MERGE_ARGV[1]),
                         os.path.realpath(os.path.join(os.path.dirname(gr.__file__), "..", "tools", "merge_main.py")))
        self.assertIs(gr.Env(root=tempfile.gettempdir()).merge_main, gr._merge_main)

    def test_the_roots_own_tool_runs_not_the_worktrees_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "tools").mkdir()
            (Path(tmp) / "tools" / "__init__.py").write_text("")
            (Path(tmp) / "tools" / "merge_main.py").write_text(
                "import os\nopen('ran-here', 'w').write(os.getcwd())\nraise SystemExit(42)\n")
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            self.assertNotEqual(gr._merge_main(tmp, env), 42)  # the worktree stub never runs
            self.assertFalse((Path(tmp) / "ran-here").exists())

    def test_a_tool_that_cannot_start_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(gr._merge_main(os.path.join(tmp, "no-such-folder"), dict(os.environ)))


if __name__ == "__main__":
    unittest.main()
