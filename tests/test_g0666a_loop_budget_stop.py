"""G-0666a (e2e 31): a task that stops on its own task budget never ends a loop, is not picked again by any loop of the slice, and a panel
retry gives it a fresh budget first. Fakes only, no network, no subprocess to a helper."""
import dataclasses
import types
import unittest

from deploy import driver
from tests.goal import cmdsupport as cs
from tests.test_muse_try_06 import _open_units
from umwayi import goal as gl
from umwayi import goalloop
from umwayi import goalrun as gr
from umwayi import goalstate as gs


def outcome(word, exit_=2, state="", reason=""):
    return types.SimpleNamespace(exit=exit_, state=state, reason=reason, word=word)


class Base(cs.CmdCase):
    def units(self, mode):
        (self.root / "units.yaml").write_text(_open_units(mode), encoding="utf-8")

    def spend(self, goal, task, spent):
        t = gs.read_task(self.root, goal, task)
        gs.write_task(self.root, goal, task, dict(t, spent_uu=spent))

    def spent_goal(self, spent=500):
        goal = self.g_approved()
        self.spend(goal, "T-01", spent)
        return goal


class LoopKeepsGoing(Base):
    def test_a_budget_word_does_not_end_the_loop(self):
        goal = self.spent_goal()
        self.units("open")
        self.assertIsNone(goalloop._after(self.ctx(), outcome("task_budget_spent"), None, (goal, "T-01")))

    def test_a_refused_move_of_a_spent_queued_task_does_not_end_the_loop(self):
        goal = self.spent_goal()
        self.units("open")
        o = outcome("state")  # `goalrun.move` refused queued to failed: no state, the word is `state`
        # G-0694a (owner decision 2026-12-26): open mode holds no task for budget, so a spent task is no budget stop; the move is not refused for it
        self.assertFalse(goalloop.budget_stop(self.ctx(), o, (goal, "T-01")))

    def test_a_state_word_of_a_task_with_budget_left_still_ends_it(self):
        goal = self.g_approved()
        self.units("open")
        end = goalloop._after(self.ctx(), outcome("state"), None, (goal, "T-01"))
        self.assertEqual(end[0], goalloop.NO)
        self.assertIn("The goal loop ends.", end[1])

    def test_another_failure_still_ends_it(self):
        goal = self.spent_goal()
        end = goalloop._after(self.ctx(), outcome("agent_exit_3", state="failed"), None, (goal, "T-01"))
        self.assertEqual(end[0], goalloop.NO)


class PickSkipsSpent(Base):
    def test_every_loop_picks_a_spent_task_in_open_mode(self):
        # G-0694a (owner decision 2026-12-26; e2e35 S3-01): the pick used to pass a spent task over and wait for the panel's allowance, which waited
        # for the task to start. Open mode holds no task for budget now, so every loop picks it and per_run caps the run.
        goal = self.spent_goal()
        self.units("open")
        self.assertFalse(gr.task_budget_spent(self.root, goal, "T-01"))
        said = []
        ctx = dataclasses.replace(self.ctx(), out=said.append)
        for _loop in range(3):
            self.assertEqual(gl._next_runnable(ctx, None, set()), (goal, "T-01"))
        self.assertFalse(any("it would pass its task budget" in line for line in said), said)

    def test_a_task_with_budget_left_is_still_picked(self):
        goal = self.g_approved()
        self.units("open")
        self.assertFalse(gr.task_budget_spent(self.root, goal, "T-01"))
        self.assertEqual(gl._next_runnable(self.ctx(), None, set()), (goal, "T-01"))

    def test_capped_mode_is_left_to_budget_block(self):
        goal = self.spent_goal()
        self.units("capped")
        self.assertFalse(gr.task_budget_spent(self.root, goal, "T-01"))
        self.assertEqual(gr.budget_block(self.root, goal, "T-01"), "task")


class PanelRetryRenews(Base):
    def given(self, goal):
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, allowance_uu=30, allowance_at="2026-12-20"))

    def ask(self, ctx, goal):
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        return gl._grant_allowance(ctx, goal, "T-01", "fix_cap")

    def test_the_panel_in_open_mode_renews_a_used_allowance(self):
        goal = self.spent_goal()
        self.given(goal)
        self.units("open")
        ctx = dataclasses.replace(self.ctx(), panel="panel_answer")
        lines = self.ask(ctx, goal)
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual(t["packet"]["budget_uu"], 530)
        self.assertFalse(gr.task_budget_spent(self.root, goal, "T-01"))
        self.assertTrue(lines[0].startswith("Allowance: goal"), lines)

    def test_a_person_keeps_the_one_allowance(self):
        goal = self.spent_goal()
        self.given(goal)
        self.units("open")
        lines = self.ask(self.ctx(), goal)
        self.assertIn("already got its one allowance", lines[0])
        self.assertFalse(gr.task_budget_spent(self.root, goal, "T-01"))  # G-0694a: no budget hold in open mode, with or without an allowance

    def test_the_panel_in_capped_mode_keeps_the_one_allowance(self):
        goal = self.spent_goal()
        self.given(goal)
        self.units("capped")
        lines = self.ask(dataclasses.replace(self.ctx(), panel="panel_answer"), goal)
        self.assertIn("already got its one allowance", lines[0])


class SliceEndLine(unittest.TestCase):
    def test_a_budget_stop_is_named_first_with_time_left(self):
        text = goalloop.slice_end_text(0, 1831, 3, 0, stops=(("G-M0094", "T-01"),))
        self.assertTrue(text.startswith("Slice end: no PR because: a task stopped on its own task budget and nothing else could start: "
                                        "goal G-M0094 task T-01 (1831 s of the slice were left"), text)
        self.assertIn("3 task(s) wait for your answer at ask", text)

    def test_no_stop_keeps_the_old_text(self):
        self.assertEqual(goalloop.slice_end_text(0, None, 0, 0), "Slice end: no PR because: no task could start")


class DriverWork(unittest.TestCase):
    def fake(self, spent):
        return types.SimpleNamespace(root="/nonexistent", spent=spent)

    def test_a_queued_task_with_no_budget_is_no_work(self):
        from unittest import mock
        pairs = [("G-1", "T-01"), ("G-1", "T-02")]
        with mock.patch.object(gr, "task_budget_spent", lambda root, g, t: t == "T-01"):
            self.assertEqual(driver.Driver.without_spent(self.fake(None), pairs), frozenset({("G-1", "T-02")}))

    def test_an_unreadable_record_keeps_the_pair(self):
        from unittest import mock
        with mock.patch.object(gr, "task_budget_spent", side_effect=RuntimeError("x")):
            self.assertEqual(driver.Driver.without_spent(self.fake(None), [("G-1", "T-01")]), frozenset({("G-1", "T-01")}))


if __name__ == "__main__":
    unittest.main()
