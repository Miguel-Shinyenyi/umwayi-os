"""G-0677s (RB5, FLOW 8): the row batch of goal creation and the absorb of a project with code and no README. Fakes only."""
import tempfile
import threading
import unittest
from pathlib import Path

from deploy import absorb
from umwayi import rowpass


class BatchTests(unittest.TestCase):
    FILES = {"A": {"x.py"}, "B": {"y.py"}, "C": {"x.py", "z.py"}, "D": set(), "E": {"w.py"}}

    def test_takes_rows_that_share_no_file_up_to_cap(self):
        taken, waiting = rowpass.batch(list("ABCDE"), self.FILES.get, 3)
        self.assertEqual(taken, ["A", "B", "D"])
        self.assertEqual(waiting, ["C", "E"])

    def test_shared_file_waits_and_busy_files_block(self):
        taken, waiting = rowpass.batch(list("ABCE"), self.FILES.get, 9, busy={"y.py"})
        self.assertEqual((taken, waiting), (["A", "E"], ["B", "C"]))

    def test_unreadable_row_waits_and_bad_cap_is_one(self):
        def bad(row):
            raise OSError("no")
        self.assertEqual(rowpass.batch(["A"], bad, 3), ([], ["A"]))
        self.assertEqual(rowpass.batch(list("AB"), self.FILES.get, 0)[0], ["A"])

    def test_pass_line_is_fixed(self):
        self.assertEqual(rowpass.pass_line(["A", "B"], ["C"]), "Goal creation pass: took 2 row(s), 1 waiting.")

    def test_run_batch_is_bounded_and_isolates_failures(self):
        live, peak, lock = [0], [0], threading.Lock()

        def work(row):
            with lock:
                live[0] += 1
                peak[0] = max(peak[0], live[0])
            try:
                if row == "B":
                    raise ValueError("secret text")
                return row.lower()
            finally:
                with lock:
                    live[0] -= 1
        out = rowpass.run_batch(list("ABCD"), work, 2)
        self.assertEqual(out, [("A", "a", ""), ("B", None, "ValueError"), ("C", "c", ""), ("D", "d", "")])
        self.assertLessEqual(peak[0], 2)
        self.assertEqual(rowpass.run_batch([], work, 2), [])


def _record(root):
    return {"areas": [{"area": "src", "files": [{"path": "src/a.py", "lang": "py", "lines": 30}]}]}


class AbsorbDueTests(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.root = Path(self._d.name)

    def tearDown(self):
        self._d.cleanup()

    def test_readme_starts_with_its_line(self):
        (self.root / "README.md").write_text("# P\n")
        self.assertEqual(absorb.due(self.root), (True, absorb.LINE_WHY % absorb.WHY_README))

    def test_code_without_readme_starts_and_says_why(self):
        (self.root / "src").mkdir()
        (self.root / "src" / "a.py").write_text("x = 1\n")
        self.assertEqual(absorb.due(self.root), (True, absorb.LINE_WHY % absorb.WHY_CODE))

    def test_vendor_code_and_empty_folder_do_not_start(self):
        self.assertEqual(absorb.due(self.root), (False, ""))
        (self.root / "node_modules").mkdir()
        (self.root / "node_modules" / "a.js").write_text("1\n")
        self.assertEqual(absorb.due(self.root), (False, ""))

    def test_main_goal_is_never_overwritten(self):
        (self.root / "README.md").write_text("# P\n")
        (self.root / "main-goal.md").write_text("mine\n")
        self.assertEqual(absorb.due(self.root), (False, ""))
        said = []
        res = absorb.absorb_if_due(self.root, out=said.append, build=_record)
        self.assertEqual((res["ok"], said), (False, []))
        self.assertEqual((self.root / "main-goal.md").read_text(), "mine\n")

    def test_draft_without_readme_uses_the_code_map(self):
        (self.root / "a.py").write_text("x = 1\n")
        said = []
        res = absorb.absorb_if_due(self.root, today="2026-12-25", out=said.append, build=_record)
        self.assertTrue(res["ok"] and res["draft"])
        self.assertEqual(said[0], absorb.LINE_WHY % absorb.WHY_CODE)
        text = (self.root / "main-goal.draft.md").read_text() if (self.root / "main-goal.draft.md").exists() else None
        if text is None:
            from deploy import maingoal
            text = (self.root / maingoal.DRAFT_FILE).read_text()
        self.assertIn("No README.md was found. The code map shows these areas: src (1 files).", text)
        self.assertIn("## Refactor", text)


if __name__ == "__main__":
    unittest.main()
