"""G-0684c (guide row G-0395 asks 6 and 7): nothing unsaved is cleared or removed.

Ask 6: `deploy.maingoal.advance_module` writes the backup of main-goal.md and reads it back before the rewrite, refuses with one
fixed line when it cannot, refuses while a task tree holds unsaved changes, and its prune of old backups keeps the newest.
Ask 7: `goalgit.remove_idle`, `goalworktree.set_aside` and `goalrun.sweep_idle` remove only a tree that is clean or saved, that is
the task's own, whose task is not running and whose lock is held by the sweep. Real git, real worktrees, temp roots only."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from deploy import maingoal
from tests.goal import runsupport as rs
from tests.goal import test_worktree_cleanup as wc
from tests.test_g0682a_module import GOAL, _tree
from umwayi import goalgit as gg, goalrun as gr, goalstate as gs, goalworktree as gwt, goaltree, growtools

FIXED_REFUSED = maingoal.ADVANCE_LINES["refused"]


class Advance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "main-goal.md").write_text(GOAL, encoding="utf-8")
        _tree(self.root, "Store base")
        self.lines = []

    def run_advance(self):
        return maingoal.advance_module(self.root, "2026-12-26", out=self.lines.append)

    def goal_text(self):
        return (self.root / "main-goal.md").read_text(encoding="utf-8")

    def test_the_backup_is_written_and_equal_before_the_rewrite(self):
        seen = {}
        real = growtools.fresh_backup_and_reset

        def spy(base, when, stamp=None):  # the step just before the rewrite
            kept = list((self.root / ".umwayi" / "backup").glob("*-main-goal.md"))
            seen["backups"] = [p.read_bytes() for p in kept]
            seen["file"] = self.goal_text()
            return real(base, when, stamp=stamp)
        with mock.patch.object(growtools, "fresh_backup_and_reset", spy):
            self.assertEqual(self.run_advance()["word"], "advanced")
        self.assertEqual(seen["backups"], [GOAL.encode("utf-8")])
        self.assertEqual(seen["file"], GOAL)  # not yet rewritten
        self.assertNotEqual(self.goal_text(), GOAL)

    def test_a_backup_that_cannot_be_written_stops_the_rewrite(self):
        with mock.patch.object(Path, "write_bytes", side_effect=PermissionError("no")):
            found = self.run_advance()
        self.assertEqual(found["word"], "refused")
        self.assertEqual(self.lines, [FIXED_REFUSED % "the backup could not be written"])
        self.assertEqual(self.goal_text(), GOAL)
        self.assertIsNotNone(goaltree.read(self.root), "the tree is not cleared")

    def test_a_backup_that_does_not_match_stops_the_rewrite(self):
        real = Path.write_bytes

        def short(path, data):
            return real(path, data[:-1])
        with mock.patch.object(Path, "write_bytes", short):
            found = self.run_advance()
        self.assertEqual(found["word"], "refused")
        self.assertEqual(self.lines, [FIXED_REFUSED % "the backup does not match"])
        self.assertEqual(self.goal_text(), GOAL)
        self.assertIsNotNone(goaltree.read(self.root))

    def test_a_tree_backup_that_does_not_match_stops_the_clear(self):
        real = Path.write_bytes

        def short(path, data):
            return real(path, data[:-1] if path.name.endswith("goal-tree.json") else data)
        with mock.patch.object(Path, "write_bytes", short):
            found = self.run_advance()
        self.assertEqual(found["word"], "refused")
        self.assertEqual(self.goal_text(), GOAL)
        self.assertIsNotNone(goaltree.read(self.root), "the tree stays")

    def test_an_open_task_row_of_the_module_stops_the_move(self):
        from umwayi import taskqueue
        taskqueue.add(self.root, "task", "Store base: more work", "x", "2026-12-26")
        self.assertEqual(self.run_advance()["word"], "open")
        self.assertEqual(self.goal_text(), GOAL)
        self.assertIsNotNone(goaltree.read(self.root))

    def test_a_busy_tree_node_stops_the_clear(self):
        _tree(self.root, "Store base", done=False)  # the leaf is not done: its work is not merged
        self.assertEqual(self.run_advance()["word"], "open")  # a leaf that is not done is open work
        self.assertEqual(self.goal_text(), GOAL)
        self.assertIsNotNone(goaltree.read(self.root))

    def backups(self):
        folder = self.root / ".umwayi" / "backup"
        return sorted(p.name for p in folder.glob("*-main-goal.md"))

    def test_the_prune_keeps_ten_never_the_one_just_written_and_never_a_stranger(self):
        folder = self.root / ".umwayi" / "backup"
        folder.mkdir(parents=True)
        olds = [f"2099{m:02d}01T000000Z-main-goal.md" for m in range(1, 13)]  # all newer than now: the new file sorts first
        strangers = ["notes-main-goal.md", "zzz-main-goal.md", "20990101T000000Z-goal-tree.json", "20000101T000000Z-main-goal.md.bak"]
        for name in olds + strangers:
            (folder / name).write_text("old\n", encoding="utf-8")
        (folder / "20000101T000000Z-main-goal.md.d").mkdir()
        found = self.run_advance()
        self.assertEqual(found["word"], "advanced")
        new = found["line"].rsplit("(backup ", 1)[1].rstrip(").")
        left = self.backups()
        self.assertIn(new, left, "the backup just written stays")
        stamped = [n for n in left if maingoal._BACKUP_NAME.fullmatch(n)]
        self.assertEqual(len(stamped), maingoal.MODULE_BACKUP_KEEP + 1, "the ten newest and the one just written")
        self.assertTrue(set(olds[-maingoal.MODULE_BACKUP_KEEP:]) <= set(left), "the newest old ones stay")
        self.assertFalse({olds[0], olds[1]} & set(left))
        for name in strangers:
            self.assertTrue((folder / name).exists(), name)
        self.assertTrue((folder / "20000101T000000Z-main-goal.md.d").is_dir())

    def test_the_prune_deletes_the_oldest_when_the_new_one_is_newest(self):
        folder = self.root / ".umwayi" / "backup"
        folder.mkdir(parents=True)
        olds = [f"2020{m:02d}01T000000Z-main-goal.md" for m in range(1, 13)]
        for name in olds:
            (folder / name).write_text("old\n", encoding="utf-8")
        self.assertEqual(self.run_advance()["word"], "advanced")
        left = self.backups()
        self.assertEqual(len(left), maingoal.MODULE_BACKUP_KEEP)
        self.assertEqual(left[:-1], olds[-(maingoal.MODULE_BACKUP_KEEP - 1):])
        self.assertNotIn(olds[0], left)


class AdvanceWithTrees(wc.CleanupCase):
    """A real git root with a task tree: unsaved work in it stops the clear."""

    def setUp(self):
        super().setUp()
        (self.root / "main-goal.md").write_text(GOAL, encoding="utf-8")
        _tree(self.root, "Store base")
        self.lines = []

    def run_advance(self):
        return maingoal.advance_module(self.root, "2026-12-26", out=self.lines.append)

    def test_a_task_tree_with_unsaved_changes_is_not_cleared_and_a_clean_one_does_not_stop_it(self):
        goal = self.reviewed()
        self.bring_back(goal)
        (self.wt(goal) / "unsaved.txt").write_text("work\n", encoding="utf-8")
        found = self.run_advance()
        self.assertEqual(found["word"], "refused")
        self.assertEqual(self.lines, [FIXED_REFUSED % "a task tree holds unsaved changes"])
        self.assertEqual((self.root / "main-goal.md").read_text(encoding="utf-8"), GOAL)
        self.assertIsNotNone(goaltree.read(self.root))
        self.assertTrue((self.wt(goal) / "unsaved.txt").exists())
        (self.wt(goal) / "unsaved.txt").unlink()
        self.assertEqual(self.run_advance()["word"], "advanced")  # the same tree, clean: it does not hold the move


class SweepCase(wc.CleanupCase):
    def idle(self, state="failed", reason="scope"):
        goal = self.reviewed()
        self.bring_back(goal)
        self.set_state(goal, state, reason)
        return goal

    def commit_in(self, goal, name="x.txt"):
        (self.wt(goal) / name).write_text("c\n", encoding="utf-8")
        rs.git(self.wt(goal), "add", name)
        rs.git(self.wt(goal), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "c")


class SavedThenRemoved(SweepCase):
    def test_unsaved_changes_are_saved_first_then_the_tree_is_removed_and_they_apply_again(self):
        goal = self.idle()
        tracked = next(p for p in rs.git(self.wt(goal), "ls-files").splitlines() if p.endswith(".py"))
        with open(self.wt(goal) / tracked, "a", encoding="utf-8") as f:
            f.write("saved_line = 1\n")
        (self.wt(goal) / "new" / "left.txt").parent.mkdir()
        (self.wt(goal) / "new" / "left.txt").write_text("work\n", encoding="utf-8")
        order = []
        real = gwt.shutil.rmtree

        def watch(path, *a, **k):
            folder = gs.goal_dir(self.root, goal)
            # the exact folder, not a glob: `T-01.outside*` also matches the .patch file and glob order is not fixed on Linux
            order.append(("patch" if list(folder.glob("T-01.outside*.patch")) else "none",
                          (folder / "T-01.outside" / "new" / "left.txt").exists()))
            return real(path, *a, **k)
        with mock.patch.object(gwt.shutil, "rmtree", watch):
            self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "saved")])
        self.assertEqual(order, [("patch", True)], "the patch and the untracked file existed before the removal")
        self.assertFalse(self.wt(goal).exists())
        folder = gs.goal_dir(self.root, goal)
        patch = next(folder.glob("T-01.outside*.patch"))
        self.assertEqual((folder / "T-01.outside" / "new" / "left.txt").read_text(encoding="utf-8"), "work\n")
        gg.make_fix(self.root, self.branch(goal))
        rs.git(self.wt(goal), "apply", "--check", str(patch))
        rs.git(self.wt(goal), "apply", str(patch))
        self.assertIn("saved_line = 1", (self.wt(goal) / tracked).read_text(encoding="utf-8"))

    def test_the_save_runs_while_the_task_lock_is_held(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        real, held = gwt.set_aside, []

        def spy(root, g, t):
            held.append(not gs.task_free(root, g, t))
            return real(root, g, t)
        with mock.patch.object(gwt, "set_aside", spy):
            self.assertEqual(gr.sweep_idle(self.root), [(goal, "T-01", "saved")])
        self.assertEqual(held, [True])

    def test_a_save_that_fails_leaves_the_tree_as_it_is(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        with mock.patch.object(gwt.fsutil, "atomic_write", side_effect=PermissionError("read only")):
            self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertEqual((self.wt(goal) / "left.txt").read_text(encoding="utf-8"), "work\n")
        self.assertFalse(list(gs.goal_dir(self.root, goal).glob("T-01.outside*.patch")))

    def test_a_save_read_back_that_differs_leaves_the_tree_as_it_is(self):
        goal = self.idle()
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        real = gwt.fsutil.atomic_write

        def short(path, data, mode=0o600):
            return real(path, data[:-1], mode)  # a copy that is a byte short, the same kind of failure a full disk gives
        with mock.patch.object(gwt.fsutil, "atomic_write", short):
            self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertTrue((self.wt(goal) / "left.txt").exists())


class NeverRemoved(SweepCase):
    def test_a_tree_on_another_goals_branch_is_never_removed_clean_or_dirty(self):
        goal = self.idle()
        rs.git(self.wt(goal), "checkout", "-q", "-b", "umwayi/g-0999-t-01")
        self.assertEqual(gg.remove_idle(self.root, goal, "T-01").removed, False)
        self.assertEqual(gr.sweep_idle(self.root), [])
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertEqual(gwt.set_aside(self.root, goal, "T-01"), "")
        self.assertTrue((self.wt(goal) / "left.txt").exists())
        self.assertEqual(rs.git(self.wt(goal), "rev-parse", "--abbrev-ref", "HEAD"), "umwayi/g-0999-t-01")

    def test_a_running_task_is_never_removed_even_when_clean(self):
        goal = self.idle("running", "start")
        self.assertEqual(gr.sweep_idle(self.root), [])
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertTrue(self.wt(goal).exists())

    def test_a_held_task_lock_is_never_removed(self):
        goal = self.idle()
        with gs.task_lock(self.root, goal, "T-01"):
            self.assertEqual(gr.sweep_idle(self.root), [])
            (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
            self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertTrue(self.wt(goal).exists())

    def test_a_task_that_turned_running_before_the_lock_is_not_removed(self):
        goal = self.idle()
        real = gs.task_free

        def free_then_running(root, g, t):
            ok = real(root, g, t)
            self.set_state(g, "running", "start")  # the state changes between the first look and the lock
            return ok
        with mock.patch.object(gs, "task_free", free_then_running):
            self.assertEqual(gr.sweep_idle(self.root), [])
        self.assertTrue(self.wt(goal).exists())


class DetachedHead(SweepCase):
    def test_a_detached_head_held_by_the_task_branch_is_the_tasks_own(self):
        goal = self.idle()
        rs.git(self.wt(goal), "checkout", "-q", "--detach", "HEAD~1")
        self.assertIsNotNone(gg.own_head(self.root, goal, "T-01", str(self.wt(goal))))
        self.assertTrue(gg.remove_idle(self.root, goal, "T-01").removed)
        self.assertFalse(self.wt(goal).exists())

    def test_a_detached_head_with_a_commit_the_branch_lacks_is_not_the_tasks_own(self):
        goal = self.idle()
        rs.git(self.wt(goal), "checkout", "-q", "--detach")
        self.commit_in(goal)
        self.assertIsNone(gg.own_head(self.root, goal, "T-01", str(self.wt(goal))))
        self.assertFalse(gg.remove_idle(self.root, goal, "T-01").removed)
        self.assertEqual(gr.sweep_idle(self.root), [])
        (self.wt(goal) / "left.txt").write_text("work\n", encoding="utf-8")
        self.assertEqual(gr.sweep_idle(self.root), [], "a patch would lose the commit, so a dirty tree stays too")
        self.assertEqual(gwt.set_aside(self.root, goal, "T-01"), "")
        self.assertTrue(self.wt(goal).exists())


if __name__ == "__main__":
    unittest.main()
