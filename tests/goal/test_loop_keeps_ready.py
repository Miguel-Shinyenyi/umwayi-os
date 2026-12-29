"""G-0134 T-01: the goal loop calls `goal next` once when under two approved tasks wait to build and no plan waits.

The fakes of the loop are those of test_goal_loop. `goal next` itself is real: a spy counts its calls and the guide's
planning run is the fake agent as a real child process.
"""

import contextlib
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import test_goal_loop as tl
from umwayi import goal as gl
from umwayi import goalbudget, goalloop, roundloop
from umwayi import goalstate as gs
from umwayi import kill, taskqueue


class ReadyCase(tl.LoopCase):
    def setUp(self):
        super().setUp()
        self.calls = []  # the arguments of each call of goal next

    def task_row(self, title="Add a thing"):
        taskqueue.add(self.root, "task", title, "", self.when)

    def run_loop(self, goal, passes=4, scripts=None, **env_kw):
        real = gl.next_goal

        def spy(ctx, *args):
            self.calls.append(args)
            return real(ctx, *args)
        if scripts is None:
            # G-0689a (R2-23): a plan that lists a file of another open goal is asked for twice; the default plan has a committed folder of its own
            if not (self.root / "umwayi" / "zoneR").exists():
                (self.root / "umwayi" / "zoneR").mkdir(parents=True)
                (self.root / "umwayi" / "zoneR" / "notes.md").write_text("notes\n", encoding="utf-8")
                tl.rs.git(self.root, "add", "umwayi/zoneR")
                tl.rs.git(self.root, "commit", "-q", "-m", "zone R")
            scripts = [{"steps": [cs.plan_line(1, folder="umwayi/zoneR")], "spend": 5}]
        c = self.ctx(scripts, **env_kw)
        with contextlib.ExitStack() as stack:
            for p in self.patches() + [mock.patch.object(gl, "next_goal", spy)]:
                stack.enter_context(p)
            return goalloop.run_loop(c, goal, 1, passes, self.nap)

    def goals(self):
        return gs.list_goals(self.root)

    def to_merged(self, goal):
        for state, reason, kw in (("running", "start", {}),
                                  ("in review", "checked", {"branch": f"umwayi/{goal.lower()}-t-01", "tip": "b" * 40,
                                                            "spent_uu": 10}),
                                  ("merged", "observed", {"commit": "b" * 40})):
            gs.change_state(self.root, goal, "T-01", state, reason, when=self.when, now=self.clock(), **kw)


class PlansOnceTests(ReadyCase):
    def test_a_call_that_left_no_plan_is_made_again_after_a_wait_and_the_wait_doubles(self):
        # scan 11 (Q-0377): it was once in a loop run, so one busy lock or refusal ended planning for the whole run
        goal = self.g_ready(1)
        self.task_row()
        refuse = {"steps": [], "spend": 1, "exit": 2}
        with mock.patch.object(goalloop, "PLAN_AGAIN_PASSES", 2), mock.patch.object(roundloop, "ROUND_WAIT_S", 0):  # G-0652: a row's next round waits ROUND_WAIT_S after a refusal; this test is about the pass wait
            self.run_loop(goal, passes=12, scripts=[refuse] * 12)
        # pass 1 calls; the wait is then 4 passes (one miss), then 8 (two misses)
        self.assertEqual(len(self.calls), 2, self.calls)

    def test_after_a_plan_was_made_the_wait_is_the_short_one(self):
        st = goalloop._State()
        self.assertEqual((st.plan_passes, st.plan_misses), (0, 0))
        self.assertLess(goalloop.PLAN_AGAIN_PASSES, goalloop.PLAN_AGAIN_MAX)

    def test_under_two_queued_tasks_goal_next_is_called_once_over_several_passes(self):
        goal = self.g_ready(1)
        self.task_row()
        self.assertEqual(self.run_loop(goal, passes=5), 0, self.err)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.children.started(), 1)
        self.assertEqual(len(self.goals()), 2)

    @mock.patch.object(goalloop.needsyou, "enabled", return_value=False)  # G-0619: with the panel on the line says the panel decides first
    def test_a_row_the_guide_finds_already_done_is_closed_and_the_next_row_is_planned_in_the_same_run(self, _panel_off):
        """The owner, 2026-12-12: a task that is already done is recognised, so nothing is built twice."""
        goal = self.g_ready(1)
        self.task_row("Work that is done")
        self.task_row("Work that is not done")
        covered = {"steps": [{"result": "UMWAYI-PLAN", "body": {"covered": True}}], "spend": 5}
        self.assertEqual(self.run_loop(goal, passes=5, scripts=[covered, {"steps": [cs.plan_line(1)], "spend": 5}]), 0, self.err)
        self.assertEqual(len(self.calls), 2)
        first, second = self.goals()[-2:]
        self.assertEqual(gs.read_goal(self.root, first)["refused"], "covered")
        self.assertIn("Work that is not done", gs.read_goal(self.root, second)["text"])
        rows = {r.title: r.status for r in taskqueue.list_rows(self.root) if r.kind == "task"}
        self.assertEqual(rows, {"Work that is done": "closed", "Work that is not done": "open"})
        self.assertIn(f"Loop: the guide of goal {first} found its queue task already done.", self.text())
        self.assertIn(f"Loop: the plan of goal {second} waits for your approval.", self.text())

    @mock.patch.object(goalloop.needsyou, "enabled", return_value=False)  # G-0619: with the panel on the line says the panel decides first
    def test_the_plan_waits_for_approval_and_stays_unapproved(self, _panel_off):
        goal = self.g_ready(1)
        self.task_row()
        self.run_loop(goal)
        new = self.goals()[-1]
        g = gs.read_goal(self.root, new)
        self.assertIsNotNone(g["plan"])
        self.assertIsNone(g["plan"]["answer"])
        self.assertFalse(g["approved"])
        self.assertEqual(gs.list_tasks(self.root, new), [])
        self.assertIn(f"Loop: the plan of goal {new} waits for your approval.", self.text())

    def test_the_recorded_guide_and_plan_budget_are_used(self):
        goal = self.g_ready(1)
        self.task_row()
        self.run_loop(goal)
        self.assertEqual(self.calls, [("claude-guide", 20, "", "")])
        g = gs.read_goal(self.root, self.goals()[-1])
        self.assertEqual((g["guide"], g["plan_budget_uu"]), ("claude-guide", 20))

    def test_loop_all_uses_the_record_of_an_approved_goal(self):
        self.g_ready(1)
        self.task_row()
        self.run_loop(goalloop.ALL)
        self.assertEqual(self.calls, [("claude-guide", 20, "", "")])

    def test_the_pass_where_every_task_is_merged_still_plans(self):
        goal = self.g_ready(1)
        self.to_merged(goal)
        self.task_row()
        self.assertEqual(self.run_loop(goal), 0, self.err)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.goals()), 2)
        self.assertIn("every task is merged", self.text())


