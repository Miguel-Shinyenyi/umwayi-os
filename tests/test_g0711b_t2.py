"""G-0711b builder T2 (Modal run e2e38: E38-19, 20, 30, 31, 32, 40, 53). Real code in planted roots; only the clock, the fix try count and the
guide run are stood in. Each test fails on the code of 0ebad20f."""
from __future__ import annotations

import dataclasses
import os
from types import SimpleNamespace as NS
from unittest import mock

from tests.goal.test_fix_try_runner import FixCase, T1
from tests.test_g0525_stuck_tasks import Stuck
from umwayi import gapfeed, goal as gl, goalfix as gf, goalloop, goallog, goalrun as gr, goalstate as gs, taskqueue


@dataclasses.dataclass(frozen=True)
class Res:
    spent_uu: int


class RowBody(Stuck):
    """E38-30: the row body names the stuck task, its causes, its report line and its branch, and says what a plan must do."""

    def fail_done(self, goal):
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "failed", "empty", when=self.when, now=self.clock(), facts=[("cause", {"word": "already_done"})])

    def test_the_body_holds_the_task_the_last_three_causes_the_branch_and_the_ask(self):
        goal = self.g_approved()
        self.fail_done(goal)
        events = [{"kind": gf.FIX_TRY_KIND, "data": {"try_n": n, "result": "failed", "cause": c}}
                  for n, c in ((1, "check_failed"), (2, "no_commit"), (3, "already_done"))]
        with mock.patch.object(gapfeed, "task_events", return_value=events):
            body = gapfeed.stuck_detail(self.root, goal, "T-01")
        self.assertIn(f"Stuck task {goal} T-01, branch umwayi/{goal.lower()}-t-01", body)
        self.assertIn("Last causes: check_failed, no_commit, already_done.", body)
        self.assertIn(gapfeed.ALREADY_DONE_MARK, body)
        self.assertIn(f"makes {goal} T-01 pass", body)
        self.assertLessEqual(len(body), taskqueue.MAX_RECOMMENDATION)

    def test_a_row_made_for_a_capped_task_carries_that_body(self):
        goal = self.g_approved()
        self.fail_done(goal)
        rid = gapfeed.feed_failed(self.root, goal, "T-01", "empty", True, self.when)
        row = next(r for r in taskqueue.open_tasks(self.root) if r.id == rid)
        self.assertIn("Last causes: already_done.", row.recommendation)
        self.assertNotEqual(row.recommendation, gapfeed.DETAIL)

    def test_the_fix_table_knows_already_done(self):
        self.assertIn("already_done", gapfeed.FIX)

    def test_the_goal_text_of_a_gap_row_says_a_plan_must_make_the_task_pass(self):
        goal = self.g_approved()
        self.fail_done(goal)
        gapfeed.feed_failed(self.root, goal, "T-01", "empty", True, self.when)
        text = gl._next_text(self.qctx())
        self.assertIn(gl.GAP_RULE.strip(), text)
        self.assertIn(gapfeed.ALREADY_DONE_MARK, text)

    def test_a_plan_that_only_rewords_gap_text_is_one_for_an_already_done_row(self):
        text = "Plan the queue task Q-M0001: G-M0087 T-01 parked as fix_cap. What the row says: Stuck. " + gapfeed.ALREADY_DONE_MARK
        words = [NS(files=["umwayi/gapfeed.py", "tests/test_g0705h_headline.py"]), NS(files=["umwayi/goalloop.py"])]
        self.assertTrue(gr.plan_only_gap_text(text, [NS(files=["umwayi/gapfeed.py"]), NS(files=["tests/test_gapfeed_row.py"])]))
        self.assertFalse(gr.plan_only_gap_text(text, words), "a test file of another name is real work")
        self.assertFalse(gr.plan_only_gap_text(text, [NS(files=["umwayi/gapfeed.py", "umwayi/goalrun.py"])]))
        self.assertFalse(gr.plan_only_gap_text("a row of another cause", [NS(files=["umwayi/gapfeed.py"])]))
        self.assertFalse(gr.plan_only_gap_text(text, []))


