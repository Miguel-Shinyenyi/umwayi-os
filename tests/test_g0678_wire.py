"""G-0678: the row batch is wired into the plan lane fill, and the shadow flow starts absorb through `absorb_if_due`. Fakes only."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import absorb
from umwayi import goal as gl, goalloop, rowpass


class Row:
    def __init__(self, rid, title="plain row"):
        self.id, self.title = rid, title


class St:
    def __init__(self):
        self.lines = []

    def note_once(self, ctx, key, line):
        self.lines.append(line)


class Ctx:
    root = Path("/nowhere")


class RowBatchTests(unittest.TestCase):
    def run_batch(self, rows, files, cap=3, busy=()):
        st = St()
        with mock.patch.object(gl, "_row_goals", return_value={}), \
                mock.patch.object(goalloop.taskqueue, "open_tasks", return_value=rows), \
                mock.patch.object(goalloop.gl.gapfeed, "blocked_by", return_value=0), \
                mock.patch.object(goalloop, "_row_files", side_effect=lambda ctx, r: files[r.id]), \
                mock.patch.object(goalloop.goalfiles, "busy_files", return_value=[(f, "G-1", "T-01") for f in busy]), \
                mock.patch.object(goalloop, "_max_ready_plans", return_value=cap):
            skip = goalloop._row_batch(Ctx(), st, None)
        return skip, st.lines

    def test_rows_sharing_a_file_wait_and_the_line_is_said(self):
        rows = [Row("Q-1"), Row("Q-2"), Row("Q-3")]
        skip, lines = self.run_batch(rows, {"Q-1": {"a.py"}, "Q-2": {"a.py"}, "Q-3": {"b.py"}})
        self.assertEqual(skip, {"Q-2"})
        self.assertEqual(lines, [rowpass.pass_line(["Q-1", "Q-3"], ["Q-2"])])

    def test_cap_and_busy_files_hold_rows_back(self):
        rows = [Row("Q-1"), Row("Q-2"), Row("Q-3")]
        skip, _ = self.run_batch(rows, {"Q-1": {"a.py"}, "Q-2": {"b.py"}, "Q-3": {"c.py"}}, cap=1)
        self.assertEqual(skip, {"Q-2", "Q-3"})
        skip, _ = self.run_batch(rows, {"Q-1": {"a.py"}, "Q-2": {"b.py"}, "Q-3": {"c.py"}}, busy=("a.py",))
        self.assertEqual(skip, {"Q-1"})

    def test_a_fault_holds_nothing_back(self):
        with mock.patch.object(gl, "_row_goals", side_effect=OSError("x")):
            self.assertEqual(goalloop._row_batch(Ctx(), St(), None), set())

    # The real check of `goal._next_row` leaving out the skipped rows is in tests/test_g0679b_close.py (G-0679b).


class AbsorbWireTests(unittest.TestCase):
    def test_shadow_flow_calls_absorb_if_due_with_no_readme(self):
        from deploy import driver
        src = Path(driver.__file__).read_text(encoding="utf-8")
        self.assertIn("absorb.absorb_if_due(self.root", src)
        self.assertNotIn('(self.root / "README.md").is_file():\n                    absorb.absorb(', src)

    def test_never_over_a_main_goal(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "main-goal.md").write_text("x", encoding="utf-8")
            (Path(d) / "README.md").write_text("# a\n", encoding="utf-8")
            said = []
            self.assertFalse(absorb.absorb_if_due(d, today="2026-12-25", out=said.append)["ok"])
            self.assertEqual(said, [])


if __name__ == "__main__":
    unittest.main()
