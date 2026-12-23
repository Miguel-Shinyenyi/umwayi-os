"""G-0524: a guide of a platform with no proven plan is tried once a day, is marked out as a guide for 4 hours after a refused plan
(one fixed line), and its refused plan does not use up a goal creation round. Fake agents and a planted root; no helper runs."""
import json
import os
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalpacket as gp, goalrun as gr, goalstate as gs, roleseats, roundloop, taskqueue

MORE = """  - name: u-vibe
    platform: vibe
    command: vibe
    workdir: {work}
  - name: u-codex
    platform: codex
    command: codex
    workdir: {work}
"""


def plant(root):
    """The test root's own agents.yaml plus a vibe and a codex agent; `claude-guide` is the proven one."""
    path = Path(root, "agents.yaml")
    text = path.read_text(encoding="utf-8")
    work = text.split("workdir: ")[1].split("\n")[0]
    path.write_text(text + MORE.format(work=work), encoding="utf-8")


class Pure(unittest.TestCase):
    def test_proven_table_and_round_free(self):
        self.assertEqual(roleseats.GUIDE_PROVEN, ("claude-code", "muse", "opencode"))
        self.assertTrue(roleseats.round_free("vibe", "field"))
        self.assertTrue(roleseats.round_free("droid", "builder"))
        self.assertFalse(roleseats.round_free("opencode", "unclear"))
        self.assertFalse(roleseats.round_free("codex", "covered"))
        self.assertFalse(roleseats.round_free("codex", "budget"))
        self.assertFalse(roleseats.round_free("codex", None))

    def test_unclear_line_names_the_parse_word_only_from_the_fixed_set(self):
        r = SimpleNamespace(byte_count=9, line_count=1, first_token="x")
        self.assertTrue(gr.guide_unclear_line("u-codex", r, "json").endswith("first word other, parse json"))
        self.assertTrue(gr.guide_unclear_line("u-codex", r, "secret text").endswith("first word other"))
        self.assertEqual(gr.guide_field_line("u-vibe", {"plan": [], "x": 1}), "Guide u-vibe answer refused as field: the top object has 2 keys, tasks key no")
        self.assertIn("tasks key yes", gr.guide_field_line("u-vibe", {"tasks": [], "x": 1}))
        self.assertIn("0 keys", gr.guide_field_line("u-vibe", None))

    def test_a_field_refusal_of_a_real_parse_has_no_task_index(self):
        r = gp.parse_result_line('UMWAYI-PLAN 0123456789abcdef {"plan": []}', "UMWAYI-PLAN", "0123456789abcdef", gp.MAX_PLAN_BYTES)
        with self.assertRaises(gp.PlanError) as cm:
            gp.parse_plan(r.raw, file_size=lambda f: 1, is_private=lambda f: False)
        self.assertEqual((cm.exception.word, cm.exception.index), ("field", 0))


class Marks(Case):
    def setUp(self):
        super().setUp()
        plant(self.root)

    def test_a_refused_unproven_guide_is_out_for_four_hours_and_a_proven_one_is_not(self):
        t = 1_000_000
        self.assertEqual(roleseats.mark_guide_out(self.root, "u-vibe", "field", now=t),
                         "Guide u-vibe is marked out for 4 hours: its plan was refused (reason field).")
        self.assertIsNone(roleseats.mark_guide_out(self.root, "claude-guide", "unclear", now=t))
        self.assertIsNone(roleseats.mark_guide_out(self.root, "u-codex", "covered", now=t))
        self.assertIsNone(roleseats.mark_guide_out(self.root, "u-codex", "Bad Word", now=t))
        self.assertEqual(roleseats.guides_blocked(self.root, now=t + 4 * 3600 - 1), {"u-vibe"})
        self.assertEqual(roleseats.guides_blocked(self.root, now=t + 4 * 3600 + 1), set())
        self.assertNotIn("u-vibe", roleseats.out_today(self.root, now=t))  # still free to build, test and judge

    def test_an_unproven_platform_takes_one_guide_seat_a_day(self):
        t = 1_000_000
        self.assertFalse(roleseats.mark_guide_tried(self.root, "claude-code", now=t))
        self.assertTrue(roleseats.mark_guide_tried(self.root, "codex", now=t))
        self.assertEqual(roleseats.guides_blocked(self.root, now=t), {"u-codex"})
        self.assertEqual(roleseats.guides_blocked(self.root, now=t + 86400), set())

    def test_the_pool_drops_a_blocked_guide_but_only_for_the_guide_kind(self):
        roleseats.mark_guide_out(self.root, "u-vibe", "field")
        self.assertEqual(roleseats.pool(self.root, "guide", ["claude-guide", "u-vibe"]), ("claude-guide",))
        self.assertEqual(roleseats.pool(self.root, "builder", ["claude-guide", "u-vibe"]), ("claude-guide", "u-vibe"))


