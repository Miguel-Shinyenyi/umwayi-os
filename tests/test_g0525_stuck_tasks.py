"""G-0525 (e2e 16): a halted goal's stuck task becomes a gap row, goal creation plans the row for up to 6 rounds, and a goal that is dead
holds neither a row nor Boot. Planted root, no network, no helper."""
import datetime
from pathlib import Path
from unittest import mock

from deploy import boot, rootstate
from tests import test_deploy_driver as base
from tests.goal import cmdsupport as cs
from tests.test_panel_approves import Case
from umwayi import gapfeed, goal as gl, goalloop, goalstate as gs, taskqueue


class Stuck(Case):
    def setUp(self):
        super().setUp()
        Path(self.root, "main-goal.md").write_text("Make it.\n\n## Current module\n\nShadow mode\n", encoding="utf-8")
        self.said = []
        p = mock.patch.object(gapfeed, "say", self.said.append)
        p.start()
        self.addCleanup(p.stop)

    def qctx(self):
        return gl.make_ctx(self.root, out=self.said.append)

    def gaps(self):
        return [r for r in taskqueue.open_tasks(self.root) if gapfeed.MARK in r.title]

    def fail_task(self, goal, reason, task="T-01"):
        gs.change_state(self.root, goal, task, "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, task, "failed", reason, when=self.when, now=self.clock())

    def feed(self, goal, task="T-01"):
        goalloop._feed_stuck(self.qctx(), goal, gs.read_task(self.root, goal, task))

    def plan_again(self):
        text = gl._next_text(self.qctx())
        self.assertEqual(self.call("start", text, "claude-guide", 20, scripts=[{"steps": [cs.plan_line(2, 40)], "spend": 5}]), 0, self.err)
        return gs.list_goals(self.root)[-1], text


class GapRowsAreRounds(Stuck):
    def test_each_failed_word_is_fed_and_goal_next_picks_it_though_the_row_is_not_titled_with_the_module(self):
        for word in ("scope", "builder"):
            goal = self.g_approved()
            self.fail_task(goal, word)
            with mock.patch("umwayi.goalfix.failed_tries", return_value=0), mock.patch.object(goalloop, "_rules_refuse", return_value="r-1"):  # G-0711b (E38-19): a row with tries left only when no try can start
                self.feed(goal)
            row = next(r for r in self.gaps() if r.title.startswith(goal))
            self.assertIn("parked as failed_" + word, row.title)
            self.assertFalse(row.title.startswith("Shadow:"))
            self.assertEqual(gl._next_row(self.qctx()).id, self.gaps()[0].id)
            taskqueue.close(self.root, self.gaps()[0].id, self.when, reason="test")
            for other in self.gaps():
                taskqueue.close(self.root, other.id, self.when, reason="test")

    def test_a_fix_cap_wait_is_fed_with_the_real_failed_tries_and_goes_round_six_times(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        row = self.gaps()[0]
        self.assertIn("parked as fix_cap", row.title)
        for n in range(1, 7):
            new, text = self.plan_again()
            self.assertIn(f"Goal creation: row {row.id} round {n} of 6", self.said)
            if n > 1:
                self.assertIn(f"plan {n - 1} of this row was stopped before it was approved. Round {n} of 6", text)
            gs.stop_goal(self.root, new, "owner", when=self.when, now=int(self.clock()))
        self.assertIsNone(gl._next_row(self.qctx()))
        self.assertIn(f"Goal creation: row {row.id} discarded after 6 rounds (reason plan_stopped)", self.said)

    def test_a_goal_made_from_the_row_whose_planning_run_was_cut_holds_the_row_until_it_is_stopped(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        row = self.gaps()[0]
        gs.start_goal(self.root, gl._next_text(self.qctx()), "claude-guide", 20, when=self.when, now=int(self.clock()))  # no plan came of it
        cut = gs.list_goals(self.root)[-1]
        # G-0681c (on purpose): a goal with no plan is in work only while its planning run can still be running (under gl.GHOST_AGE_S);
        # older, it is a ghost and uses no round. The context here is the minute the goal was made.
        young = gl.make_ctx(self.root, out=self.said.append, now=int(self.clock()))
        self.assertIsNone(gl._next_row(young), "the row is in work while the goal is alive")
        old = gl.make_ctx(self.root, out=self.said.append, now=int(self.clock()) + gl.GHOST_AGE_S)
        self.assertEqual(gl._next_row(old).id, row.id, "a start that made no plan for 5 minutes is a ghost: the row is planned again")
        gs.stop_goal(self.root, cut, "owner", when=self.when, now=int(self.clock()))
        self.assertEqual(gl._next_row(self.qctx()).id, row.id)  # the stop frees the row for round 2


class PlanFailureSaysTheRound(Stuck):
    def test_a_refused_plan_still_says_the_round_and_the_row(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "fix_cap", when=self.when, now=self.clock())
        row = self.gaps()[0]
        said, warned = [], []
        ctx = gl.make_ctx(self.root, out=said.append, err=warned.append)
        st = goalloop._State()

        def fake_next(held, *a, **k):
            held.say(f"Goal creation: row {row.id} round 1 of 6")
            held.say("Planning from queue row %s." % row.id)
            gs.start_goal(self.root, "Plan the queue task %s: x" % row.id, "claude-guide", 20, when=self.when, now=int(self.clock()))
            held.err("No: the plan was refused (field).")
            return 2
        with mock.patch.object(gl, "next_goal", fake_next), mock.patch.object(goalloop, "_guide_turn", lambda c, g: (g["guide"], "", "")):
            g = goalloop._recorded_planner(ctx, goalloop.ALL)
            self.assertEqual(goalloop._plan_once(ctx, goalloop.ALL, g, st), "failed")
        self.assertIn(f"Goal creation: row {row.id} round 1 of 6", said)
        self.assertTrue(any("was planned from queue row %s" % row.id in x and "no plan came of it" in x for x in said), said)


class BootAndStaleGoals(Stuck):
    def test_a_halted_goal_does_not_hold_boot_but_a_goal_with_work_does(self):
        halted = self.g_approved()
        self.fail_task(halted, "scope")
        self.assertTrue(boot.settled_goal(self.root, halted))
        self.assertTrue(boot.no_goal_in_play(self.root))
        self.assertIsNone(boot.in_play_describe(self.root))
        live = self.g_approved()
        self.assertFalse(boot.settled_goal(self.root, live))
        self.assertFalse(boot.no_goal_in_play(self.root))
        self.assertIn(live, boot.in_play_describe(self.root)[0])
        self.assertNotIn(halted, boot.in_play_describe(self.root)[0])

    def test_a_task_that_needs_the_owner_keeps_its_goal_in_play(self):
        goal = self.g_approved()
        gs.change_state(self.root, goal, "T-01", "needs owner", "leftover", when=self.when, now=self.clock())
        self.assertFalse(boot.no_goal_in_play(self.root))

    def test_a_goal_with_no_plan_holds_boot_until_the_driver_stops_it_after_one_day(self):
        goal = gs.start_goal(self.root, "Plan the queue task Q-0001: x", "claude-guide", 20, when=self.when, now=int(self.clock()))
        self.assertFalse(boot.no_goal_in_play(self.root))


class DriverStopsOldNoPlanGoals(base.Case):
    def test_the_boundary_a_goal_made_one_day_ago_is_kept_and_one_made_two_days_ago_is_stopped(self):
        from umwayi import goalstate as gs2
        ages = {"G-0001": 2, "G-0002": 1, "G-0003": 0}
        today = datetime.date.fromisoformat(self.driver().today())  # planted by the test driver, no real clock
        state = rootstate.RootState(False, 0, (), {}, (), {})
        plain = {"approved": False, "stopped": None, "refused": None, "plan": None}
        with mock.patch.object(rootstate, "read", lambda root, d: state), \
                mock.patch.object(rootstate, "created_day", lambda root, n: today - datetime.timedelta(days=ages[n])), \
                mock.patch.object(gs2, "list_goals", lambda root: sorted(ages)), mock.patch.object(gs2, "read_goal", lambda root, n: dict(plain)):
            self.assertEqual(self.driver().unplanned_goals(), ["G-0001"])

    def test_only_a_goal_with_no_plan_older_than_one_day_is_stopped_with_one_line(self):
        from umwayi import goalstate as gs2
        ages = {"G-0001": 2, "G-0002": 1, "G-0003": 5, "G-0004": 5, "G-0005": 5}
        goals = {"G-0001": {}, "G-0002": {}, "G-0003": {"plan": {"x": 1}}, "G-0004": {"refused": "field"}, "G-0005": {"approved": True}}
        today = datetime.date.fromisoformat(self.driver().today())

        def read(root, name):
            return dict({"approved": False, "stopped": None, "refused": None, "plan": None}, **goals[name])

        def day(root, name):
            return today - datetime.timedelta(days=ages[name])
        state = rootstate.RootState(False, 0, (), {}, (), {})
        with mock.patch.object(rootstate, "read", lambda root, d: state), mock.patch.object(rootstate, "created_day", day), \
                mock.patch.object(gs2, "list_goals", lambda root: sorted(goals)), mock.patch.object(gs2, "read_goal", read):
            d = self.driver(goal_stop=lambda root, goal: True)
            self.assertEqual(d.unplanned_goals(), ["G-0001"])
            self.assertEqual(d.stop_old_plans(), ["G-0001"])
        self.assertTrue(any("goal G-0001 had no plan for more than 1 day, so the panel stopped it." in x for x in self.out), self.out)
