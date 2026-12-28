"""G-0703c: shadow mode never waits for a person at a cap (Q-1435, Q-1438) and a ready fix try starts while the drain is held (Q-1442).

Q-1435: a task held by the worktree cap is retried up to MAX_RECHECKS times; after that the panel answers no (named in one line), a queue row plans
it again. Before, it stayed `needs owner` for ever, in a run with no owner.
Q-1438: the owner plan cap (5) and the ready plan cap (3) never hold a goal for a person in shadow mode. These tests confirm it with fixtures.
Q-1442: the driver holds the slice end while a fix try is ready and BUILD_MIN_S are left; the loop must start that try. Before, its floor was the
measured median of the slice, so a slow slice made the loop refuse what the driver held the lane for."""
import dataclasses
import types
import unittest
from unittest import mock

from deploy import driver
from tests.goal.goalsupport import GoalCase
from umwayi import goal as gl
from umwayi import goalloop, goalrun as gr, goalstate as gs, needsyou, taskqueue

SHADOW = "# Goal\n\n## Current module\n`Shadow mode`\n"
CAP = (("cause", {"word": "worktree_cap"}),)


class Ctx:
    def __init__(self, root, now, when):
        self.root, self.now, self.when, self.said = root, now, when, []

    def say(self, line):
        self.said.append(line)


class CapEndTests(GoalCase):
    def capped(self, shadow=True):
        (self.root / "main-goal.md").write_text(SHADOW if shadow else "# Goal\n", encoding="utf-8")
        goal = self.approved()
        self.move(goal, "T-01", "needs owner", "leftover", facts=CAP)
        return goal

    def retry(self, goal, times):
        ctx, st = Ctx(self.root, self.clock(), self.when), goalloop._State()
        for _ in range(times):
            needsyou.bump(self.root, goal, "T-01", "worktree_cap")
        with mock.patch.object(gr, "free_worktrees", return_value=[]), mock.patch.object(gr, "worktrees_full", return_value=False):
            goalloop._requeue_capped(ctx, st)
        return ctx

    def test_after_the_retries_the_panel_answers_no_and_a_row_plans_it_again(self):
        goal = self.capped()
        ctx = self.retry(goal, needsyou.recheck_limit(self.root, "worktree_cap"))
        t = gs.read_task(self.root, goal, "T-01")
        self.assertEqual((t["state"], t["reason"]), ("stopped", "owner"))  # old code: `needs owner` for ever
        self.assertEqual(len(ctx.said), 1, ctx.said)
        self.assertIn("The panel answered no (shadow mode, not the owner)", ctx.said[0])
        rows = [r for r in taskqueue.open_tasks(self.root) if r.title.startswith("Worktree cap: plan goal")]
        self.assertEqual(len(rows), 1)
        self.assertIn(rows[0].id, ctx.said[0])
        self.assertIn("Approval answered", self.logbook_text())

    def test_before_the_retries_are_used_the_task_still_waits_for_a_tree(self):
        goal = self.capped()
        ctx = self.retry(goal, needsyou.recheck_limit(self.root, "worktree_cap") - 1)
        self.assertNotEqual(gs.read_task(self.root, goal, "T-01")["state"], "stopped")
        self.assertFalse([line for line in ctx.said if "answered no" in line])

    def test_outside_shadow_mode_nothing_is_answered(self):
        goal = self.capped(shadow=False)
        self.retry(goal, needsyou.MAX_RECHECKS)
        self.assertEqual(gs.read_task(self.root, goal, "T-01")["state"], "needs owner")


class PlanCapTests(GoalCase):
    """Q-1438: the sentinel is raised by the first check AFTER the cap check, so reaching it proves the cap did not hold the plan."""
    class Passed(Exception):
        pass

    def ctx(self):
        return gl.Ctx(self.root, int(self.clock()), lambda line: None, lambda line: None)

    def reaches(self, fn, shadow):
        (self.root / "main-goal.md").write_text(SHADOW if shadow else "# Goal\n", encoding="utf-8")
        goal = self.approved()
        with mock.patch.object(goalloop, "_halt", return_value=False), mock.patch.object(goalloop, "_owner_waiting_count", return_value=7), \
                mock.patch.object(goalloop, "_end_all", side_effect=self.Passed):
            try:
                fn(self.ctx(), goal)
            except self.Passed:
                return True
        return False

    def test_seven_plans_for_the_owner_hold_no_plan_in_shadow_mode(self):
        self.assertTrue(self.reaches(lambda c, g: goalloop._wants_plan(c, goalloop.ALL), True))
        self.assertTrue(self.reaches(lambda c, g: goalloop._wants_extra_plan(c, goalloop.ALL), True))

    def test_outside_shadow_mode_the_owner_cap_still_holds(self):
        self.assertFalse(self.reaches(lambda c, g: goalloop._wants_plan(c, goalloop.ALL), False))
        self.assertFalse(self.reaches(lambda c, g: goalloop._wants_extra_plan(c, goalloop.ALL), False))

    def test_keep_ready_says_capped_only_outside_shadow_mode(self):
        for shadow, word in ((True, "nothing"), (False, "capped")):
            (self.root / "main-goal.md").write_text(SHADOW if shadow else "# Goal\n", encoding="utf-8")
            self.approved()
            ids = [f"G-90{n}" for n in range(7)]
            st, said = goalloop._State(), []
            ctx = dataclasses.replace(self.ctx(), out=said.append)
            with mock.patch.object(goalloop, "_owner_waiting_goals", return_value=ids), mock.patch.object(goalloop, "_gap_row_next", return_value=False), \
                    mock.patch.object(goalloop, "_wants_plan", return_value=None), mock.patch.object(goalloop, "lane", return_value=goalloop.PLAN_LANE), \
                    mock.patch.object(goalloop, "_build_left", return_value=None), mock.patch.object(goalloop.gl, "free_held_rows"):
                self.assertEqual(goalloop._keep_ready(ctx, goalloop.ALL, st), word, shadow)

    def test_the_ready_cap_waits_for_builds_and_the_panel_never_for_a_person(self):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        st = types.SimpleNamespace(plan_misses=0)
        with mock.patch.object(goalloop, "_pr_open", return_value=False), mock.patch.object(goalloop, "_ready_total", return_value=goalloop.MAX_READY_PLANS), \
                mock.patch.object(goalloop, "_fill_cap", return_value=goalloop.MAX_READY_PLANS):
            why = goalloop._fill_hold(self.ctx(), goalloop.ALL, st, "made")
        self.assertIn("runnable or waiting for the panel", why)
        for word in ("owner", "person", "you"):
            self.assertNotIn(word, why.replace("goal(s)", ""))

    def test_a_plan_the_panel_sent_to_the_owner_counts_in_neither_cap_in_shadow_mode(self):
        (self.root / "main-goal.md").write_text(SHADOW, encoding="utf-8")
        with mock.patch.object(goalloop, "_owner_waiting_count", return_value=9):
            self.assertEqual(goalloop._owner_cap_count(types.SimpleNamespace(root=self.root)), 0)
        self.assertLess(0, goalloop.MAX_OWNER_PLANS)