class Hook(Case):
    LINE = "Guide u-vibe is marked out for 4 hours: its plan was refused (reason unclear)."

    def test_a_refused_plan_of_an_unproven_guide_says_the_line_and_marks_it_out(self):
        from tests.goal import cmdsupport as cs
        plant(self.root)
        code = self.call("start", cs.GOAL_TEXT, "u-vibe", 20, scripts=[{"steps": [{"print": "no plan"}]}])
        self.assertEqual(code, 2)
        self.assertIn(self.LINE, self.out)
        self.assertEqual(roleseats.guides_blocked(self.root), {"u-vibe"})

    def test_a_refused_plan_of_a_proven_guide_says_no_such_line(self):
        from tests.goal import cmdsupport as cs
        plant(self.root)
        self.assertEqual(self.call("start", cs.GOAL_TEXT, "claude-guide", 20, scripts=[{"steps": [{"print": "no plan"}]}]), 2)
        self.assertFalse(any("marked out" in line for line in self.out))
        self.assertEqual(roleseats.guides_blocked(self.root), set())


class Draw(Case):
    def test_drawing_an_unproven_guide_marks_its_platform_tried_and_a_proven_one_not(self):
        from umwayi import goalloop
        plant(self.root)
        ctx = SimpleNamespace(root=self.root, say=lambda line: None)
        goalloop._note_guide(ctx, "claude-guide")
        self.assertEqual(roleseats.guides_blocked(self.root), set())
        goalloop._note_guide(ctx, "u-codex")
        self.assertEqual(roleseats.guides_blocked(self.root), {"u-codex"})


class Rounds(Case):
    def setUp(self):
        super().setUp()
        plant(self.root)
        Path(self.root, "main-goal.md").write_text("Make the average person an agentic engineer.\n", encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def refuse(self, row, guide, word):
        text = gl._next_text(gl.make_ctx(self.root, out=self.said.append))
        goal = gs.start_goal(self.root, text, guide, 20, when=self.when, now=int(self.clock()))
        gs.refuse_plan(self.root, goal, guide, word, when=self.when, now=int(self.clock()))

    def rounds_said(self):
        return [s for s in self.said if s.startswith("Goal creation: row")]

    def test_refused_plans_of_unproven_guides_do_not_use_up_rounds(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        for _ in range(5):
            self.refuse(row, "u-vibe", "field")
        self.assertEqual(gl._next_row(gl.make_ctx(self.root, out=self.said.append)).id, row)
        self.assertEqual(self.rounds_said()[-1], f"Goal creation: row {row} round 1 of 6")

    def test_the_free_rounds_are_capped_at_six_per_row(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        for _ in range(8):
            self.refuse(row, "u-vibe", "field")
        gl._next_row(gl.make_ctx(self.root, out=self.said.append))
        self.assertEqual(self.rounds_said()[-1], f"Goal creation: row {row} round 3 of 6")

    def test_a_proven_guide_refusal_still_counts_and_the_cap_still_closes(self):
        row = taskqueue.add(self.root, "task", "Make the thing small", "Read it.", self.when).id
        for _ in range(3):
            self.refuse(row, "u-vibe", "unclear")
        for _ in range(roundloop.ROUNDS):
            self.refuse(row, "claude-guide", "unclear")
        self.assertIsNone(gl._next_row(gl.make_ctx(self.root, out=self.said.append)))
        self.assertTrue(any(f"row {row} discarded after 6 rounds" in s for s in self.said), self.said)


if __name__ == "__main__":
    unittest.main()
