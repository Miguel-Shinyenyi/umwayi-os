"""G-0689a (e2e34 items R2-28, R2-23, R2-26 built in full). Real git in temporary folders, a real bare remote, fake helpers.

R2-28 a conflict of main is resolved by a fresh builder on the task's own branch BEFORE the tester, so the tester runs on the merged tip.
R2-23 a plan that lists a file another open goal changes goes back to the planner once, naming the file.
R2-26 a task builds on the current origin/main, not on an older local main."""
import os
import subprocess
import tempfile
import dataclasses
import types
import unittest
from pathlib import Path
from unittest import mock

from umwayi import goalfiles, goalgit as gg, goalrun as gr, goalsync

@dataclasses.dataclass(frozen=True)
class Res:
    spent_uu: int = 0


CONFLICT = (b"refused umwayi/gapfeed.py: conflict\n"
            b"Ask me first: these paths conflict and a command cannot judge them. The merge was aborted and nothing was changed.\n")


def git(path, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args], cwd=path,
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


class Conflict(unittest.TestCase):
    """A root with a real origin, main equal to origin/main, and a task worktree whose branch conflicts with main in umwayi/gapfeed.py."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.bare, self.root = os.path.join(base, "origin.git"), os.path.join(base, "root")
        git(base, "init", "-q", "--bare", "-b", "main", self.bare)
        git(base, "init", "-q", "-b", "main", self.root)
        git(self.root, "remote", "add", "origin", self.bare)
        os.mkdir(os.path.join(self.root, "umwayi"))
        self.write(self.root, "umwayi/gapfeed.py", "line one\nline two\nline three\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "fetch", "-q", "origin")
        wt_root = gg.worktree_root_of(self.root)
        os.mkdir(wt_root, 0o700)
        self.tree = gg.worktree_path(self.root, "G-0001", "T-01")
        self.branch = "umwayi/g-0001-t-01"
        git(self.root, "worktree", "add", "-q", "-b", self.branch, self.tree, "main")
        self.write(self.tree, "umwayi/gapfeed.py", "line one\nTASK two\nline three\n")
        git(self.tree, "commit", "-q", "-am", "task")
        self.own_tip = git(self.tree, "rev-parse", "HEAD")
        self.write(self.root, "umwayi/gapfeed.py", "line one\nMAIN two\nline three\n")
        git(self.root, "commit", "-q", "-am", "main moves")
        git(self.root, "push", "-q", "origin", "main")
        git(self.root, "fetch", "-q", "origin")

    def write(self, folder, rel, text):
        Path(folder, rel).write_text(text, encoding="utf-8")

    def run_obj(self, builder):
        run = object.__new__(gr._Run)
        run.root, run.worktree, run.goal, run.task, run.branch = self.root, self.tree, "G-0001", "T-01", self.branch
        run.own, run.tip, run.said = (), self.own_tip, []
        run.packet = types.SimpleNamespace(files=("umwayi/gapfeed.py",))
        run.say = run.said.append
        run.env = types.SimpleNamespace(merge_main=self.tool, child_environ=lambda: {})
        run.clear_noise_for_retry = lambda: False
        run.merge_retry_ok = lambda: False
        run.conflict_builder = builder
        return run

    def tool(self, worktree, environ):
        gr._TOOL_OUT[0] = CONFLICT  # the tool aborted its merge: the tree is as the builder left it
        return 3

    def merge(self, builder, shadow=True):
        run = self.run_obj(builder)
        patches = [mock.patch.object(gr, "has_merge_tool", return_value=True), mock.patch.object(gr, "_tool_on", return_value=True),
                   mock.patch.object(gr, "_shadow_root", return_value=shadow)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(gr.clear_tool_output)
        return run

    def resolve(self, remaining, checks):
        self.write(self.tree, "umwayi/gapfeed.py", "line one\nMAIN and TASK two\nline three\n")
        self.asked = list(remaining)


class ConflictBeforeTesterTests(Conflict):
    def test_r2_28_a_real_conflict_is_resolved_and_the_tester_sees_the_merged_tip(self):
        run = self.merge(lambda remaining, checks: self.resolve(remaining, checks))
        run.merge_main()
        self.assertEqual(self.asked, ["umwayi/gapfeed.py"], "the fresh builder got the conflict file")
        self.assertNotEqual(run.tip, self.own_tip, "the tester does not get the task's own tip")
        self.assertEqual(run.tip, git(self.tree, "rev-parse", "HEAD"))
        self.assertEqual(git(self.tree, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:], [self.own_tip, git(self.root, "rev-parse", "origin/main")])
        text = Path(self.tree, "umwayi/gapfeed.py").read_text(encoding="utf-8")
        self.assertIn("MAIN and TASK two", text)
        self.assertNotIn("<<<<<<<", text)
        self.assertEqual(git(self.tree, "status", "--porcelain"), "", "the tree is clean: the tester starts at once")
        self.assertTrue([s for s in run.said if "resolved and committed" in s and run.tip[:12] in s])
        self.assertFalse([s for s in run.said if "waits for you" in s])

    def test_r2_28_a_builder_that_leaves_the_markers_undoes_the_merge_and_the_old_way_goes_on(self):
        run = self.merge(lambda remaining, checks: None)  # the builder changes nothing: the markers stay
        run.merge_main()
        self.assertEqual(run.tip, self.own_tip)
        self.assertEqual(git(self.tree, "rev-parse", "HEAD"), self.own_tip)
        self.assertEqual(git(self.tree, "status", "--porcelain"), "", "the merge is undone")
        self.assertTrue([s for s in run.said if "not resolved" in s])
        self.assertTrue([s for s in run.said if "publish hands the conflict to a builder" in s])

    def test_r2_28_with_an_owner_no_builder_starts_and_the_task_parks(self):
        asked = []
        run = self.merge(lambda remaining, checks: asked.append(remaining), shadow=False)
        run.note_merge_failed = lambda code: None
        run.finish = mock.Mock(side_effect=RuntimeError("parked"))
        run.own_diff = ("", self.own_tip)
        with self.assertRaises(RuntimeError):
            run.merge_main()
        self.assertEqual(asked, [])
        run.finish.assert_called_once()
        self.assertEqual(run.finish.call_args[0][0], "main_behind_origin")


class PlanShareTests(unittest.TestCase):
    def packets(self, *files):
        return [types.SimpleNamespace(files=tuple(files), id="T-01")]

    def views(self):
        task = types.SimpleNamespace(state="queued")
        return {"G-0001": types.SimpleNamespace(stopped=False, approved=False, tasks={"T-01": task})}

    def patched(self):
        table = {("G-0001", "T-01"): {"umwayi/gapfeed.py", "tests/test_a.py"}}
        return (mock.patch.object(goalfiles.gr, "plan_files", lambda root, g, t: table.get((g, t))),
                mock.patch.object(gr.gs, "view", return_value=self.views()))

    def test_r2_23_a_plan_that_shares_a_file_gets_one_line_that_names_goal_and_file(self):
        a, b = self.patched()
        with a, b:
            lines = gr.plan_share_lines("r", "G-0002", self.packets("umwayi/gapfeed.py", "tests/test_b.py"))
            self.assertEqual(len(lines), 1)
            self.assertIn("G-0001", lines[0])
            self.assertIn("umwayi/gapfeed.py", lines[0])
            self.assertIn("One change is one goal", lines[0])
            self.assertEqual(gr.plan_share_lines("r", "G-0002", self.packets("umwayi/other.py")), [])
            self.assertEqual(gr.plan_share_lines("r", "G-0002", []), [])

    def run_plan(self, second_ok=True):
        """A _PlanRun whose first plan shares umwayi/gapfeed.py; the second run answers with a plan that does not (or is unusable)."""
        run = object.__new__(gr._PlanRun)
        run.root, run.goal, run.g = "r", "G-0002", {"text": "Do it.", "plan_budget_uu": 100}
        run.packets, run.said = self.packets("umwayi/gapfeed.py"), []
        run.say = run.said.append
        run.current_guide = lambda agent, platform, argv: (agent, platform, argv)
        run.replan_cap = lambda agent, platform, spent, stands="": (5, "before")
        prompts = []

        def child(role, argv, prompt, fp, cap, before, agent, tag):
            prompts.append(prompt)
            return Res(2)

        def word(res, nonce):
            if second_ok:
                run.packets = self.packets("umwayi/other.py")
                return None
            return "field"
        run.run_child, run.plan_word = child, word
        return run, prompts

    def replan(self, run):
        a, b = self.patched()
        with a, b, mock.patch.object(gr, "planning_prompt", side_effect=lambda *args, **kw: "\n".join(args[3])), \
                mock.patch.object(gr, "_planning_own_display", return_value=()), mock.patch.object(gr, "_project_command", return_value=""):
            return run.replan_for_overlap(Res(3), "n", ["--cap-uu", "1", "--run-id", "x"], "a", "p", (), [], (), ())

    def test_r2_23_the_planner_is_asked_once_with_the_shared_file_and_the_second_plan_stands(self):
        run, prompts = self.run_plan()
        res, word = self.replan(run)
        self.assertIsNone(word)
        self.assertEqual(len(prompts), 1)
        self.assertIn("umwayi/gapfeed.py", prompts[0])
        self.assertEqual([p.files for p in run.packets], [("umwayi/other.py",)])
        self.assertEqual(res.spent_uu, 5)

    def test_r2_23_an_unusable_second_answer_leaves_the_first_valid_plan(self):
        run, prompts = self.run_plan(second_ok=False)
        res, word = self.replan(run)
        self.assertIsNone(word)
        self.assertEqual([p.files for p in run.packets], [("umwayi/gapfeed.py",)])
        self.assertTrue([s for s in run.said if "first valid plan stands" in s])

    def test_r2_23_a_plan_with_no_shared_file_is_not_asked_again(self):
        run, prompts = self.run_plan()
        run.packets = self.packets("umwayi/other.py")
        self.replan(run)
        self.assertEqual(prompts, [])


class StaleBaseTests(unittest.TestCase):
    """R2-26: with a real remote that moved, main follows origin/main when no run holds the lock; when a run holds it the fetch still
    makes the start see the truth, so no task builds on the older main."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.bare, self.root, self.other = (os.path.join(base, n) for n in ("origin.git", "root", "other"))
        git(base, "init", "-q", "--bare", "-b", "main", self.bare)
        git(base, "init", "-q", "-b", "main", self.root)
        git(self.root, "remote", "add", "origin", self.bare)
        Path(self.root, "a.txt").write_text("1\n")
        Path(self.root, ".gitignore").write_text(".umwayi/\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "one")
        git(self.root, "push", "-q", "origin", "main")
        git(base, "clone", "-q", self.bare, self.other)
        Path(self.other, "b.txt").write_text("2\n")
        git(self.other, "add", "-A")
        git(self.other, "commit", "-q", "-m", "two")
        git(self.other, "push", "-q", "origin", "main")
        self.new = git(self.other, "rev-parse", "HEAD")

    def test_r2_26_with_no_run_the_base_a_task_gets_is_the_current_origin_main(self):
        with mock.patch.object(goalsync, "_switched_off", return_value=None), mock.patch.object(goalsync.goalpush, "credential_args", return_value=[]):
            taken = goalsync.take_main(self.root)
        self.assertTrue(taken.moved, taken.line)
        self.assertEqual(gg.read_base(self.root), self.new, "BASE, the base of a task, is the remote head")
        self.assertFalse(gg.stale(self.root))

    def test_r2_26_with_a_run_holding_the_lock_the_stale_main_is_seen_and_no_task_builds_on_it(self):
        self.assertFalse(gg.stale(self.root), "before the fetch the root does not know the remote moved")
        with mock.patch.object(goalsync, "_switched_off", return_value=None), mock.patch.object(goalsync.goalpush, "credential_args", return_value=[]), \
                gr.run_lock(self.root):
            taken = goalsync.take_main(self.root)
            self.assertTrue(taken.busy and not taken.moved)
            self.assertTrue(goalsync.refresh_origin(self.root, task="G-0001-T-01"))
        self.assertTrue(gg.stale(self.root), "the start now refuses the older main")
        self.assertNotEqual(gg.read_base(self.root), self.new, "main itself did not move under the running helper")


if __name__ == "__main__":
    unittest.main()