class FeedOnlyWhenSpent(Stuck):
    """E38-19: a task with a fix try left is the loop's work; only a capped or stuck task becomes a row."""

    def test_a_failed_task_with_tries_left_files_no_row(self):
        goal = self.g_approved()
        self.fail_task(goal, "builder")
        with mock.patch("umwayi.goalfix.failed_tries", return_value=2), mock.patch.object(goalloop, "_rules_refuse", return_value=None), \
                mock.patch.object(goalloop, "_check_module_missing", return_value=None):
            self.feed(goal)
        self.assertEqual(self.gaps(), [])

    def test_a_task_that_used_three_tries_files_its_row(self):
        goal = self.g_approved()
        self.fail_task(goal, "builder")
        with mock.patch("umwayi.goalfix.failed_tries", return_value=3):
            self.feed(goal)
        self.assertEqual(len(self.gaps()), 1)

    def test_a_task_no_try_can_start_for_files_its_row(self):
        goal = self.g_approved()
        self.fail_task(goal, "builder")
        with mock.patch("umwayi.goalfix.failed_tries", return_value=0), mock.patch.object(goalloop, "_rules_refuse", return_value="r-1"):
            self.feed(goal)
        self.assertEqual(len(self.gaps()), 1)


class RowUsed(Stuck):
    """E38-31: the line after the plan names the row the plan call used."""

    def test_the_row_of_the_planning_line_is_the_one_named(self):
        peeked = NS(id="Q-M0346", title="G-M0089 T-01 parked as fix_cap: x")
        used = NS(id="Q-M0345", title="G-M0087 T-01 parked as stale: y")
        said = ["Planning from queue row Q-M0345.", "Goal G-M0143 made."]
        with mock.patch.object(taskqueue, "open_tasks", return_value=[peeked, used]):
            self.assertIs(goalloop._row_used(self.qctx(), said, peeked), used)
            self.assertIs(goalloop._row_used(self.qctx(), ["Planning from queue row Q-M0346."], peeked), peeked)
            self.assertIs(goalloop._row_used(self.qctx(), ["no such line"], peeked), peeked)


class AgedRows(Stuck):
    """E38-53: a gap row waits at most two slices, or until its task merged."""

    def row(self):
        goal = self.g_approved()
        self.fail_task(goal, "builder")
        with mock.patch("umwayi.goalfix.failed_tries", return_value=3):
            self.feed(goal)
        return goal, self.gaps()[0]

    def at(self, now):
        return dataclasses.replace(self.qctx(), now=now)

    def test_a_row_is_kept_for_two_slices_then_parked(self):
        goal, row = self.row()
        with mock.patch.dict(os.environ, {"UMWAYI_SLICE_SECONDS": "100"}):
            self.assertEqual(gl.park_aged_rows(self.at(1000)), [])  # first sight: age 0
            self.assertEqual(gl.park_aged_rows(self.at(1150)), [], "1.5 slices")
            self.assertEqual(gl.park_aged_rows(self.at(1200)), [row.id], "2 slices")
        self.assertEqual(self.gaps(), [])
        self.assertTrue(any(gapfeed.AGED_WORD in line for line in self.said), self.said)

    def test_a_row_whose_goal_builds_is_kept(self):
        goal, row = self.row()
        with mock.patch.dict(os.environ, {"UMWAYI_SLICE_SECONDS": "100"}), mock.patch.object(gl, "_row_building", return_value=True):
            gl.park_aged_rows(self.at(1000))
            self.assertEqual(gl.park_aged_rows(self.at(9000)), [])

    def test_a_row_whose_task_merged_is_closed_at_once(self):
        goal, row = self.row()
        real = gs.read_task
        merged = lambda root, g, t: dict(real(root, g, t), state="merged")
        with mock.patch.object(gl.gs, "read_task", merged):
            self.assertEqual(gl.park_aged_rows(self.at(1000)), [row.id])
        self.assertTrue(any(gapfeed.MERGED_WORD in line for line in self.said), self.said)

    def test_the_slice_length_comes_from_the_driver_env(self):
        with mock.patch.dict(os.environ, {"UMWAYI_SLICE_SECONDS": "2500"}):
            self.assertEqual(gapfeed.row_slice_seconds(), 2500)
        with mock.patch.dict(os.environ, {"UMWAYI_SLICE_SECONDS": "x"}):
            self.assertEqual(gapfeed.row_slice_seconds(), gapfeed.DEFAULT_SLICE_S)


