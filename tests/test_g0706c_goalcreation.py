"""G-0706c (Modal run e2e37): goal creation and the plan lines.

E37-21: three `gap_rows_blocked` rows (Q-M0204, Q-M0260, Q-M0261, one jam) made three goals on the same files.
NEW-A-02: goals were made for gap rows whose task was already merged.
NEW-A-03: `no open queue task row of module Shadow mode is left to plan` beside 412 untitled rows said nothing of what to do.
NEW-C-06: a task found already satisfied got a full builder run and did not close.
E37-14, NEW-A-12: `model not set effort not set budget not set` on every new plan.
E37-19, Q-1489: the second guide answer of a replan was never usable (the replan prompt left the research block out) and its line named no word.
Cross lane: `shadow_failed` read only the word `kill`; the kill switch cause word is `kill_switch`.
Real code in planted roots (the Deadlock fixture); only git's answer about `main` and the guide run are stood in. Each test fails on the old code."""
import dataclasses
import types
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from umwayi import gapfeed, goal as gl, goalrun as gr, goalstate as gs, taskqueue

@dataclasses.dataclass(frozen=True)
class Res:
    spent_uu: int = 1


BLOCKED = "%s T-01 gap_rows_blocked: free a held gap row, or plan the wait as a task, so this task no longer waits"


class Twins(Deadlock):
    def test_e37_21_blocked_rows_of_one_jam_make_one_goal(self):
        for goal in ("G-M0087", "G-M0108", "G-M0109"):
            taskqueue.add_row(self.root, "task", BLOCKED % goal, "Plan this gap as a task.", self.when, True)
        first = self.plan_row()
        self.assertEqual(len(gs.list_goals(self.root)), 1)
        said = []
        row = gl._next_row(gl.make_ctx(self.root, out=said.append))
        self.assertIsNone(row, said)
        self.assertEqual(len([s for s in said if "has the same cause and the same files" in s]), 2, said)
        self.assertEqual(len(gs.list_goals(self.root)), 1, first)


class StaleRows(Deadlock):
    def merged_goal(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "merged", "observed", when=self.when, now=self.clock(), commit="b" * 40)
        return goal

    def test_new_a_02_a_gap_row_of_a_merged_task_is_closed_and_no_plan_is_made(self):
        goal = self.merged_goal()
        row, _added = taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)
        said = []
        before = len(gs.list_goals(self.root))
        self.assertIsNone(gl._next_row(gl.make_ctx(self.root, out=said.append)))
        self.assertIsNone(taskqueue.find_open(self.root, "task", row.title))
        self.assertIn(f"Queue row {row.id} is closed: its task is merged. No plan was made.", said)
        self.assertEqual(len(gs.list_goals(self.root)), before)

    def test_new_a_02_a_gap_row_of_a_task_that_still_waits_is_planned(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        row, _added = taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)
        picked = gl._next_row(gl.make_ctx(self.root, out=lambda line: None))
        self.assertEqual(picked.id, row.id)


class OffModule(Deadlock):
    def test_new_a_03_the_line_counts_the_untitled_rows_and_says_to_retitle_them(self):
        (self.root / "main-goal.md").write_text("Make it.\n\n## Current module\nShadow mode\n", encoding="utf-8")
        for title in ("Shadow: one", "Some other row", "Another row"):
            taskqueue.add_row(self.root, "task", title, "x", self.when, True)
        ctx = gl.make_ctx(self.root, out=lambda line: None)
        self.assertEqual(gl.off_module_count(ctx, "Shadow mode"), 2)
        said = []
        gl._OFF_SAID.clear()
        gl._say_off_module(gl.make_ctx(self.root, out=said.append), 2, "Shadow mode")
        self.assertEqual(said, ["2 open queue row(s) are not of module Shadow mode: nothing is planned from them. "
                                "A row is marked for the module when its title starts with \"Shadow:\". "
                                "To plan one, retitle it with that prefix; umwayi does not edit the rows of queue.md by itself."])


class Satisfied(Deadlock):
    def failed_empty(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "failed", "empty", when=self.when, now=self.clock(), facts=[("cause", {"word": "already_done"})])
        return goal

    def test_new_c_06_an_already_done_task_is_closed_with_no_builder(self):
        goal = self.failed_empty()
        said = []
        files = list(gs.read_task(self.root, goal, "T-01")["packet"]["files"])
        with mock.patch.object(gl, "_files_on_main", return_value="c" * 40) as on_main, mock.patch.object(gr, "cleanup_merged", return_value="none"):
            self.assertTrue(gl.close_satisfied(gl.make_ctx(self.root, out=said.append), goal, "T-01"))
        self.assertEqual(on_main.call_args.args[0], self.root)
        self.assertTrue(set(on_main.call_args.args[1]) <= set(files))
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"], t["commit"]), ("merged", "observed", "c" * 40))
        self.assertEqual(said, [f"Goal {goal} task T-01: the task is already satisfied on main (every file it lists is in commit {'c' * 12}), "
                                "so it is closed as merged (observed) and no builder runs."])

    def test_new_c_06_a_task_whose_files_are_not_on_main_still_gets_its_try(self):
        goal = self.failed_empty()
        with mock.patch.object(gl, "_files_on_main", return_value=None):
            self.assertFalse(gl.close_satisfied(gl.make_ctx(self.root, out=lambda line: None), goal, "T-01"))
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "failed")

    def test_new_c_06_a_task_that_failed_for_another_cause_is_not_closed(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "failed", "empty", when=self.when, now=self.clock(), facts=[("cause", {"word": "nothing_built"})])
        with mock.patch.object(gl, "_files_on_main", return_value="c" * 40):
            self.assertFalse(gl.close_satisfied(gl.make_ctx(self.root, out=lambda line: None), goal, "T-01"))

    def test_new_c_06_files_in_the_tip_of_main_are_found_by_git(self):
        import subprocess
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            (repo / "README.md").write_text("x\n", encoding="utf-8")

            def git(*args):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(repo), *args],
                                      check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-q", "-b", "main")
            git("add", "README.md")
            git("commit", "-q", "-m", "one")
            tip = git("rev-parse", "refs/heads/main")
            self.assertEqual(gl._files_on_main(repo, ["README.md"]), tip)
            self.assertIsNone(gl._files_on_main(repo, ["no/such/file.py"]))
            self.assertIsNone(gl._files_on_main(repo, ["README.md", "no/such/file.py"]))