class FixFloorTests(unittest.TestCase):
    def test_the_driver_hold_and_the_loop_floor_are_one_number(self):
        self.assertEqual(driver.BUILD_MIN_S, goalloop.MIN_BUILD_START_S)

    def test_a_slow_slice_does_not_raise_the_floor_of_a_fix_try_above_the_drivers_hold(self):
        with mock.patch.object(goalloop, "_RUNS", [700, 720, 740]):
            self.assertEqual(goalloop.start_floor(), 740)  # n04 (Q-1887): max(median, longest of fewer than 8 runs); was the median 720
            self.assertEqual(goalloop.fix_floor(), 740)  # G-0721b: the one end floor of the driver and the loop (upper quartile of the runs), not the flat 420
        with mock.patch.object(goalloop, "_RUNS", [50, 60, 70]):
            self.assertEqual(goalloop.fix_floor(), driver.BUILD_MIN_S)  # a fast slice keeps the flat floor

    def test_the_loop_starts_a_fix_try_with_the_drivers_hold_still_on(self):
        said = []
        left = 740 + 30  # G-0721b: the driver holds the drain while more than the measured end floor is left
        with mock.patch.object(goalloop, "_RUNS", [700, 720, 740]), mock.patch.object(goalloop, "_build_left", return_value=left):
            self.assertTrue(goalloop.build_may_start(said.append, "fix try", floor=goalloop.fix_floor()), said)


class IdleWordTests(unittest.TestCase):
    def test_a_cap_parked_task_makes_the_loop_wait_not_pick_it_again(self):
        self.assertIn("worktree_cap_wait", goalloop.IDLE_WORDS)
        import inspect
        self.assertIn("st.idle = o.word in IDLE_WORDS", inspect.getsource(goalloop))


class RetryFailedTests(unittest.TestCase):
    def run_retry(self, runs, left):
        said, notes = [], []
        ctx = mock.Mock(root="r")
        ctx.say = said.append
        st = mock.Mock(held=set(), busy={}, passes=1, idle=False, nostart=set())
        st.note = lambda c, line: notes.append(line)
        st.note_once = lambda c, key, line: notes.append(line)
        task = {"id": "T-01", "state": "failed"}
        lp = goalloop
        with mock.patch.object(lp, "_tasks_of_open_goal", return_value=[task]), mock.patch.object(lp, "_holds_pull_request", return_value=None), \
                mock.patch.object(lp, "_rules_refuse", return_value=None), mock.patch.object(lp, "_check_module_missing", return_value=None), \
                mock.patch.object(lp.gs, "task_free", return_value=True), mock.patch.object(lp.gl, "_events", return_value=([], None)), \
                mock.patch.object(lp.gl, "fix_run") as fix, mock.patch.object(lp.gr, "worktrees_full", return_value=False), \
                mock.patch.object(lp, "_RUNS", runs), mock.patch.object(lp, "_build_left", return_value=left), mock.patch.object(lp, "_loop_name", return_value=""), \
                mock.patch.object(lp.goalfix, "note_history"):  # Q-1887: the fake root "r" must not get a history file in the working directory
            lp._retry_failed(ctx, "G-0001", st)
        return fix, notes

    def test_a_ready_fix_try_starts_while_the_driver_holds_the_drain(self):  # Q-1442
        fix, notes = self.run_retry([700, 720, 740], 740 + 30)
        fix.assert_called_once()  # old code: "no fix try starts, 450 s left, a build needs at least 720 s"

    def test_a_fix_try_does_not_start_below_the_drivers_hold(self):
        fix, notes = self.run_retry([700, 720, 740], 740 - 30)
        fix.assert_not_called()
        self.assertTrue(any("no fix try starts" in n for n in notes), notes)


if __name__ == "__main__":
    unittest.main()
