"""G-0656 (cluster C5): the talk prompt carries the diligence words, one shared-file list, the Parallel log line.
Fakes only: no network, no subprocess."""
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import maingoal
from tests.test_g0563_parallel_tasks import ParallelCase
from umwayi import diligence, goalfiles, goalloop
from umwayi import goalrun as gr


class TalkPromptTests(unittest.TestCase):
    def test_the_view_prompt_asks_for_research_and_a_prior_art_line(self):
        text = maingoal.view_prompt("Goal text", ["owner: hi"], "abc123")
        self.assertIn(diligence.TALK_BLOCK.rstrip("\n"), text)
        self.assertIn("current efficient systems", text)
        self.assertIn("Prior art: SYSTEM, copied: WHAT", text)

    def test_the_block_stays_short(self):
        self.assertLess(len(diligence.TALK_BLOCK), diligence.MAX_CHARS)
        self.assertEqual(diligence.block("talk"), diligence.TALK_BLOCK)


class OneListTests(unittest.TestCase):
    def test_both_modules_read_the_same_list(self):
        self.assertIs(goalfiles.GENERATED, gr.SERIAL_SHARED)
        self.assertIs(goalfiles.LOCK_FILES, gr.SERIAL_LOCK_NAMES)

    def test_every_serial_shared_path_is_shared_by_right(self):
        for path in ("tools/ci_map.json", "docs-parts/status-log/00-x.md", "ui/pnpm-lock.yaml", "Cargo.lock", "go.sum", "a/b.lock"):
            self.assertTrue(gr.serial_shared(path), path)
            self.assertTrue(goalfiles.shared(path), path)

    def test_disjoint_goals_are_no_conflict_and_the_same_file_is(self):
        table = {("G-0002", "T-01"): {"umwayi/a.py"}}
        with mock.patch.object(goalfiles.gr, "plan_files", lambda root, g, t: table.get((g, t))):
            self.assertIsNone(goalfiles.conflict("r", "G-0002", "T-01", [("umwayi/b.py", "G-0001", "T-01")]))
            hit = goalfiles.conflict("r", "G-0002", "T-01", [("umwayi/a.py", "G-0001", "T-01")])
        self.assertEqual(hit, ("G-0001", "T-01", ["umwayi/a.py"]))

    def test_a_shared_generated_file_is_no_conflict_across_goals_and_serial_inside_a_goal(self):
        table = {("G-0002", "T-01"): {"tools/ci_map.json", "umwayi/a.py"}}
        with mock.patch.object(goalfiles.gr, "plan_files", lambda root, g, t: table.get((g, t))):
            self.assertIsNone(goalfiles.conflict("r", "G-0002", "T-01", [("tools/ci_map.json", "G-0001", "T-01")]))
        self.assertTrue(gr.plan_overlap({"tools/ci_map.json"}, {"x.py"}))

    def test_a_plan_with_no_files_is_no_conflict_across_goals(self):
        table = {("G-0002", "T-01"): set()}
        with mock.patch.object(goalfiles.gr, "plan_files", lambda root, g, t: table.get((g, t))):
            self.assertIsNone(goalfiles.conflict("r", "G-0002", "T-01", [("umwayi/a.py", "G-0001", "T-01")]))


class NoFilesInsideAGoal(ParallelCase):
    def test_a_plan_with_no_files_is_serial_inside_a_goal(self):
        # a packet must name a file, so the empty set is the shape the check sees for a plan that names none
        self.assertTrue(gr.plan_overlap(set(), {"umwayi/a.py"}))
        self.assertTrue(gr.plan_overlap({"umwayi/a.py"}, set()))

    def test_disjoint_plans_inside_a_goal_start_together(self):
        goal = self.goal_with(["umwayi/a.py"], ["umwayi/b.py"])
        ok, _info = gr.start_past(self.root, goal, "T-02")
        self.assertTrue(ok)

    def test_overlapping_plans_inside_a_goal_stay_in_order(self):
        goal = self.goal_with(["umwayi/a.py"], ["umwayi/a.py"])
        ok, info = gr.start_past(self.root, goal, "T-02")
        self.assertEqual((ok, info[0]), (False, "order"))


class ParallelLineTests(unittest.TestCase):
    def run_pick(self, views):
        said = []
        ctx = SimpleNamespace(root="r", say=said.append)
        st = goalloop._State()
        with mock.patch.object(goalloop.gl, "_next_runnable", return_value=("G-0001", "T-01")), \
                mock.patch.object(goalloop.goalfiles, "busy_files", return_value=[]), \
                mock.patch.object(goalloop.goalwindow, "limit", return_value=2), \
                mock.patch.object(goalloop.gs, "view", return_value=views), \
                mock.patch.object(goalloop, "_running_count", return_value=0):
            self.assertEqual(goalloop._guarded_pick(ctx, st, None, ()), ("G-0001", "T-01"))
        # G-0686c (R2-25): the pick keeps the line in the state; the loop says it after the start began (see tests/test_g0686c_start_publish.py)
        return [*said, *st.parallel.values()]

    def view(self, state, stopped=False):
        return SimpleNamespace(stopped=stopped, tasks={"T-02": SimpleNamespace(state=state)})

    def test_a_start_beside_another_goal_says_one_line(self):
        said = self.run_pick({"G-0001": SimpleNamespace(stopped=False, tasks={}), "G-0002": self.view("running")})
        self.assertEqual(said, ["Parallel: goal G-0001 task T-01 builds beside goal G-0002 task T-02, no shared file"])

    def test_no_line_when_nothing_of_another_goal_runs(self):
        self.assertEqual(self.run_pick({"G-0002": self.view("in review")}), [])
        self.assertEqual(self.run_pick({"G-0002": self.view("running", stopped=True)}), [])


if __name__ == "__main__":
    unittest.main()
