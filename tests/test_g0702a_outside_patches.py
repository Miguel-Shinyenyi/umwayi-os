"""G-0702a (e2e36 lines 1186-1425: E36-10): a dirty tree at each restart saved patch outside, outside-2, outside-3 of the same kind, and a saved
patch was refused as a bare `path_refused` with no file named. Fixes: the refusal names the file and the cause; the same dirty state again is
not saved a second time; a dirty file outside the task gets one scope line. Real git for the save, a plain fixture for the refusal."""
from __future__ import annotations

import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.test_g0684c_saved_before_removed import SweepCase
from umwayi import goalpatch, goalrun as gr, goalstate as gs, goalworktree as gwt

LIMITS = "docs-parts/known-limits/G-M0101-T-01.md"


class SameDirtyStateAgain(SweepCase):
    def test_the_same_dirty_state_is_saved_once_and_the_tree_is_made_again_both_times(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        first = gwt.set_aside(self.root, goal, "T-01")
        self.assertEqual(first, "T-01.outside.patch")
        self.bring_back(goal)
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        second = gwt.set_aside(self.root, goal, "T-01")
        self.assertEqual(second, first, "no outside-2 for the same state")
        self.assertEqual(sorted(p.name for p in gs.goal_dir(self.root, goal).glob("T-01.outside*.patch")), [first])
        self.assertFalse((self.wt(goal) / "left.txt").exists(), "the tree was made again clean")

    def test_a_different_dirty_state_is_a_new_patch(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        gwt.set_aside(self.root, goal, "T-01")
        self.bring_back(goal)
        (self.wt(goal) / "left.txt").write_text("other work\n", encoding="utf-8")
        self.assertEqual(gwt.set_aside(self.root, goal, "T-01"), "T-01.outside-2.patch")


class RefusalNamesTheFile(unittest.TestCase):
    def test_path_refused_names_the_file_and_the_cause_and_equals_the_old_word(self):
        with tempfile.TemporaryDirectory() as d:
            wt, patch = Path(d) / "wt", Path(d) / "T-01.outside.patch"
            (Path(d) / "T-01.outside" / "docs-parts" / "known-limits").mkdir(parents=True)
            (Path(d) / "T-01.outside" / LIMITS).write_text("note\n")
            wt.mkdir()
            patch.write_text("")
            n, why = goalpatch.reuse(patch, wt, lambda rel: False)
            self.assertEqual((n, why), (0, "path_refused"))
            self.assertEqual((why.path, why.cause), (LIMITS, goalpatch.CAUSE_SCOPE))
            self.assertEqual(gr._FixRun.refused_file(why), f": {LIMITS}, {goalpatch.CAUSE_SCOPE}")
            self.assertEqual(gr._FixRun.refused_file("no_match"), "")


class ScopeNote(unittest.TestCase):
    def test_a_dirty_file_outside_the_task_gets_one_scope_line(self):
        run = object.__new__(gr._FixRun)
        run.goal, run.task, run.own = "G-0001", "T-01", ()
        run.packet = types.SimpleNamespace(files=("umwayi/a.py",))
        run.said = []
        run.say = run.said.append
        run.keep_why = lambda lines: None
        run.scope_note([("M", "umwayi/a.py"), ("??", LIMITS)], "T-01.outside.patch")
        self.assertEqual(run.said, [f"Goal G-0001 task T-01: scope: file {LIMITS} is outside the task. "
                                    "Kept only as evidence in T-01.outside.patch; not put back into the tree."])


if __name__ == "__main__":
    unittest.main()