class Unset(Deadlock):
    def test_e37_14_a_plan_that_waits_says_where_model_effort_and_budget_come_from(self):
        goal = self.g_start()
        said = []
        gl._print_show(gl.make_ctx(self.root, out=lambda *lines: said.extend(lines)), goal)
        task_line = next(s for s in said if s.startswith("  T-01  proposed"))
        self.assertIn("model chosen at approval (the builder's draw)", task_line)
        self.assertIn("effort chosen at approval (the builder's draw)", task_line)
        self.assertIn("budget set at approval (the task budget)", task_line)
        self.assertNotIn("not set", task_line)

    def test_e37_14_an_approved_task_keeps_the_plain_word(self):
        self.assertEqual(gl._unset("model", "queued"), "not set")
        self.assertEqual(gl._unset("budget", "proposed"), "set at approval (the task budget)")


class SecondAnswer(Deadlock):
    def run_plan(self):
        run = object.__new__(gr._PlanRun)
        run.root, run.goal, run.g = self.root, "G-0002", {"text": "Do it.", "plan_budget_uu": 100}
        run.packets, run.said = [types.SimpleNamespace(files=("umwayi/gapfeed.py",), id="T-01")], []
        run.say = run.said.append
        run.worktree = "w"
        run.current_guide = lambda agent, platform, argv: (agent, platform, argv)
        run.replan_cap = lambda agent, platform, spent, stands="": (5, "before")
        run.research_text = lambda: "Research block R-0001.\n"
        run.replan_data = lambda agent: ""
        return run

    def test_e37_19_every_replan_prompt_carries_the_research_block_of_the_first_prompt(self):
        run = self.run_plan()
        got = []
        with mock.patch.object(gr, "planning_prompt", side_effect=lambda *a, **kw: got.append(kw) or "p"), \
                mock.patch.object(gr, "_planning_own_display", return_value=()), mock.patch.object(gr, "_project_command", return_value=""), \
                mock.patch.object(gr, "plan_share_lines", return_value=["share"]), mock.patch.object(gr, "plan_fault_lines", return_value=["fault"]):
            run.run_child = lambda *a: Res()
            run.plan_word = lambda res, nonce: None
            args = (Res(), "n", ["--cap-uu", "1", "--run-id", "x"], "a", "p", (), [], (), ())
            run.replan_for_overlap(*args)
            run.replan_for_faults(*args)
        self.assertEqual(len(got), 2)
        for kw in got:
            self.assertEqual(kw["research_text"], "Research block R-0001.\n")
            self.assertIn("failures", kw)

    def test_e37_19_the_line_names_the_refusal_word_of_the_second_answer(self):
        run = self.run_plan()
        run.refused_exit, run.refused_last = 1, "session already in use"
        self.assertEqual(run.second_reply_line("no_research", "the first valid plan stands"),
                         "The guide's second answer was not usable (no_research), so the first valid plan stands.")
        self.assertEqual(run.second_reply_line("builder", "the first valid plan stands"),
                         "The guide's second answer was not usable (builder, exit 1, last line: session already in use), so the first valid plan stands.")

    def test_e37_19_an_unusable_second_answer_prints_its_word(self):
        run = self.run_plan()
        with mock.patch.object(gr, "planning_prompt", return_value="p"), mock.patch.object(gr, "_planning_own_display", return_value=()), \
                mock.patch.object(gr, "_project_command", return_value=""), mock.patch.object(gr, "plan_share_lines", return_value=["share"]):
            run.run_child = lambda *a: Res()
            run.plan_word = lambda res, nonce: "no_research"
            run.replan_for_overlap(Res(), "n", ["--cap-uu", "1", "--run-id", "x"], "a", "p", (), [], (), ())
        # G-0711b (E38-32): the second word is said with the third ask, the last answer's word with the stand
        self.assertIn("The guide's second answer was not usable (no_research), so it is asked a third time to add the change as a task of another open goal.", run.said)
        self.assertIn("The guide's third answer was not usable (no_research), so the first valid plan stands.", run.said)


class KillSwitch(Deadlock):
    def shadow_line(self, reason):
        from umwayi import treesync
        with mock.patch.object(gapfeed, "shadow_on_root", return_value=True), mock.patch.object(treesync, "leaf_of_goal", return_value="1.1"):
            return gl.shadow_failed(self.root, "G-0001", "T-01", "stopped", reason)

    def test_a_kill_switch_stop_is_the_owners_whichever_word_names_it(self):
        self.assertIsNone(self.shadow_line("kill"))
        self.assertIsNone(self.shadow_line("kill_switch"))

    def test_another_stop_is_the_panels(self):
        self.assertEqual(self.shadow_line("owner"), "the panel holds it (shadow mode, no user): leaf 1.1 goes back to goal creation, which refines or splits it")
