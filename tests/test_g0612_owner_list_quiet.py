"""G-0612: the owner list is said only when it changes; the budget note is not an item; a plan the panel has not sent to
the owner is not an owner action while the panel is on; loop lines that skipped a pass are not said again. Planted root."""
import dataclasses
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.test_panel_approves import Case
from umwayi import goal as gl, goalloop, logbook, needsyou, panel, goalstate as gs


class Quiet(Case):
    def setUp(self):
        super().setUp()
        self.said = []
        goalloop._LAST_SAID.clear()
        self.addCleanup(goalloop._LAST_SAID.clear)
        p = mock.patch.object(goalloop, "_open_mode", lambda ctx: True)
        p.start()
        self.addCleanup(p.stop)

    def qctx(self):
        return gl.make_ctx(self.root, out=self.said.append)

    def park(self, reason="dirty"):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", reason, when=self.when, now=self.clock())
        return goal

    def block(self):
        goalloop._say_waiting(self.qctx(), goalloop._State())
        out, self.said[:] = list(self.said), []
        return out


class OwnerList(Quiet):
    def test_same_list_prints_once_then_one_short_line_then_nothing(self):
        self.park()
        first = self.block()
        self.assertEqual(first[0], "Owner list (1):")
        self.assertEqual(self.block(), ["Owner list: unchanged (1 items)"])  # even with a new loop state
        self.assertEqual(self.block(), [])

    def test_the_budget_note_is_not_counted_or_numbered(self):
        self.park()
        first = self.block()
        self.assertEqual(len(first), 3, first)
        self.assertTrue(first[2].startswith("the budget mode is open"))
        self.assertNotIn("2.", first[2][:5])

    def test_a_change_prints_the_list_again(self):
        self.park()
        self.block()
        self.park()
        self.assertEqual(self.block()[0], "Owner list (2):")

    def test_an_hour_later_it_prints_again(self):
        self.park()
        self.block()
        later = dataclasses.replace(self.qctx(), now=self.qctx().now + goalloop.OWNER_LIST_AGAIN_S)
        goalloop._say_waiting(later, goalloop._State())
        self.assertEqual(self.said[0], "Owner list (1):")


class PlanLine(Quiet):
    def plan_goal(self):
        return self.g_start()

    def test_panel_on_a_plan_the_panel_has_not_sent_is_not_an_owner_item(self):
        goal = self.plan_goal()
        with mock.patch.object(needsyou, "enabled", lambda environ=None: True):
            self.assertEqual([l for l in goalloop.waiting_for_owner(self.qctx()) if goal in l], [])
            self.assertEqual(goalloop.handled_lines(self.qctx()), [f"the plan of goal {goal} waits for the panel, which decides first"])

    def test_panel_on_a_plan_sent_to_the_owner_is_listed(self):
        goal = self.plan_goal()
        logbook.append(self.root, panel.vote_entry(self.when, f"the plan of goal {goal}", panel.Roles("g", ("j1", "j2")),
                                                   None, None, 1, "owner (gate_asks)"))
        with mock.patch.object(needsyou, "enabled", lambda environ=None: True):
            got = [l for l in goalloop.waiting_for_owner(self.qctx()) if goal in l]
        self.assertEqual(len(got), 1)

    def test_panel_off_the_owner_is_asked_as_before(self):
        goal = self.plan_goal()
        with mock.patch.object(needsyou, "enabled", lambda environ=None: False):
            got = [l for l in goalloop.waiting_for_owner(self.qctx()) if goal in l]
        self.assertEqual(len(got), 1)
        self.assertIn("umwayi goal approve", got[0])

    def test_an_approved_plan_is_never_listed(self):
        goal = self.g_approved()
        for on in (True, False):
            with mock.patch.object(needsyou, "enabled", lambda environ=None, on=on: on):
                self.assertEqual([l for l in goalloop.waiting_for_owner(self.qctx()) if "the plan of goal" in l], [])


class NoteMemory(unittest.TestCase):
    def test_a_line_that_skipped_one_pass_is_not_said_again(self):
        said = []
        ctx = type("C", (), {"say": staticmethod(said.append)})()
        st = goalloop._State()
        st.begin(); st.note(ctx, "halted A")
        st.begin()  # a pass that noted nothing
        st.begin(); st.note(ctx, "halted A")
        self.assertEqual(said, ["halted A"])

    def test_a_line_gone_for_many_passes_is_said_again(self):
        said = []
        ctx = type("C", (), {"say": staticmethod(said.append)})()
        st = goalloop._State()
        st.begin(); st.note(ctx, "x")
        for _ in range(goalloop.NOTE_MEMORY_PASSES + 1):
            st.begin()
        st.note(ctx, "x")
        self.assertEqual(said, ["x", "x"])


if __name__ == "__main__":
    unittest.main()
