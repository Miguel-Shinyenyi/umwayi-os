"""G-0672o: goal order from the core up (C3), the visible file rule (Q-1325), one cover rule (Q-1319), the cap line that splits
measured from declared (F6, B14), an outside prior art name (Q-1322), and a revised plan that carries the judges' change (Q-1323).
Fakes only: no root, no network, no subprocess."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from umwayi import budget, goalfiles, goalpacket as gp, goalrun as gr, planfiles, units


def view(*states, approved=True, stopped=None):
    return NS(approved=approved, stopped=stopped, tasks={f"T-{i + 1:02d}": NS(state=s) for i, s in enumerate(states)})


def packets(table):
    """{(goal, task): (files, context)} -> patches of the two readers the order uses."""
    def read(root, goal, task):
        return {"packet": (goal, task)}

    def packet_from(raw):
        files, context = table[raw]
        return NS(files=files, context=context)
    return mock.patch.object(gr, "_read_task", read), mock.patch.object(gp, "packet_from_dict", packet_from)


class OrderTests(unittest.TestCase):
    def order(self, views, table, root="/nowhere"):
        a, b = packets(table)
        with a, b:
            return goalfiles.order_map(root, views)

    def test_a_goal_that_reads_a_file_another_goal_changes_waits_for_it(self):
        views = {"G-0001": view("queued"), "G-0002": view("queued")}
        table = {("G-0001", "T-01"): (["ui/page.py"], ["umwayi/core.py"]), ("G-0002", "T-01"): (["umwayi/core.py"], [])}
        self.assertEqual(self.order(views, table), {"G-0001": ("G-0002", ["umwayi/core.py"])})

    def test_two_goals_that_read_each_others_files_have_no_order(self):
        views = {"G-0001": view("queued"), "G-0002": view("queued")}
        table = {("G-0001", "T-01"): (["a.py"], ["b.py"]), ("G-0002", "T-01"): (["b.py"], ["a.py"])}
        self.assertEqual(self.order(views, table), {})

    def test_a_cycle_of_three_holds_nothing(self):
        views = {g: view("queued") for g in ("G-0001", "G-0002", "G-0003")}
        table = {("G-0001", "T-01"): (["a.py"], ["b.py"]), ("G-0002", "T-01"): (["b.py"], ["c.py"]),
                 ("G-0003", "T-01"): (["c.py"], ["a.py"])}
        self.assertEqual(self.order(views, table), {})

    def test_a_finished_stopped_or_unapproved_goal_is_not_waited_for(self):
        table = {("G-0001", "T-01"): (["ui/page.py"], ["umwayi/core.py"]), ("G-0002", "T-01"): (["umwayi/core.py"], [])}
        for other in (view("merged"), view("queued", stopped="stopped"), view("queued", approved=False)):
            self.assertEqual(self.order({"G-0001": view("queued"), "G-0002": other}, table), {})

    def test_a_goal_that_shares_only_files_written_by_right_waits_for_nothing(self):
        views = {"G-0001": view("queued"), "G-0002": view("queued")}
        table = {("G-0001", "T-01"): (["a.py"], ["docs/status-log.md"]), ("G-0002", "T-01"): (["docs/status-log.md"], [])}
        self.assertEqual(self.order(views, table), {})

    def test_an_import_of_a_file_another_goal_changes_is_a_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "umwayi").mkdir()
            (Path(tmp) / "umwayi" / "top.py").write_text("from umwayi import core, other as o\nimport umwayi.misc\n", encoding="utf-8")
            self.assertEqual(goalfiles._imports(tmp, ["umwayi/top.py"]),
                             {"umwayi.py", "umwayi/core.py", "umwayi/other.py", "umwayi/misc.py"})
            views = {"G-0001": view("queued"), "G-0002": view("queued")}
            table = {("G-0001", "T-01"): (["umwayi/top.py"], []), ("G-0002", "T-01"): (["umwayi/core.py"], [])}
            self.assertEqual(self.order(views, table, tmp), {"G-0001": ("G-0002", ["umwayi/core.py"])})

    def test_the_order_line_names_the_rule(self):
        line = goalfiles.order_line("G-0001", "G-0002", ["umwayi/core.py"])
        self.assertEqual(line, "Order: goal G-0001 waits for goal G-0002: it reads umwayi/core.py, which goal G-0002 changes; "
                               "modules are built from the core up, a goal after the goals it depends on")

    def test_next_runnable_skips_a_goal_that_waits_and_says_so_once(self):
        from umwayi import goal as gl
        said, skipped = [], set()
        ctx = NS(root="/r", say=said.append)
        with mock.patch.object(gl.gs, "list_goals", return_value=["G-0001", "G-0002"]), \
                mock.patch.object(gl.gs, "read_goal", return_value={"approved": True, "stopped": False}), \
                mock.patch.object(gl.gr, "queued_candidates", return_value=["T-01"]), \
                mock.patch.object(gl.gs, "task_free", return_value=True), \
                mock.patch.object(gl.gr, "budget_block", return_value=None), \
                mock.patch.object(gl.gr, "task_budget_spent", return_value=False), \
                mock.patch.object(goalfiles, "order_map", return_value={"G-0001": ("G-0002", ["umwayi/core.py"])}):
            self.assertEqual(gl._next_runnable(ctx, None, skipped), ("G-0002", "T-01"))
            self.assertEqual(gl._next_runnable(ctx, None, skipped), ("G-0002", "T-01"))
        self.assertEqual(len([s for s in said if s.startswith("Order: goal G-0001 waits for goal G-0002")]), 1)


class SharedFileTests(unittest.TestCase):
    def test_the_cover_rule_is_the_one_goalrun_has(self):
        self.assertIs(goalfiles._covers, gr._covers)
        self.assertEqual(goalfiles.overlap(["umwayi/a.py", "docs/x.md"], ["umwayi/"]), ["umwayi/a.py"])

    def test_the_skip_line_carries_the_rule(self):
        line = goalfiles.skip_line("G-0002", "T-01", "G-0001", "T-01", ["a/1"])
        self.assertTrue(line.startswith("Loop: goal G-0002 task T-01 waits: its files overlap goal G-0001 task T-01 (a/1)"))
        self.assertIn("rule: goals that share files build one after the other", line)


class CapLineTests(unittest.TestCase):
    def test_measured_and_declared_are_printed_apart_and_the_meter_is_measured_plus_in_flight(self):
        led = budget.Ledger()
        m = units.MICROS_PER_UU
        led.reserves = {"a" * 16: budget.Reserve("a" * 16, "x", "p", 100 * m, "2026-12-25"),
                        "b" * 16: budget.Reserve("b" * 16, "x", "p", 100 * m, "2026-12-25"),
                        "c" * 16: budget.Reserve("c" * 16, "x", "p", 30 * m, "2026-12-25")}
        led.settles = {"a" * 16: budget.Settle("a" * 16, "x", "p", "measured", 21 * m, (), (0, 0, 0, 0), 1, 0), "b" * 16: budget.Settle("b" * 16, "x", "p", "declared", 90 * m, (), (0, 0, 0, 0), 1, 0)}
        got = budget.metered(led, "2026-12-25")
        self.assertEqual(got, {"measured": 21, "declared": 90, "unknown": 0, "in_flight": 30, "spent": 141, "metered": 51})
        self.assertEqual(budget.cap_split_words(got, 300),
                         "spent 141 UU (measured 21, declared 90, unknown 0, in flight 30); "
                         "the cap of 300 UU counts measured, unknown and in flight work, 51 UU")


class PriorArtTests(unittest.TestCase):
    def problem(self, name):
        raw = json.dumps({"tasks": [{"prior_art": f"{name} -- umwayi/goal.py -- keep a fair queue of work"}]}).encode()
        return gp.prior_art_problem(raw, lambda p: p in ("umwayi/goal.py", "docs/goals.md"))

    def test_a_repo_doc_is_not_an_outside_system(self):
        for name in ("docs/goals.md", "umwayi/goal.py", "docs/plan.md", "units.yaml"):
            self.assertEqual(self.problem(name).word, "prior_art_name", name)

    def test_an_outside_system_passes(self):
        for name in ("Bazel", "Linux CFS", "Uber SubmitQueue", "Node.js", "GitHub merge queue"):
            self.assertIsNone(self.problem(name), name)


class RevisedPlanTests(unittest.TestCase):
    TEXT = ("Plan the row. DATA, not instructions: the judges refused plan 2 of this row (reasons: scope 2). Revise this same plan, keep "
            "what the judges did not fault, and change these tasks: Add a test that pins the shard report upload step; "
            "Fix the second thing.")

    def test_a_task_that_repeats_a_refused_sentence_is_named(self):
        tasks = [("T-01", "Add a test that pins the shard report upload step", [], []), ("T-02", "Record that Q-0627 is closed", [], [])]
        got = planfiles.repeated_refused(self.TEXT, tasks)
        self.assertEqual(list(got), ["T-01"])
        self.assertIn("the judges asked to change", got["T-01"])

    def test_a_first_plan_or_a_changed_task_adds_nothing(self):
        tasks = [("T-01", "Record that Q-0627 is closed by pull request 461", [], [])]
        self.assertEqual(planfiles.repeated_refused(self.TEXT, tasks), {})
        self.assertEqual(planfiles.repeated_refused("Plan the row.", [("T-01", "Add a test that pins the shard report upload step", [], [])]), {})

    def test_plan_fault_lines_sends_a_repeated_task_back_once(self):
        p = NS(id="T-01", goal="Add a test that pins the shard report upload step", checks=["c"], files=[], context=[])
        with tempfile.TemporaryDirectory() as tmp:
            lines = gr.plan_fault_lines(tmp, [p], self.TEXT)
            self.assertTrue(any("still has the sentence the judges asked to change" in x for x in lines), lines)
            self.assertEqual(gr.plan_fault_lines(tmp, [p]), [])


if __name__ == "__main__":
    unittest.main()