class PlansNothingTests(ReadyCase):
    def test_two_queued_approved_tasks_call_nothing(self):
        goal = self.g_ready(4)
        self.publishing = False  # T-01 and T-02 stay ready (G-0132 starts one beside a waiting task), so two stay queued
        self.task_row()
        self.run_loop(goal)
        self.assertEqual(self.states(goal), ["in review", "in review", "queued", "queued"])
        self.assertEqual(self.calls, [])

    def test_a_plan_that_waits_does_not_stop_the_next_plan(self):
        # n19 (Q-1864): planning goes on while a pull request is open, up to the cap of 3, so a waiting plan no longer holds the next one
        goal = self.g_ready(1)
        self.g_start(1)
        self.task_row()
        self.run_loop(goal)
        self.assertEqual(self.calls, [("claude-guide", 20, "", "")])

    def test_the_kill_switch_starts_no_planning(self):
        goal = self.g_ready(1)
        self.task_row()
        kill.turn_on(self.root, self.when)
        self.assertEqual(self.run_loop(goal), 3)
        self.assertEqual(self.calls, [])

    def test_a_task_that_needs_the_owner_starts_no_planning(self):
        self.ending = "needs owner"
        goal = self.g_ready(1)
        self.task_row()
        self.run_loop(goal)
        self.assertEqual(self.states(goal), ["needs owner"])
        self.assertEqual(self.calls, [])

    def test_a_task_that_fails_and_ends_the_loop_starts_no_planning(self):
        self.ending = "failed"
        goal = self.g_ready(1)
        self.task_row()
        # G-0715i: this fake task has no branch, so its fix tries end as free restarts; the retry key is no longer held for them (E41-31). The test pins
        # that a failed task starts no planning, not the restarts, so the release is switched off here
        with mock.patch.object(goalloop, "_release_uncounted"):
            self.assertEqual(self.run_loop(goal), 2)
            self.assertEqual(self.run_loop(goal), 2)  # and a new loop run finds it failed already
        self.assertEqual(self.calls, [])

    def test_a_stopped_task_starts_no_planning(self):
        goal = self.g_ready(1)
        gs.change_state(self.root, goal, "T-01", "needs owner", "unclear", when=self.when, now=self.clock())
        self.assertEqual(self.call("answer", goal, "T-01", "no"), 0, self.err)
        self.task_row()
        self.run_loop(goal)
        self.assertEqual(self.calls, [])


class RefusalTests(ReadyCase):
    def test_no_open_task_row_makes_no_goal_and_says_nothing(self):
        goal = self.g_ready(1)
        self.assertEqual(self.run_loop(goal), 0, self.err)
        self.assertEqual(self.goals(), [goal])
        self.assertEqual(self.children.started(), 0)
        self.assertNotIn("no plan was made", self.text())
        self.assertNotIn("queue.md", self.text())
        self.assertEqual(self.started, [(goal, "T-01")])

    def test_no_open_task_row_in_the_done_pass_ends_with_0(self):
        goal = self.g_ready(1)
        self.on_nap = lambda n: self.merge_next.append("T-01")
        self.assertEqual(self.run_loop(goal, passes=10), 0, self.err)
        self.assertEqual(self.goals(), [goal])
        self.assertIn("every task is merged", self.text())

    def check_refusal(self, goal, **env_kw):
        self.task_row()
        before = len(self.out) + len(self.err)
        self.assertEqual(self.run_loop(goal, **env_kw), 0, self.err)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.children.started(), 0)
        said = (self.out + self.err)[before:]
        self.assertEqual(len([l for l in self.out + self.err if l.startswith("Loop: no plan was made.")]), 1, said)
        return self.text()

    def test_a_plan_budget_over_the_run_limit_prints_one_line(self):
        goal = self.g_ready(1)
        with mock.patch.object(gl, "_per_run", lambda ctx: 5):
            text = self.check_refusal(goal)
        self.assertIn("--plan-budget-uu", text)
        self.assertEqual(self.goals(), [goal])

    def test_a_budget_refusal_of_the_planning_run_prints_one_line(self):
        goal = self.g_ready(1)
        with mock.patch.object(goalbudget, "day_left_uu", lambda *a, **kw: 0):
            self.to_merged(goal)  # no task run: the loop plans in the done pass
            text = self.check_refusal(goal)
        self.assertIn("did not start", text)
        self.assertEqual(text.count("plans it now"), 1)  # only from the first goal of this test


if __name__ == "__main__":
    unittest.main()
