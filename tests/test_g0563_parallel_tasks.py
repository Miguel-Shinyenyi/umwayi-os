"""G-0563 (owner order 2026-12-24): tasks of one goal that declare no plan file in common start side by side.

Disjoint tasks start together; overlapping ones stay in order; a plan that names a generated file runs alone; an
unreadable plan holds; a task that changes a file outside its plan goes back to queued to run in series; a fix try
cannot be deadlocked by parallel tasks; the stack base is only an earlier task that overlaps."""
import json
import unittest
from unittest import mock

from tests.goal import runsupport as rs
from umwayi import goalpacket as gp
from umwayi import goalrun as gr
from umwayi import goalstate as gs
from umwayi.errors import UmwayiError


def plan(*file_lists):
    tasks = [{"goal": f"Do the piece number {i} now.", "context": [], "checks": [f"Check number {i} can be answered."],
              "size": 40, "files": list(files)} for i, files in enumerate(file_lists, 1)]
    return gp.parse_plan(json.dumps({"tasks": tasks}).encode("utf-8"))


class ParallelCase(rs.RunCase):
    def goal_with(self, *file_lists, goal_budget=200):
        goal = self.started()
        gs.record_plan(self.root, goal, plan(*file_lists), "claude-guide", when=self.when, now=self.clock())
        gs.approve_plan(self.root, goal, builder="claude-build", tester="kiro-test", guide="claude-guide", model="sonnet",
                        effort="high", task_budget_uu=30, goal_budget_uu=goal_budget, per_day=500, when=self.when,
                        now=self.clock())
        return goal

    def set_goal_budget(self, goal, extra):
        """The goal budget is the plan's own spend plus `extra`, so `extra` UU are left to the tasks."""
        path = gs.goal_dir(self.root, goal) / "goal.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["goal_budget_uu"] = int(obj["plan_budget_uu"]) + extra
        path.write_text(json.dumps(obj), encoding="utf-8")

    def run_state(self, goal, task):
        self.move(goal, task, "running", "start")

    def review(self, goal, task):
        self.run_state(goal, task)
        self.move(goal, task, "in review", "checked")


A, B, C = ["umwayi/a.py"], ["umwayi/b.py"], ["umwayi/c.py"]


class StartTogetherTests(ParallelCase):
    def test_disjoint_queued_tasks_all_start(self):
        goal = self.goal_with(A, B, C)
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01", "T-02", "T-03"])
        self.assertEqual(gr.next_queued(self.root, goal), "T-01")
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (True, []))

    def test_a_running_task_does_not_hold_a_disjoint_later_one(self):
        goal = self.goal_with(A, B)
        self.run_state(goal, "T-01")
        self.assertEqual(gr.next_queued(self.root, goal), "T-02")
        self.assertEqual(gr.stack_base_task(self.root, goal, "T-02"), None)  # no overlap: the base is main

    def test_overlapping_tasks_stay_in_order(self):
        goal = self.goal_with(A + ["umwayi/shared.py"], B + ["umwayi/shared.py"])
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01"])
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (False, ("order", "T-01", "queued", "approved")))
        self.run_state(goal, "T-01")
        self.assertIsNone(gr.next_queued(self.root, goal))
        self.assertIs(gr.stack_base_task(self.root, goal, "T-02"), False)

    def test_a_folder_over_a_file_overlaps(self):
        goal = self.goal_with(["umwayi/"], B)
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01"])

    def test_a_shared_generated_file_serialises_even_with_disjoint_other_files(self):
        for shared in ("tools/ci_map.json", "tools/ci_shards.json", "ui/package-lock.json"):
            with self.subTest(shared=shared):
                goal = self.goal_with(A + [shared], B)
                self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01"])
                self.assertEqual(gr.start_past(self.root, goal, "T-02")[1][0], "order")

    def test_an_unreadable_plan_serialises(self):
        goal = self.goal_with(A, B)
        path = gs.goal_dir(self.root, goal) / "T-01.json"
        obj = json.loads(path.read_text(encoding="utf-8"))
        obj["packet"]["files"] = "not-a-list"
        path.write_text(json.dumps(obj), encoding="utf-8")
        self.assertEqual(gr.start_past(self.root, goal, "T-02"), (False, ("unreadable", "T-01", "", "")))
        self.assertEqual(gr.queued_candidates(self.root, goal), [])

    def test_a_needs_owner_task_still_holds_a_disjoint_later_one(self):
        goal = self.goal_with(A, B)
        self.move(goal, "T-01", "needs owner", "ask")
        self.assertIsNone(gr.next_queued(self.root, goal))

    def test_an_owner_stopped_task_still_holds(self):
        goal = self.goal_with(A, B)
        self.move(goal, "T-01", "stopped", "owner")
        self.assertEqual(gr.start_past(self.root, goal, "T-02")[1][0], "owner")

    def test_a_task_marked_serial_holds_and_is_held(self):
        goal = self.goal_with(A, B, C)
        gr.mark_serial(self.root, goal, "T-02")
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01"])  # T-02 refuses a parallel start
        self.assertEqual(gr.start_past(self.root, goal, "T-03")[1][0], "order")  # and holds T-03 behind it

    def test_the_shared_list_is_the_generated_files_of_this_repo(self):
        from pathlib import Path
        raw = json.loads((Path(__file__).resolve().parents[1] / "tools" / "generated_files.json").read_text(encoding="utf-8"))
        for entry in raw["files"]:
            self.assertTrue(gr.serial_shared(entry["path"]), entry["path"])


