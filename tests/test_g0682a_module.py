"""G-0682a: the current module moves up to the next module when the current one is done (temp roots only)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from deploy import maingoal  # noqa: E402
from umwayi import goaltree  # noqa: E402

GOAL = ("# Shop\n\nA shop.\n\n## Where this ends\n\nIt sells.\n\n## Current module\n\nStore base\n\n"
        "## Shop front\n\nThe front.\nDepends on: Store base\n\n## Store base\n\nThe core.\n\n## Till\n\nThe till.\n")


def _tree(root, module, done=True):
    tree = goaltree.new_tree(module, module, "aim " * 3, ["src"], "2026-12-25")
    tree = goaltree.add_child(tree, "1", "Leaf", "aim " * 3, ["src"])
    if done:
        for state in ("vetted", "queued", "building", "done"):
            tree = goaltree.set_state(tree, "1.1", state)
    goaltree.write(root, tree)


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "main-goal.md").write_text(GOAL, encoding="utf-8")
        self.lines = []

    def run_advance(self):
        return maingoal.advance_module(self.root, "2026-12-25", out=self.lines.append)

    def current(self):
        return maingoal.current_module((self.root / "main-goal.md").read_text(encoding="utf-8"))


class Order(Case):
    def test_declared_depends_comes_first(self):
        self.assertEqual(maingoal.module_order(GOAL), ["Store base", "Shop front", "Till"])

    def test_listing_order_without_declaration(self):
        text = GOAL.replace("\nDepends on: Store base", "")
        self.assertEqual(maingoal.module_order(text), ["Shop front", "Store base", "Till"])

    def test_cycle_keeps_listing_order(self):
        """The modules in the cycle keep their listing order; a module that rests on nothing is ready first."""
        text = GOAL.replace("The core.", "The core.\nDepends on: Shop front")
        self.assertEqual(maingoal.module_order(text), ["Till", "Shop front", "Store base"])

    def test_import_order_of_existing_files(self):
        (self.root / "a.py").write_text("import b\n", encoding="utf-8")
        (self.root / "b.py").write_text("x = 1\n", encoding="utf-8")
        text = GOAL.replace("\nDepends on: Store base", "").replace("The front.", "The front `a.py`.").replace("The core.", "The core `b.py`.")
        self.assertEqual(maingoal.module_order(text, self.root), ["Store base", "Shop front", "Till"])

    def test_agreed_parts_are_not_modules(self):
        text = GOAL + "\n## Agreed 2026-12-25\n\nModule: Till\n"
        self.assertEqual(maingoal.module_order(text), ["Store base", "Shop front", "Till"])


class Advance(Case):
    def test_moves_when_done_with_backup(self):
        _tree(self.root, "Store base")
        found = self.run_advance()
        self.assertEqual(found["word"], "advanced")
        self.assertEqual(self.current(), "Shop front")
        self.assertEqual(len(list((self.root / ".umwayi" / "backup").glob("*-main-goal.md"))), 1)
        self.assertIsNone(goaltree.read(self.root))
        self.assertEqual(self.lines[0].split(" (backup")[0], "Main goal: module Store base is done. The current module is now Shop front")

    def test_open_leaf_stays(self):
        _tree(self.root, "Store base", done=False)
        self.assertEqual(self.run_advance()["word"], "open")
        self.assertEqual(self.current(), "Store base")
        self.assertFalse((self.root / ".umwayi" / "backup").exists() and list((self.root / ".umwayi" / "backup").glob("*-main-goal.md")))

    def test_no_tree_stays(self):
        self.assertEqual(self.run_advance()["word"], "open")

    def test_open_task_row_of_module_stays(self):
        from umwayi import taskqueue
        _tree(self.root, "Store base")
        taskqueue.add(self.root, "task", "Store base: more work", "x", "2026-12-25")
        self.assertEqual(self.run_advance()["word"], "open")
        self.assertEqual(self.current(), "Store base")

    def test_final_module_has_fixed_line(self):
        (self.root / "main-goal.md").write_text(GOAL.replace("\nStore base\n\n## Shop", "\nTill\n\n## Shop", 1), encoding="utf-8")
        _tree(self.root, "Till")
        found = self.run_advance()
        self.assertEqual(found["word"], "final")
        self.assertEqual(self.lines, [maingoal.ADVANCE_LINES["final"] % "Till"])
        self.assertEqual(self.current(), "Till")

    def test_grow_due_advances_before_growing(self):
        _tree(self.root, "Store base")
        out = []
        found = maingoal.grow_due(self.root, when="2026-12-25", out=out.append, guides=["a"], panel=["a", "b", "c"])
        self.assertEqual(found["word"], "advanced")
        self.assertEqual(self.current(), "Shop front")

    def _close_row(self):
        from umwayi import taskqueue
        row = taskqueue.add(self.root, "task", "Store base: built", "x", "2026-12-25")
        taskqueue.close(self.root, row.id, "2026-12-25", "merged")

    def test_removed_tree_with_closed_rows_still_advances(self):
        self._close_row()
        found = self.run_advance()
        self.assertEqual(found["word"], "advanced")
        self.assertEqual(self.current(), "Shop front")

    def test_module_never_grown_stays_the_one_to_grow(self):
        self.assertEqual(self.run_advance()["word"], "open")
        self.assertEqual(self.current(), "Store base")

    def test_grow_due_advances_with_a_removed_tree(self):
        self._close_row()
        found = maingoal.grow_due(self.root, when="2026-12-25", out=self.lines.append, make_tree=True)
        self.assertEqual(found["word"], "advanced")
        self.assertEqual(self.current(), "Shop front")

    def test_recorded_path_advances(self):
        from unittest import mock
        _tree(self.root, "Store base")
        with mock.patch("umwayi.growtools.save_asks_allowed", return_value=(True, None)), \
                mock.patch("umwayi.growtools.check_save_dir", return_value=None):
                found = maingoal._grow_due_recorded(self.root, when="2026-12-25", out=self.lines.append, save_dir="saved-asks")
        self.assertEqual(found["word"], "advanced")
        self.assertEqual(self.current(), "Shop front")

    def test_recorded_path_open_leaf_does_not_move(self):
        from unittest import mock
        _tree(self.root, "Store base", done=False)
        with mock.patch("umwayi.growtools.save_asks_allowed", return_value=(True, None)), \
                mock.patch("umwayi.growtools.check_save_dir", return_value=None):
            maingoal._grow_due_recorded(self.root, when="2026-12-25", out=self.lines.append, save_dir="saved-asks")
        self.assertEqual(self.current(), "Store base")


if __name__ == "__main__":
    unittest.main()
