"""G-0655 (C4): the loops of a run are separate processes. What one prints, the others do not print again (owner list, handled list,
halted line, gate lines); the full approve command is printed, never cut off with `...`. Planted root, fakes only."""
import unittest
from unittest import mock

from tests.test_g0612_owner_list_quiet import Quiet
from umwayi import goal as gl, goalloop, saidmemo, goalstate as gs


class OtherProcess:
    """A second loop process has none of this process's memory: only the file of the run is shared."""

    def __enter__(self):
        goalloop._LAST_SAID.clear()
        goalloop._SAID_BY.clear()
        goalloop._SHARED_SAID.clear()

    def __exit__(self, *a):
        return False


class ProcessesShareOneMemory(Quiet):
    def test_a_second_process_says_unchanged_not_the_whole_list(self):
        self.park()
        first = self.block()
        self.assertEqual(first[0], "Owner list (1):")
        with OtherProcess():
            self.assertEqual(self.block(), ["Owner list: unchanged (1 items)"])
        with OtherProcess():
            self.assertEqual(self.block(), [])

    def test_a_change_is_said_in_full_by_whichever_process_sees_it_first(self):
        self.park()
        self.block()
        self.park()
        with OtherProcess():
            self.assertEqual(self.block()[0], "Owner list (2):")
        with OtherProcess():
            self.assertEqual(self.block(), ["Owner list: unchanged (2 items)"])

    def test_the_digest_is_the_same_in_every_process(self):
        self.assertEqual(saidmemo.digest(["a", "b"]), saidmemo.digest(("a", "b")))
        self.assertNotEqual(saidmemo.digest(["a", "b"]), saidmemo.digest(["a", "c"]))

    def test_a_new_run_starts_clean(self):
        self.park()
        self.block()
        with OtherProcess(), mock.patch.object(saidmemo, "run_id", lambda: "another run"):
            self.assertEqual(self.block()[0], "Owner list (1):")

    def test_a_root_with_no_goals_folder_still_works_from_the_process_dict(self):
        self.assertIsNone(saidmemo.get(self.root / "nowhere", "k"))
        self.assertFalse(saidmemo.put(self.root / "nowhere", "k", ["x", 1, False], 1))

    def test_a_loop_line_said_by_another_process_is_not_said_again(self):
        (self.root / ".umwayi" / "goals").mkdir(parents=True, exist_ok=True)  # the folder the run's memory file lives in
        said = []
        ctx = gl.make_ctx(self.root, out=said.append)
        a = goalloop._State(goalloop.shared_said(ctx.root))
        a.begin()
        a.note(ctx, "Loop: no task can start now.")
        with OtherProcess():
            b = goalloop._State(goalloop.shared_said(ctx.root))
            b.begin()
            b.note(ctx, "Loop: no task can start now.")
            b.note_once(ctx, ("halted", "G-1", "T-01", "failed", "scope"), "Loop: goal G-1 is halted.")
        c_said = []
        with OtherProcess():
            c = goalloop._State(goalloop.shared_said(ctx.root))
            c.begin()
            c.note_once(gl.make_ctx(self.root, out=c_said.append), ("halted", "G-1", "T-01", "failed", "scope"), "Loop: goal G-1 is halted.")
        self.assertEqual(said, ["Loop: no task can start now.", "Loop: goal G-1 is halted."])
        self.assertEqual(c_said, [])


class FullCommand(Quiet):
    def test_the_plan_line_of_the_owner_list_has_the_whole_approve_command(self):
        goal = self.g_start()
        with mock.patch.object(goalloop.needsyou, "enabled", lambda environ=None: False):
            lines = [l for l in goalloop.waiting_for_owner(self.qctx()) if goal in l]
        self.assertEqual(len(lines), 1)
        self.assertNotIn("...", lines[0])
        self.assertIn(gl.APPROVE_COMMAND % goal, lines[0])
        self.assertIn("--task-budget-uu N --goal-budget-uu N", lines[0])


if __name__ == "__main__":
    unittest.main()