class StackBaseTests(ParallelCase):
    def test_the_base_is_the_latest_in_review_task_that_overlaps(self):
        goal = self.goal_with(A + ["umwayi/s.py"], B, C + ["umwayi/s.py"])
        self.review(goal, "T-01")
        self.review(goal, "T-02")
        self.assertEqual(gr.stack_base_task(self.root, goal, "T-03"), "T-01")  # T-02 is later but shares nothing

    def test_with_no_overlap_the_base_is_main(self):
        goal = self.goal_with(A, B)
        self.review(goal, "T-01")
        self.assertIsNone(gr.stack_base_task(self.root, goal, "T-02"))

    def test_an_unreadable_plan_of_the_review_task_stacks(self):
        goal = self.goal_with(A, B)
        self.review(goal, "T-01")
        with mock.patch.object(gr, "plan_files", side_effect=lambda r, g, t: None if t == "T-01" else {"umwayi/b.py"}):
            self.assertEqual(gr.stack_base_task(self.root, goal, "T-02"), "T-01")


class NextRunnableTests(ParallelCase):
    def ctx(self):
        return mock.Mock(root=self.root, say=self.out.append)

    def test_the_loop_offers_the_second_task_when_the_first_is_held_by_a_run(self):
        from umwayi import goal as gl
        goal = self.goal_with(A, B)
        with mock.patch.object(gs, "task_free", side_effect=lambda r, g, t: t != "T-01"):
            self.assertEqual(gl._next_runnable(self.ctx(), None, set()), (goal, "T-02"))

    def test_the_loop_offers_the_first_free_one_in_order(self):
        from umwayi import goal as gl
        goal = self.goal_with(A, B)
        self.assertEqual(gl._next_runnable(self.ctx(), None, set()), (goal, "T-01"))

    def test_an_overlapping_second_task_is_not_offered(self):
        from umwayi import goal as gl
        self.goal_with(A + ["umwayi/s.py"], B + ["umwayi/s.py"])
        with mock.patch.object(gs, "task_free", side_effect=lambda r, g, t: t != "T-01"):
            self.assertIsNone(gl._next_runnable(self.ctx(), None, set()))

    def test_supervise_runs_the_named_task(self):
        goal = self.goal_with(A, B)
        self.make_env([{"steps": rs.builder_steps(goal=goal, task="T-02", files={"umwayi/b.py": "x = 1\n"}), "spend": 5},
                       {"steps": rs.tester_steps(), "spend": 2}, {"steps": rs.check_steps(), "spend": 2}])
        out = gr.supervise(self.env, goal, "T-02")
        self.assertEqual((out.state, out.reason), ("in review", "checked"), out)
        self.assertEqual(self.task_state(goal, "T-01"), ("queued", "approved"))


class BudgetTests(ParallelCase):
    def test_a_second_task_sees_what_the_running_one_may_still_spend(self):
        goal = self.goal_with(A, B)  # a task may use 30
        self.set_goal_budget(goal, 40)
        self.assertIsNone(gr.budget_block(self.root, goal, "T-02"))  # nothing runs: 30 of 40 fits
        self.run_state(goal, "T-01")
        self.assertEqual(gr.budget_block(self.root, goal, "T-02"), "goal")  # 30 reserved by T-01: 10 left

    def test_enough_goal_budget_for_both_starts_both(self):
        goal = self.goal_with(A, B)
        self.set_goal_budget(goal, 100)
        self.run_state(goal, "T-01")
        self.assertIsNone(gr.budget_block(self.root, goal, "T-02"))


