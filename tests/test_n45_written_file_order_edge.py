"""N45 (guide note, row G-0423, note 2): `reference_only` (docs, tests, .md, .txt, .rst) takes a CONTEXT file out of the order edge. A file a task
WRITES (its plan files) is never reference only: two goals that write one test or one doc still share it, so they build one after the other.
A confirm test: it pins what the code already does."""
import unittest
from unittest import mock

from tests.test_g0672o_order import packets, view
from umwayi import goalfiles, goalstate as gs

WROTE = ["tests/foo_test.py", "docs/x.md", "notes/plan.txt", "notes/more.rst"]  # docs-parts/ is shared by right: no conflict by design


class WrittenFiles(unittest.TestCase):
    def two(self, a_files, a_ctx, b_files, b_ctx):
        views = {"G-0001": view("queued"), "G-0002": view("queued")}
        return views, {("G-0001", "T-01"): (a_files, a_ctx), ("G-0002", "T-01"): (b_files, b_ctx)}

    def conflict(self, table, views):
        """The task of the later goal against the earlier one: the start rule."""
        a, b = packets(table)
        with a, b, mock.patch.object(gs, "view", return_value=views):
            return goalfiles.earlier_conflict("/nowhere", "G-0002", "T-01")

    def test_both_goals_write_the_same_test_and_doc_so_the_later_one_waits(self):
        views, table = self.two(WROTE, [], WROTE, [])
        got = self.conflict(table, views)
        self.assertEqual(got[0], "G-0001")
        self.assertEqual(got[2], sorted(WROTE)[:goalfiles.MAX_NAMED])

    def test_each_written_kind_alone_is_a_conflict(self):
        for f in WROTE:
            views, table = self.two([f], [], [f], [])
            self.assertIsNotNone(self.conflict(table, views), f)

    def test_the_plan_time_view_names_the_shared_written_test(self):
        views, table = self.two(["tests/foo_test.py"], [], ["tests/foo_test.py"], [])
        a, b = packets(table)
        with a, b:
            self.assertEqual(goalfiles.plan_overlap_of("/nowhere", "G-0002", {"tests/foo_test.py"}, views),
                             [("G-0001", ["tests/foo_test.py"])])

    def test_a_goal_that_only_reads_the_doc_has_no_conflict_and_no_order(self):
        views, table = self.two(["docs/x.md", "tests/foo_test.py"], [], ["umwayi/b.py"], ["docs/x.md", "tests/foo_test.py"])
        self.assertIsNone(self.conflict(table, views))
        a, b = packets(table)
        sk = {}
        with a, b:
            self.assertEqual(goalfiles.order_map("/nowhere", views, skipped=sk), {})
        self.assertEqual(sk["G-0002"][0], "G-0001")

    def test_a_doc_that_the_later_goal_lists_as_context_and_also_writes_is_a_write(self):
        views, table = self.two(["docs/x.md"], [], ["umwayi/b.py", "docs/x.md"], ["docs/x.md"])
        self.assertIsNotNone(self.conflict(table, views))

    def test_a_written_code_file_that_another_goal_reads_still_orders(self):
        views, table = self.two(["umwayi/core.py"], [], ["ui/page.py"], ["umwayi/core.py"])
        a, b = packets(table)
        with a, b:
            self.assertEqual(goalfiles.order_map("/nowhere", views), {"G-0002": ("G-0001", ["umwayi/core.py"])})

    def test_reference_only_is_for_context_paths_and_the_plan_files_never_use_it(self):
        self.assertTrue(goalfiles.reference_only("docs/x.md"))
        self.assertTrue(goalfiles.reference_only("tests/foo_test.py"))
        self.assertFalse(goalfiles.reference_only("umwayi/core.py"))
        views, table = self.two(["docs/x.md"], [], ["docs/x.md"], [])
        a, b = packets(table)
        with a, b:
            _r, writes, refs = goalfiles._reads_and_writes("/nowhere", "G-0001", views["G-0001"])
        self.assertEqual((writes, refs), ({"docs/x.md"}, set()))


if __name__ == "__main__":
    unittest.main()
