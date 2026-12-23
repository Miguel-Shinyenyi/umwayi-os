"""G-0526 (Q-1238): `tools.merge_main` exits 3 with "the tree has changes" when the task's tree holds only the loop's own files (caches, `.pyc`,
the `.umwayi` folder). The loop deletes those and runs the merge once more per branch tip. Any other file stays, is named in one fixed line,
and the task stays parked. Real git; only the merge tool is a double."""

import os
import unittest

from tests.goal import runsupport as rs
from tests.goal.test_g0522_kept_commit_cycle import CycleCase, T1
from umwayi import goalpacket as gp, goalrun as gr


def put(path, *rel, text="x\n"):
    full = os.path.join(path, *rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(text)


def tool(calls, plant):
    """A merge tool double: the first call plants `plant` (a list of relative paths) in the tree; every call fails with exit 3 while the
    tree holds a file, as the real tool does, and exits 0 when it is clean."""
    def merge(wt, env):
        calls.append(wt)
        if len(calls) == 1:
            for rel in plant:
                put(wt, *rel.split("/"))
        return 3 if rs.git(wt, "status", "--porcelain", "--untracked-files=all").strip() else 0
    return merge


class InRunTests(CycleCase):
    def run_it(self, plant):
        calls = []
        self.add_tool()
        goal = self.approved(1)
        lines = []
        self.make_env([{"steps": rs.builder_steps(), "spend": 10}, {"steps": rs.tester_steps(), "spend": 4},
                       {"steps": rs.check_steps(), "spend": 3}], out=lines.append)
        self.env.merge_main = tool(calls, plant)
        gr.run_task(self.env, goal, T1)
        return goal, calls, lines

    def test_a_tree_with_only_noise_is_cleaned_and_the_merge_runs_once_more(self):
        goal, calls, lines = self.run_it(["__pycache__/x.pyc", ".umwayi/mark", "tests/__pycache__/y.pyc"])
        self.assertEqual(self.task_state(goal), ("in review", "checked"), lines)
        self.assertEqual(len(calls), 2)
        self.assertTrue([ln for ln in lines if "files of umwayi's own" in ln], lines)

    def test_a_stray_file_stays_the_task_stays_parked_and_one_line_names_it(self):
        goal, calls, lines = self.run_it(["__pycache__/x.pyc", "stray.txt"])
        self.assertEqual(self.task_state(goal), ("needs owner", "stale"), lines)
        self.assertEqual(len(calls), 1, "no extra attempt while a real file is in the tree")
        wt = self.wt(goal)
        self.assertTrue(os.path.exists(os.path.join(wt, "stray.txt")), "a file that is not noise is kept")
        self.assertFalse(os.path.exists(os.path.join(wt, "__pycache__")), "the noise is gone")
        [one] = [ln for ln in lines if ln.startswith("Worktree of task T-01")]
        self.assertIn("1 entries, first paths: stray.txt (kind: untracked)", one)
        self.assertEqual(gr.merge_failed_cause(self.root, goal, T1), "other", "the double gave no words")


class LoopTests(CycleCase):
    def parked(self, plant):
        """Parked by the tool with the tree kept; then `plant` is written into the tree."""
        goal = self.stale_with_commit(lambda wt, env: 3, gone=False)
        for rel in plant:
            put(self.wt(goal), *rel.split("/"))
        return goal

    def branch_tip(self, goal):
        return rs.git(self.root, "rev-parse", "refs/heads/" + gp.branch_name(goal, T1)).strip()

    def builders(self):
        return sum(1 for argv, _cwd in self.children.calls if argv[5] == "claude-build")

    def test_a_tree_with_only_noise_is_cleaned_and_the_task_goes_on_once(self):
        goal = self.parked(["__pycache__/a.pyc", "tests/__pycache__/b.pyc", ".umwayi/m"])
        self.assertEqual(gr.merge_failed_cause(self.root, goal, T1), "other")
        # the cause of the parked run was read from the tool's words; the double said nothing, so make it the dirty word
        gr.fsutil.atomic_write(gr.merge_failed_path(self.root, goal, T1),
                               ('{"head": "%s", "cause": "root_dirty"}\n' % self.branch_tip(goal)).encode(), 0o600)
        calls = []

        def merge(wt, env):
            calls.append(wt)
            return 0
        state = self.loop_pass(goal, merge, [{"steps": rs.tester_steps(), "spend": 4}, {"steps": rs.check_steps(), "spend": 3}])
        self.assertEqual(state, ("in review", "checked"), self.said)
        self.assertEqual(self.builders(), 0)
        self.assertEqual(len(calls), 1)
        memo = gr.merge_noise_path(self.root, goal, T1)
        self.assertTrue(memo.exists())

    def test_a_second_pass_for_the_same_tip_runs_no_second_attempt(self):
        goal = self.parked(["__pycache__/a.pyc"])
        gr.fsutil.atomic_write(gr.merge_failed_path(self.root, goal, T1),
                               ('{"head": "%s", "cause": "root_dirty"}\n' % self.branch_tip(goal)).encode(), 0o600)
        calls = []

        def merge(wt, env):
            calls.append(wt)
            return 3
        self.loop_pass(goal, merge)
        self.assertEqual(self.task_state(goal)[0], "needs owner")
        n = len(calls)
        for _ in range(4):
            self.loop_pass(goal, merge)
        self.assertEqual(len(calls), n, "one extra attempt per tip")

    def test_a_tree_with_a_stray_file_stays_parked_names_the_path_once_and_keeps_the_file(self):
        goal = self.parked(["__pycache__/a.pyc", "stray.txt"])
        gr.fsutil.atomic_write(gr.merge_failed_path(self.root, goal, T1),
                               ('{"head": "%s", "cause": "root_dirty"}\n' % self.branch_tip(goal)).encode(), 0o600)
        calls = []
        for _ in range(4):
            self.assertEqual(self.loop_pass(goal, lambda wt, env: calls.append(wt) or 0), ("needs owner", "stale"))
        self.assertEqual(calls, [])
        self.assertTrue(os.path.exists(os.path.join(self.wt(goal), "stray.txt")))
        lines = [s for s in self.said if "first paths: stray.txt" in s]
        self.assertEqual(len(lines), 1, self.said)
        self.assertIn("(kind: untracked)", lines[0])

    def test_a_tracked_change_is_never_touched_and_only_noise_goes(self):
        goal = self.parked(["__pycache__/a.pyc", "keep.txt"])
        put(self.wt(goal), "README.md", text="changed\n")
        left = gr.clear_own_noise(self.root, goal, T1)
        self.assertEqual(sorted(p for _c, p in left), ["README.md", "keep.txt"])
        self.assertEqual(open(os.path.join(self.wt(goal), "README.md")).read(), "changed\n")
        self.assertFalse(os.path.exists(os.path.join(self.wt(goal), "__pycache__")))

    def test_a_cause_that_is_not_the_dirty_tree_is_not_touched(self):
        goal = self.parked(["__pycache__/a.pyc"])
        self.assertEqual(gr.merge_failed_cause(self.root, goal, T1), "other")
        self.loop_pass(goal, lambda wt, env: 3)
        self.assertEqual(self.task_state(goal), ("needs owner", "stale"))
        self.assertTrue(os.path.exists(os.path.join(self.wt(goal), "__pycache__")), "no cleaning for another cause")


if __name__ == "__main__":
    unittest.main()
