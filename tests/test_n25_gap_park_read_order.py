"""N25 (Q-1905, Q-1910). A: gap rows were parked `gap_goal_halted` after about 10 minutes over 8 passes while the run only waited for the checks of its own
pull request (e2e55 Q-M0627, Q-M0628, Q-M0592). B: a goal that only reads a doc or test waited for the goal that changes it (G-M0200, G-M0213).
Real code in planted roots (the Deadlock fixture); the logbook view and the file reads are the only stand-ins."""
import unittest
from types import SimpleNamespace as NS
from unittest import mock

from tests.test_g0641_gap_deadlock import Deadlock
from tests.test_g0666d_gap_deadlock import T0
from tests.test_g0672o_order import view, packets
from umwayi import gapfeed, goal as gl, goalfiles, taskqueue


class Park(Deadlock):
    def sweep(self, now):
        said = []
        gl.park_stale_rows(gl.make_ctx(self.root, out=said.append, now=now))
        return said

    def halted_row(self):
        goal = self.new_wait()
        taskqueue.add_row(self.root, "task", gapfeed.title(goal, "T-01", "fix_cap"), "x", self.when, True)
        return goal

    def run_passes(self, n, review, start=0):
        said = []
        with mock.patch.object(gl, "_in_review", return_value=review, create=True):
            for i in range(start, start + n):
                said += self.sweep(T0 + i * 70)
        return said

    def test_passes_while_a_pull_request_waits_for_its_checks_do_not_park_the_row(self):
        self.halted_row()
        said = self.run_passes(30, [("G-0900", "T-01")])
        self.assertEqual(gapfeed.open_count(self.root), 1, said)
        self.assertEqual(len([s for s in said if s.startswith("Gap rows wait with no count")]), 1, said)

    def test_the_count_starts_again_when_no_pull_request_waits(self):
        self.halted_row()
        self.run_passes(30, [("G-0900", "T-01")])
        said = self.run_passes(4, [], start=30)
        self.assertEqual(gapfeed.open_count(self.root), 1, said)
        said = self.run_passes(gapfeed.PASSES_BEFORE_PARK + 2, [], start=34)
        self.assertEqual(gapfeed.open_count(self.root), 0, said)
        self.assertIn("gap_goal_halted", " ".join(said))

    def test_with_no_pull_request_the_row_is_parked_as_before(self):
        self.halted_row()
        said = self.run_passes(gapfeed.PASSES_BEFORE_PARK + 2, [])
        self.assertEqual(gapfeed.open_count(self.root), 0, said)

    def test_in_review_reads_the_view_of_goals_that_are_not_stopped(self):
        views = {"G-1": NS(stopped=None, tasks={"T-01": NS(state="in review"), "T-02": NS(state="queued")}),
                 "G-2": NS(stopped="stopped", tasks={"T-01": NS(state="in review")})}
        with mock.patch.object(gl.gs, "view", return_value=views):
            self.assertEqual(gl._in_review(NS(root="/r")), [("G-1", "T-01")])


class Beside(unittest.TestCase):
    def order(self, views, table, root="/nowhere"):
        a, b = packets(table)
        with a, b:
            return goalfiles.order_map(root, views)

    def test_a_goal_that_only_reads_a_doc_another_goal_changes_does_not_wait(self):
        views = {"G-0001": view("queued"), "G-0002": view("queued")}
        table = {("G-0001", "T-01"): (["ui/page.py"], ["docs/enforce-audit-design.md", "tests/goal/test_goal_loop.py"]),
                 ("G-0002", "T-01"): (["docs/enforce-audit-design.md", "tests/goal/test_goal_loop.py"], [])}
        self.assertEqual(self.order(views, table), {})
        sk = {}
        a, b = packets(table)
        with a, b:
            goalfiles.order_map("/nowhere", views, skipped=sk)
        self.assertEqual(sk["G-0001"][0], "G-0002")

    def test_a_context_file_of_code_still_orders_and_the_old_test_stands(self):
        views = {"G-0001": view("queued"), "G-0002": view("queued")}
        table = {("G-0001", "T-01"): (["ui/page.py"], ["umwayi/core.py"]), ("G-0002", "T-01"): (["umwayi/core.py"], [])}
        self.assertEqual(self.order(views, table), {"G-0001": ("G-0002", ["umwayi/core.py"])})

    def test_next_runnable_starts_the_reader_and_says_so_once(self):
        said, skipped = [], set()
        ctx = NS(root="/r", say=said.append)

        def fake(root, views=None, skipped=None):
            skipped["G-0001"] = ("G-0002", ["docs/x.md"])
            return {}
        with mock.patch.object(gl.gs, "list_goals", return_value=["G-0001", "G-0002"]), \
                mock.patch.object(gl.gs, "read_goal", return_value={"approved": True, "stopped": False}), \
                mock.patch.object(gl.gr, "queued_candidates", return_value=["T-01"]), \
                mock.patch.object(gl.gs, "task_free", return_value=True), \
                mock.patch.object(gl.gr, "budget_block", return_value=None), \
                mock.patch.object(gl.gr, "task_budget_spent", return_value=False), \
                mock.patch.object(goalfiles, "order_map", fake):
            self.assertEqual(gl._next_runnable(ctx, None, skipped), ("G-0001", "T-01"))
            gl._next_runnable(ctx, None, skipped)
        self.assertEqual(len([s for s in said if s.startswith("Order: goal G-0001 starts beside goal G-0002")]), 1, said)

