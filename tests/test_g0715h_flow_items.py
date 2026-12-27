"""G-0715h (Q-1636, Q-1637, Q-1638; e2e40 E40-09b, E40-10b, the owner decision of 2026-12-27).
(1) scan rows that name one file become ONE goal; (2) a waiting plan holds the next plan only when they share a file, and a judge whose accept
names no research is asked once more with the ids named; (3) a builder's Ask me first write of an owner file waits for the owner's Yes row.
Scratch roots, fake guides and judges, no network, no helper. Each test fails on the code of 5b71717b."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

from deploy import panelstep
from tests.goal import cmdsupport as cs
from tests.goal import test_goal_loop_all as loop_all
from tests.test_g0437_panel_answers_needs_you import Base as AnswerBase
from tests.test_g0713a_judge_roster import verdict
from umwayi import goal as gl, goalloop, goalstate as gs, openq, panel, research, rolerotation, taskqueue

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")  # the real UTC date: a fixed date fails after a UTC midnight on the real logbook
DOC = "docs/enforce-audit-design.md"
ROW_A = f"Shadow: scan: dead code candidate: doc {DOC} (names tests/test_stdlib_only.py, which is not there)"
ROW_B = f"Shadow: scan: dead code candidate: doc {DOC} (names tests/test_no_em_dash.py, which is not there); plan whether it is still needed"
ROW_C = "Shadow: scan: dead code candidate: doc docs/other-topic.md (names tests/test_x.py, which is not there)"


class OneGoalForOneFile(loop_all.AllCase):
    def setUp(self):
        super().setUp()
        self.publishing = False
        (self.root / "main-goal.md").write_text("## Current module\n\nShadow mode\n", encoding="utf-8")

    def rows(self, *titles):
        return [taskqueue.add(self.root, "task", t, "Check it.", self.when) for t in titles]

    def test_the_text_of_the_first_row_names_the_second_row_of_the_same_file(self):
        a, b, c = self.rows(ROW_A, ROW_B, ROW_C)
        text = gl._next_text(self.ctx())
        self.assertTrue(text.startswith(f"Plan the queue task {a.id}:"), text)
        self.assertIn(f"Also answered by this goal: {b.id}.", text)
        self.assertNotIn(c.id, text)
        said = [x for x in self.out if "answered as part of the goal planned from row" in x]
        self.assertEqual(len(said), 1, self.out)
        self.assertIn(f"row {b.id}", said[0])
        self.assertIn(DOC, said[0])

    def test_the_goal_of_the_first_row_is_the_goal_of_the_second_too_and_no_second_goal_is_made(self):
        a, b, c = self.rows(ROW_A, ROW_B, ROW_C)
        c1 = self.ctx([{"steps": [cs.plan_line(1)], "spend": 5}, {"steps": [cs.plan_line(1)], "spend": 5}])
        self.g_ready(1)
        before = set(gs.list_goals(self.root))
        with mock.patch.dict(os.environ, {goalloop.LANE_ENV: goalloop.PLAN_LANE}):
            for p in self.patches():
                p.start()
                self.addCleanup(p.stop)
            self.assertEqual(goalloop.run_loop(c1, goalloop.ALL, 1, 3, self.nap), 0, self.err)
        made = [g for g in gs.list_goals(self.root) if g not in before]
        by_row = gl._row_goals(self.ctx())
        self.assertEqual({r for r in (a.id, b.id, c.id) if r in by_row}, {a.id, b.id, c.id}, by_row)
        self.assertEqual({n for n, _g in by_row[a.id]}, {n for n, _g in by_row[b.id]}, "one goal answers both rows")
        self.assertEqual(len(made), 2, made)  # the goal of the file and the goal of the other file, not three

    def test_a_row_answered_by_the_goal_of_another_row_is_closed_with_the_reason_when_it_merges(self):
        a, b, _c = self.rows(ROW_A, ROW_B, ROW_C)
        goal = self.g_ready(1)
        g = gs.read_goal(self.root, goal)
        text = f"Plan the queue task {a.id}: {ROW_A}. Also answered by this goal: {b.id}. Their words: {b.id}: x."
        gs.write_goal(self.root, goal, dict(g, text=text))
        with mock.patch.object(gl, "_goal_word", return_value="merged"), mock.patch.object(taskqueue, "close", wraps=taskqueue.close) as closer:
            gl._next_row(self.ctx())
        reasons = {c.args[1]: c.kwargs["reason"] for c in closer.call_args_list}
        self.assertNotIn(a.id, [r.id for r in taskqueue.open_tasks(self.root)])
        self.assertNotIn(b.id, [r.id for r in taskqueue.open_tasks(self.root)])
        self.assertTrue([x for x in self.out if b.id in x and "is closed" in x], self.out)
        self.assertIn("planned from this row", reasons[a.id])
        self.assertIn(f"planned together with row {a.id}", reasons[b.id])

    def test_a_gap_row_and_a_row_with_a_goal_are_never_grouped(self):
        a, b, _c = self.rows(ROW_A, ROW_B, ROW_C)
        row_a = [r for r in taskqueue.open_tasks(self.root) if r.id == a.id][0]
        opened = taskqueue.open_tasks(self.root)
        self.assertEqual([r.id for r in gl.also_rows(self.ctx(), row_a, opened, {b.id: [("G-0001", {})]})], [], "it has a goal: it is in work")
        self.assertEqual([r.id for r in gl.also_rows(self.ctx(), row_a, opened, {})], [b.id])
        gap = NS(id="Q-9", title=f"G-0001 T-01 {gl.gapfeed.MARK} a gap about {DOC}", recommendation="")
        self.assertEqual(gl.also_rows(self.ctx(), gap, opened + [gap], {}), [])


class WaitingPlanHoldsOnlyOnAFile(loop_all.AllCase):
    def setUp(self):
        super().setUp()
        self.publishing = False
        (self.root / "main-goal.md").write_text("## Current module\n\nShadow mode\n", encoding="utf-8")

    def test_rows_that_share_no_file_with_the_waiting_plans_are_planned_up_to_the_cap(self):
        self.g_ready(1)
        self.g_start(1)  # umwayi/piece1.py, umwayi/notes.md
        taskqueue.add(self.root, "task", "Shadow: tidy docs/other-topic.md", "x", self.when)
        self.assertIsNone(goalloop._waiting_plan_hold(self.ctx()))

    def test_a_row_that_names_a_file_of_a_waiting_plan_waits(self):
        self.g_ready(1)
        self.g_start(1)
        taskqueue.add(self.root, "task", "Shadow: tidy umwayi/notes.md", "x", self.when)
        self.assertEqual(goalloop._waiting_plan_hold(self.ctx()), "a waiting plan")

    def test_the_cap_is_the_one_count_limit_and_has_its_own_name(self):
        self.g_ready(1)
        for _ in range(3):
            self.g_start(1)
        taskqueue.add(self.root, "task", "Shadow: tidy docs/other-topic.md", "x", self.when)
        self.assertEqual(goalloop._waiting_plan_hold(self.ctx()), "enough plans ready")

    def test_wants_plan_reports_the_hold_word(self):
        self.g_ready(1)
        self.g_start(1)
        taskqueue.add(self.root, "task", "Shadow: tidy docs/other-topic.md", "x", self.when)
        held = []
        self.assertIsNotNone(goalloop._wants_plan(self.ctx(), goalloop.ALL, held=held))
        self.assertEqual(held, [])


class JudgeReask(unittest.TestCase):
    def test_the_reask_names_the_ids_of_the_research_block_and_the_vote_counts(self):
        root = Path(tempfile.mkdtemp())
        topic = "queue scheduling for coding agents"
        research.append(root, topic, "https://example.org/queues", "A merge queue tests each change.", "test", TODAY)
        asked, said = [], []

        def run(_r, agent, prompt):
            asked.append(prompt)
            n = prompt.rsplit("Nonce: ", 1)[1].strip()
            return ("Sources: R-0001\n" if "holds these ids for this topic: R-0001" in prompt else "") + verdict(n)
        with mock.patch.dict(os.environ, {"UMWAYI_RESEARCH": "1"}), mock.patch("deploy.researchstep.ensure", return_value=True):
            first, second, _r = panelstep._vote_text(str(root), "the plan of goal G-1", "Is it good?", NS(judges=("a", "b")), run, data=topic, out=said.append)
        self.assertEqual((first.verdict, second.verdict), ("accept", "accept"), said)
        self.assertFalse([s for s in said if "counts as none" in s], said)
        self.assertEqual(len([s for s in said if "is asked once more" in s]), 2, said)

    def test_ids_line_says_what_the_block_holds(self):
        root = Path(tempfile.mkdtemp())
        self.assertEqual(research.ids_line(root, "queue scheduling", TODAY), "No research is stored for this topic yet.")
        research.append(root, "queue scheduling", "https://example.org/q", "A merge queue.", "test", TODAY)
        self.assertIn("holds these ids for this topic: R-0001", research.ids_line(root, "queue scheduling", TODAY))


BLOCK = {"rule": "owner-path", "answer": "Ask me first", "type": "tool_write"}
SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"


class OwnerWriteWaits(AnswerBase):
    def setUp(self):
        super().setUp()
        rolerotation._SAID.clear()

    def ask_goal(self, files):
        goal = self.needs_owner("ask")
        self.roles(goal)
        t = gs.read_task(self.root, goal, "T-01")
        gs.write_task(self.root, goal, "T-01", dict(t, packet=dict(t["packet"], files=files), blocked=BLOCK))
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        (self.root / "rules.yaml").write_text((self.root / "rules.yaml").read_text(encoding="utf-8") + "\n# marker\n", encoding="utf-8")
        return goal

    def run_vote(self, goal):
        given = []
        got = self.vote(goal, give=lambda root, g, t, word, out: given.append(word) or True)
        return got, given

    def test_without_the_owner_row_the_panel_does_not_answer_and_files_one_question(self):
        goal = self.ask_goal(["rules.yaml"])
        before = (self.root / "rules.yaml").read_bytes()
        got, given = self.run_vote(goal)
        self.assertNotEqual(got, "answered_yes", self.out)
        self.assertEqual(given, [])
        self.assertEqual(openq.count(self.root), 1, self.out)
        self.assertTrue([x for x in self.out if "asks to write the owner file rules.yaml" in x and "waits for your Yes" in x], self.out)
        self.assertEqual((self.root / "rules.yaml").read_bytes(), before)
        got, given = self.run_vote(goal)  # again: still waiting, still one question
        self.assertEqual((given, openq.count(self.root)), ([], 1))

    def test_with_the_owner_yes_row_the_panel_answers_after_a_backup_and_the_row_is_closed(self):
        goal = self.ask_goal(["rules.yaml"])
        self.run_vote(goal)
        row = openq.open_rows(self.root)[0]
        taskqueue.answer(self.root, row.id, "Yes", self.when, revisit_if="none")
        self.assertEqual(openq.approved_files(self.root), ("rules.yaml",))
        rolerotation._SAID.clear()
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), ("answered_yes", ["yes"]), self.out)
        self.assertTrue([x for x in self.out if "backup" in x.lower()], self.out)
        self.assertEqual(openq.approved_files(self.root), (), "one Yes covers one answer")

    def test_a_plan_with_no_owner_file_is_answered_as_before(self):
        goal = self.ask_goal(["umwayi/piece1.py"])  # a guard file or another path: the G-0631 backup path, no owner row
        got, given = self.run_vote(goal)
        self.assertEqual((got, given), ("answered_yes", ["yes"]), self.out)
        self.assertEqual(openq.count(self.root), 0)

    def test_may_answer_needs_owner_ok_for_an_owner_path_block_only(self):
        self.assertFalse(panel.may_answer("ask", BLOCK, 0, shadow=True))
        self.assertTrue(panel.may_answer("ask", BLOCK, 0, shadow=True, owner_ok=True))
        self.assertFalse(panel.may_answer("ask", BLOCK, 0, shadow=False, owner_ok=True), "outside shadow mode the never list holds")
        plain = {"rule": "none", "answer": "Ask me first", "type": "tool_write"}
        self.assertTrue(panel.may_answer("ask", plain, 0, shadow=True), "a block with no owner path needs no owner row")
        self.assertIn("owner's Yes row", panel.owner_why("ask", BLOCK, 0, False))

    def test_owner_write_ok_fails_closed_when_the_plan_cannot_be_read(self):
        with mock.patch.object(panelstep, "_task_plan_files", return_value=None):
            self.assertEqual(panelstep.owner_write_ok(self.root, "G-0001", "T-01", BLOCK), (False, []))
        self.assertEqual(panelstep.owner_write_ok(self.root, "G-0001", "T-01", {"rule": "none", "answer": "Ask me first", "type": "tool_write"}), (True, []))


if __name__ == "__main__":
    unittest.main()
