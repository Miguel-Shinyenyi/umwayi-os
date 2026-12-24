"""G-0527: a task that needs the owner (fix_cap) whose gap row is open is handled by goal creation, not an owner action (Q-1239);
a refused plan of an unproven guide says it uses no round (G-0524); the planning prompt asks for one parsing JSON line.
Planted root, fake agents, no helper."""
import dataclasses
import unittest
from pathlib import Path
from unittest import mock

from deploy import notify, rootstate
from tests.test_g0524_guide_proven import plant
from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalloop, goalpacket as gp, goalrun as gr, goalstate as gs, taskqueue

SENTENCE = ("The JSON on the UMWAYI-PLAN line must be one line with balanced braces and brackets; check that it parses "
            "before you answer.")


class Base(Case):
    def setUp(self):
        super().setUp()
        plant(self.root)
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def qctx(self):
        return gl.make_ctx(self.root, out=self.said.append)

    def park(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        return goal



class Handled(Base):
    def test_owner_list_and_handled_group_are_separate(self):
        goal = self.park()
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        self.assertEqual(goalloop.waiting_for_owner(self.qctx()), [])
        self.assertEqual(goalloop.handled_lines(self.qctx()),
                         [f"goal {goal} task T-01 (fix_cap): handled: gap row {row.id} (round 1 of 6)"])
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")  # the task is unchanged

    def test_a_task_with_no_open_row_stays_an_owner_action(self):
        goal = self.park()
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        taskqueue.close(self.root, row.id, self.when, reason="test")
        self.assertEqual(len(goalloop.waiting_for_owner(self.qctx())), 1)
        self.assertEqual(goalloop.handled_lines(self.qctx()), [])

    def test_a_never_panel_cause_is_never_handled(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "dirty", when=self.when, now=self.clock())
        self.assertEqual(len(goalloop.waiting_for_owner(self.qctx())), 1)
        self.assertEqual(goalloop.handled_lines(self.qctx()), [])

    def test_the_round_follows_the_plans_made_from_the_row(self):
        goal = self.park()
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        text = gl._next_text(self.qctx())
        new = gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=int(self.clock()))
        gs.refuse_plan(self.root, new, "claude-guide", "unclear", when=self.when, now=int(self.clock()))
        self.assertEqual(gl.handled_gap(self.root, goal, "T-01", "fix_cap"), (row.id, 2, 6))

    def test_say_waiting_prints_two_groups(self):
        self.park()
        st = goalloop._State()
        goalloop._say_waiting(self.qctx(), st)
        out = "\n".join(self.said)
        self.assertIn("Handled, no action for you (1):", out)
        self.assertNotIn("Owner list", out)

    def test_the_notice_counts_only_what_nobody_else_can_act_on(self):
        goal = self.park()
        state = rootstate.read(self.root, "2026-12-23")
        self.assertEqual(state.handled, ((goal, "T-01"),))
        self.assertEqual([m for m in notify.events("P", "2026-12-23", None, state, 100) if "needs you" in m.text], [])
        # when the row is gone the same wait is a notice, though the task state did not change
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        taskqueue.close(self.root, row.id, self.when, reason="test")
        after = rootstate.read(self.root, "2026-12-23")
        got = [m for m in notify.events("P", "2026-12-23", state, after, 100) if "needs you" in m.text]
        self.assertEqual(len(got), 1)
        self.assertIn(f"{goal} T-01", got[0].text)


class FreeRoundLine(Base):
    def test_a_refused_plan_of_an_unproven_guide_says_it_is_not_counted_once(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        text = gl._next_text(self.qctx())
        goal = gs.start_goal(self.root, text, "u-codex", 20, when=self.when, now=int(self.clock()))
        gs.refuse_plan(self.root, goal, "u-codex", "unclear", when=self.when, now=int(self.clock()))
        self.said.clear()
        gl._next_row(self.qctx())
        line = (f"Goal creation: row {row} round 1 of 6 is not counted: the plan of goal {goal} was refused by the unproven "
                "guide u-codex (reason unclear).")
        self.assertEqual(self.said.count(line), 1, self.said)
        self.assertEqual(self.said[-1], f"Goal creation: row {row} round 1 of 6")

    def test_a_proven_guide_refusal_says_no_such_line(self):
        taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when)
        text = gl._next_text(self.qctx())
        goal = gs.start_goal(self.root, text, "claude-guide", 20, when=self.when, now=int(self.clock()))
        gs.refuse_plan(self.root, goal, "claude-guide", "unclear", when=self.when, now=int(self.clock()))
        self.said.clear()
        gl._next_row(self.qctx())
        self.assertFalse(any("is not counted" in s for s in self.said))


class PromptSentence(unittest.TestCase):
    def test_every_planning_prompt_carries_the_json_sentence_once_before_the_owner_text(self):
        p = " ".join(gr.planning_prompt("Build the thing in small steps.", "0123456789abcdef").split())
        self.assertEqual(p.count(SENTENCE), 1)
        self.assertLess(p.index(SENTENCE), p.index("BEGIN OWNER TEXT"))

    def test_the_prompt_stays_under_the_limit_with_room(self):
        p = gr.planning_prompt("x" * 100, "0123456789abcdef")
        self.assertLess(len(p.encode()), 40000)


if __name__ == "__main__":
    unittest.main()


class GateLine(Base):
    """G-0547: the gate line of a task the panel handed to goal creation says so; a task that needs the owner keeps the old line."""

    def test_a_handled_task_gets_the_handled_line(self):
        goal = self.park()
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        for own in (False, True):
            lines, goals, _bad = goalloop._gate_all(self.qctx(), own_goal_only=own)
            self.assertEqual(lines, [f"Handled, no action for you: goal {goal} task T-01 needs goal creation (reason fix_cap): "
                                     f"gap row {row.id} is with goal creation (round 1 of 6). "
                                     f"Nothing more of goal {goal} starts until that row is built and merged."])
            self.assertEqual(goals, {goal})  # the goal still waits

    def test_a_task_that_needs_the_owner_keeps_the_old_line(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "dirty", when=self.when, now=self.clock())
        lines, goals, _bad = goalloop._gate_all(self.qctx(), own_goal_only=True)
        self.assertEqual(goals, {goal})
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(f"Waiting for you: goal {goal} task T-01 needs you (dirty). "), lines)
        self.assertIn(f"Answer with: umwayi goal answer {goal} T-01 yes", lines[0])

    def test_a_task_with_no_open_row_keeps_the_old_line(self):
        goal = self.park()
        row = next(r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title)
        taskqueue.close(self.root, row.id, self.when, reason="test")
        lines, _goals, _bad = goalloop._gate_all(self.qctx())
        self.assertTrue(lines[0].startswith(f"Waiting for you: goal {goal} task T-01 needs you (fix_cap)."), lines)
