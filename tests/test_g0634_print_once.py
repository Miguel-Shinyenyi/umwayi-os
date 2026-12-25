"""G-0634 (R2): two loops of one process say a line once. Emulates journald rate limiting and CI log folding: one memory per
process, a repeat is dropped. Fakes only."""
import dataclasses
import unittest
from pathlib import Path
from types import SimpleNamespace

from umwayi import goalloop


def ctx_at(root, now, said):
    return SimpleNamespace(root=Path(root), now=now, say=said.append)


class PrintOnceTests(unittest.TestCase):
    def setUp(self):
        goalloop._SAID_BY.clear()
        goalloop._SHARED_SAID.clear()
        self.addCleanup(goalloop._SAID_BY.clear)
        self.addCleanup(goalloop._SHARED_SAID.clear)
        self.said = []
        self.ctx = ctx_at("/r", 1000, self.said)

    def test_two_loops_with_shared_memory_say_a_line_once(self):
        a, b = goalloop._State(goalloop.shared_said("/r")), goalloop._State(goalloop.shared_said("/r"))
        for st in (a, b):
            st.begin()
            st.note(self.ctx, "Loop: no task can start now.")
        self.assertEqual(self.said, ["Loop: no task can start now."])

    def test_a_loop_without_shared_memory_still_says_every_line(self):
        for st in (goalloop._State(), goalloop._State()):
            st.begin()
            st.note(self.ctx, "x")
        self.assertEqual(self.said, ["x", "x"])

    def test_the_line_is_said_again_after_an_hour(self):
        a, b = goalloop._State(goalloop.shared_said("/r")), goalloop._State(goalloop.shared_said("/r"))
        a.begin()
        a.note(self.ctx, "x")
        b.begin()
        b.note(dataclasses.replace(self.ctx, now=1000 + goalloop.OWNER_LIST_AGAIN_S) if dataclasses.is_dataclass(self.ctx)
               else ctx_at("/r", 1000 + goalloop.OWNER_LIST_AGAIN_S, self.said), "x")
        self.assertEqual(self.said, ["x", "x"])

    def test_another_root_has_its_own_memory(self):
        a, b = goalloop._State(goalloop.shared_said("/r")), goalloop._State(goalloop.shared_said("/s"))
        a.begin()
        a.note(self.ctx, "x")
        b.begin()
        b.note(ctx_at("/s", 1000, self.said), "x")
        self.assertEqual(self.said, ["x", "x"])

    def test_ci_lines_are_shared_by_the_said_set(self):
        self.assertIs(goalloop.shared_said("/r"), goalloop.shared_said("/r"))
        self.assertIs(goalloop._State(goalloop.shared_said("/r")).said, goalloop.shared_said("/r"))

    def test_the_budget_mode_note_is_said_once_with_the_owner_list(self):
        note = "the budget mode is open (limits.mode is open in units.yaml): x"
        calls = []
        real_say_block, real_waiting = goalloop._say_block, goalloop.waiting_for_owner
        goalloop._say_block = lambda ctx, st, key, head, items, extra=(), **kw: calls.append((key, tuple(extra)))
        goalloop.waiting_for_owner = lambda ctx: ["goal G-1 task T-01 needs you (ask): a", note]
        goalloop.handled_lines = goalloop.handled_lines
        self.addCleanup(setattr, goalloop, "_say_block", real_say_block)
        self.addCleanup(setattr, goalloop, "waiting_for_owner", real_waiting)
        real_handled = goalloop.handled_lines
        goalloop.handled_lines = lambda ctx: []
        self.addCleanup(setattr, goalloop, "handled_lines", real_handled)
        goalloop._LAST_SAID.clear()
        st = goalloop._State()
        goalloop._say_waiting(self.ctx, st)
        goalloop._say_waiting(self.ctx, st)
        owner = [c for c in calls if c[0] == "owner"]
        self.assertEqual(owner[0][1], (note,))
        self.assertEqual(owner[1][1], ())


if __name__ == "__main__":
    unittest.main()
