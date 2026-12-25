"""G-0677t: ready goals that wait on files are parked, not counted ready (e2e32 `9 of at most 3 ready`), the reason is said once, and a
judge that changes its verdict after a recheck gets one line that names the verdict that counts. Fakes only."""
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from deploy import judgecache
from umwayi import goalloop, panel


class FileStuck(unittest.TestCase):
    def ctx(self):
        return SimpleNamespace(root="/nonexistent")

    def patched(self, hit):
        return mock.patch.multiple(
            goalloop,
            gs=mock.Mock(list_goals=lambda r: ["G-1", "G-2"], read_goal=lambda r, n: {"approved": True, "stopped": False}),
            gr=mock.Mock(next_queued=lambda r, n: "T-01"),
            goalfiles=mock.Mock(busy_files=lambda r, g: [("a.py", "G-9", "T-01")], conflict=lambda *a: hit, earlier_conflict=lambda *a: None))

    def test_a_goal_with_a_files_overlap_is_stuck(self):
        with self.patched(("G-9", "T-01", ["a.py"])):
            stuck = goalloop._file_stuck(self.ctx())
        self.assertEqual(sorted(stuck), ["G-1", "G-2"])
        self.assertEqual(stuck["G-1"], ("T-01", "G-9", "T-01", ["a.py"]))

    def test_no_overlap_is_nothing_stuck(self):
        with self.patched(None):
            self.assertEqual(goalloop._file_stuck(self.ctx()), {})

    def test_the_line_names_the_holder_and_says_it_is_not_counted(self):
        line = goalloop._stuck_line({"G-1": ("T-01", "G-9", "T-01", ["a.py"])})
        self.assertIn("1 ready goal wait on files, not counted ready so planning goes on", line)
        self.assertIn("goal G-1 on goal G-9 (a.py)", line)

    def test_a_read_fault_reads_as_nothing_stuck(self):
        with mock.patch.object(goalloop.gs, "list_goals", side_effect=goalloop.UmwayiError("x")):
            self.assertEqual(goalloop._file_stuck(self.ctx()), {})


class ChangedVerdict(unittest.TestCase):
    def test_a_changed_verdict_names_the_one_that_counts(self):
        before, after = panel.Verdict("reject", ("docs_missing",), "x"), panel.Verdict("accept", ("ok",), "y")
        line = judgecache.changed_line("u-codex", "the plan of goal G-1", before, after)
        self.assertIn("from reject docs_missing to accept ok", line)
        self.assertIn("the accept counts", line)

    def test_the_same_verdict_or_no_earlier_one_says_nothing(self):
        v = panel.Verdict("accept", ("ok",), "y")
        self.assertEqual(judgecache.changed_line("a", "s", v, v), "")
        self.assertEqual(judgecache.changed_line("a", "s", None, v), "")

    def test_peek_counts_no_reuse(self):
        with tempfile.TemporaryDirectory() as root, mock.patch("deploy.judgecache.judgeslice") as sl:
            sl._read.return_value = {"slice": "s1"}
            k = judgecache.plan_key("a", "s", "q", "d")
            judgecache.put(root, k, panel.Verdict("reject", ("scope",), "x"))
            n = judgecache.reused()
            got = judgecache.peek(root, k)
            self.assertEqual(got.verdict, "reject")
            self.assertEqual(judgecache.reused(), n)


if __name__ == "__main__":
    unittest.main()