class FreeNote(Stuck):
    """E38-40: the fix try line shows the free restarts."""

    def test_the_note_counts_free_restarts_since_the_last_counted_try(self):
        free = {"kind": goallog.FREE_RESTART_KIND, "data": {"n": 1, "cause": "already_done"}}
        counted = {"kind": gf.FIX_TRY_KIND, "data": {"try_n": 1, "result": "failed"}}
        ctx = self.qctx()
        with mock.patch.object(gl, "_events", return_value=([free, free], [])):
            self.assertEqual(goalloop._free_note(ctx, "G-0001", "T-01"), " (free restart 2 of 3, not counted)")
        with mock.patch.object(gl, "_events", return_value=([free, counted], [])):
            self.assertEqual(goalloop._free_note(ctx, "G-0001", "T-01"), "")


class LogFault(FixCase):
    """E38-20: a run that ended on umwayi's own logbook is a free restart, not the third failed try."""

    def test_the_cause_word(self):
        self.assertEqual(gr.cause_of_exit(2, why="log_fault"), "log_fault")
        self.assertEqual(gr.cause_of_exit(2, why="unknown_exit_2"), "agent_exit_2")
        self.assertEqual(gr.cause_of_exit(2, role="tester", why="log_fault"), "log_fault")  # G-0713c (E39-27): the tester and the check that met the logbook lock are no failed try either

    def test_a_fix_try_that_ends_on_the_logbook_is_not_counted_and_restarts_free(self):
        goal = self.failed_task()
        before = gf.failed_tries(self.events(goal))
        self.fix(goal, [{"steps": [{"print": "The logbook can no longer be written."}, {"exit": 2}], "spend": 0}])
        events = self.events(goal)
        self.assertEqual(gf.failed_tries(events), before, "no counted try")
        self.assertIn(goallog.FREE_RESTART_KIND, [e["kind"] for e in events])
        self.assertTrue(any("log_fault" in line for line in self.out), self.out)


class ThirdAsk(Stuck):
    """E38-32: after an unusable second answer the guide is asked a third time to add the change to the open goal."""

    def plan_run(self, words):
        said, asked = [], []
        res = Res(spent_uu=1)
        answers = iter(words)
        fake = NS(packets=[NS(files=["umwayi/gapfeed.py"])], g={"text": "x", "plan_budget_uu": 50}, goal="G-M0143", root=self.root, say=said.append,
                  current_guide=lambda a, p, v: (a, p, v), replan_cap=lambda a, p, s, stands="": (9, []),
                  run_child=lambda *a, **k: asked.append(a) or res, plan_word=lambda r, n: next(answers),
                  replan_extras=lambda a: {}, overlap_goals=lambda p: "goal G-M0142 (umwayi/gapfeed.py)",
                  overlap_add_lines=lambda p: ["ADD LINE"], refused_exit=None, refused_last=None)
        fake.second_reply_line = lambda w, s: f"The guide's second answer was not usable ({w}), so {s}."
        with mock.patch.object(gr, "plan_share_lines", return_value=["SHARE"]), mock.patch.object(gr, "planning_prompt", side_effect=lambda *a, **k: list(a[3])), \
                mock.patch.object(gr, "_planning_own_display", return_value=""), mock.patch.object(gr, "_project_command", return_value=""):
            out = gr._PlanRun.replan_for_overlap(fake, res, "n", ["--cap-uu", "1", "--run-id", "x"], "a", "p", [], [], [], [])
        return out, said, asked

    def test_a_third_ask_names_the_goal_and_a_usable_third_plan_stands(self):
        (res, word), said, asked = self.plan_run(["context", None])
        self.assertIsNone(word)
        self.assertEqual(len(asked), 2)
        self.assertTrue(any("goal G-M0142 (umwayi/gapfeed.py)" in s and "Asking the guide once more" in s for s in said), said)
        self.assertTrue(any("asked a third time" in s for s in said), said)

    def test_two_unusable_answers_leave_the_first_plan(self):
        (res, word), said, asked = self.plan_run(["context", "context"])
        self.assertIsNone(word)
        self.assertEqual(len(asked), 2)
        self.assertTrue(any("third answer was not usable" in s for s in said), said)