class FixTryTests(ParallelCase):
    def test_a_fix_try_gets_the_run_lock_when_the_parallel_tasks_end(self):
        goal = self.goal_with(A, B)
        with gr.run_lock(self.root, shared=True):
            with gr.run_lock(self.root, shared=True):  # two parallel tasks hold it shared at once
                with self.assertRaises(gs.GoalLockBusy):
                    with gr.run_lock(self.root):  # the fix try wants it alone and loses, it does not wait
                        self.fail("the fix try took the lock while tasks ran")
                (self.root / gr.RUN_WANT_REL).write_text("1", encoding="ascii")  # another process says it wants the lock
                with self.assertRaises(gs.GoalLockBusy):
                    with gr.run_lock(self.root, shared=True):  # a third parallel task does not start: the writer is next
                        self.fail("a new task started while a fix try waited")
        with gr.run_lock(self.root):  # the running tasks ended: the fix try runs
            pass
        self.assertFalse((self.root / gr.RUN_WANT_REL).exists())
        self.assertEqual(self.task_state(goal, "T-02"), ("queued", "approved"))


class UndeclaredFilesTests(ParallelCase):
    def run_beside(self, files):
        goal = self.goal_with(A, B)  # T-01 stays queued; T-02 starts beside it
        out = self.run_task(goal, "T-02", [{"steps": rs.builder_steps(goal=goal, task="T-02", files=files), "spend": 5},
                                           {"steps": rs.tester_steps(), "spend": 2}, {"steps": rs.check_steps(), "spend": 2}])
        return goal, out

    def test_a_declared_file_only_goes_to_review(self):
        goal, out = self.run_beside({"umwayi/b.py": "x = 1\n"})
        self.assertEqual((out.state, out.reason), ("in review", "checked"), out)
        self.assertFalse(gr.is_serial(self.root, goal, "T-02"))

    def test_an_undeclared_file_requeues_in_series_with_the_fixed_line(self):
        goal, out = self.run_beside({"umwayi/b.py": "x = 1\n", "umwayi/zz.py": "y = 1\n"})
        self.assertEqual((out.state, out.reason, out.word), ("queued", "resumed", "undeclared_files"), out)
        self.assertEqual(self.task_state(goal, "T-02"), ("queued", "resumed"))
        self.assertIn(f"Task T-02 of goal {goal} changed files outside its plan: umwayi/zz.py", self.out)
        self.assertTrue(gr.is_serial(self.root, goal, "T-02"))
        self.assertEqual(self.children.started(), 1)  # no tester was paid for
        # in series now: T-01 holds it, and it holds nothing that comes before it
        self.assertEqual(gr.start_past(self.root, goal, "T-02")[1][0], "order")
        self.assertEqual(gr.queued_candidates(self.root, goal), ["T-01"])

    def test_the_requeued_task_builds_again_in_series_from_a_fresh_branch(self):
        goal, out = self.run_beside({"umwayi/b.py": "x = 1\n", "umwayi/zz.py": "y = 1\n"})
        self.assertFalse([x for x in self.out if "could not keep its branch aside" in x], self.out)
        self.move(goal, "T-01", "running", "start")
        self.move(goal, "T-01", "in review", "checked")
        again = self.run_task(goal, "T-02", [{"steps": rs.builder_steps(goal=goal, task="T-02", files={"umwayi/b.py": "x = 2\n"}), "spend": 5},
                                             {"steps": rs.tester_steps(), "spend": 2}, {"steps": rs.check_steps(), "spend": 2}])
        self.assertEqual((again.state, again.reason), ("in review", "checked"), again)

    def test_the_line_names_at_most_five_files(self):
        files = {"umwayi/b.py": "x\n"}
        files.update({f"umwayi/extra{i}.py": "y\n" for i in range(8)})
        goal, out = self.run_beside(files)
        [line] = [x for x in self.out if "changed files outside its plan" in x]
        self.assertEqual(line.count("umwayi/extra"), 5)
        self.assertEqual(out.word, "undeclared_files")

    def test_a_task_that_starts_alone_keeps_the_old_scope_failure(self):
        goal = self.goal_with(A, B)
        out = self.run_task(goal, "T-01", [{"steps": rs.builder_steps(goal=goal, task="T-01", files={"umwayi/a.py": "x\n", "umwayi/zz.py": "y\n"}), "spend": 5}])
        self.assertEqual((out.state, out.reason, out.word), ("failed", "scope", "file_outside_packet"), out)
        self.assertFalse(gr.is_serial(self.root, goal, "T-01"))

    def test_the_cause_word_maps_to_queued(self):
        self.assertEqual(gp.reason_for("undeclared_files"), ("queued", "resumed"))


if __name__ == "__main__":
    unittest.main()
