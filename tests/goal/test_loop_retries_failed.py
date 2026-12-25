"""G-0256 (queue rows Q-0187 and Q-0202): the goal loop gives a failed task a fix try by itself, within the cap of three.

The real supervisor with fake helpers as real child processes, in a real git root; the loop is the real one."""
import unittest
from unittest import mock

from tests.goal import cmdsupport as cs
from tests.goal import runsupport as rs
from umwayi import goal as gl
from umwayi import goalfix, goallog, goalloop, needsyou
from umwayi import goalstate as gs

T1 = "T-01"


def fixing(n, verdict="pass"):
    tail = [{"steps": rs.tester_steps((verdict,)), "spend": 1}]
    if verdict == "pass":
        tail.append({"steps": rs.check_steps(), "spend": 1})
    return [{"steps": rs.builder_steps(files={"umwayi/piece1.py": f"x = {n + 1}\n"}), "spend": 1}] + tail


class RetryTests(cs.CmdCase):
    def failed_goal(self):
        goal = self.g_approved()
        code = self.call("run", goal, scripts=[{"steps": rs.builder_steps(goal, T1), "spend": 2},
                                               {"steps": rs.tester_steps(("fail",)), "spend": 1}])
        self.assertEqual((code, self.task_state(goal)), (2, ("failed", "tests")), self.err)
        del self.out[:], self.err[:]
        return goal

    def loop(self, goal, scripts, passes=2):
        return goalloop.run_loop(self.ctx(scripts), goal, 1, passes, lambda s: None)

    def tries(self, goal):
        return goalfix.try_results(goallog.read(gs.events_path(self.root, goal, T1).read_bytes())[0])

    def test_a_failed_task_gets_a_fix_try_by_itself_and_reaches_review(self):
        goal = self.failed_goal()
        self.loop(goal, fixing(1))
        self.assertEqual(self.task_state(goal), ("in review", "checked"), self.out + self.err)
        self.assertEqual(self.tries(goal), ["passed"])
        self.assertTrue(any("Fix try 1 of 3 starts by itself" in line for line in self.out), self.out)

    def test_three_failed_tries_are_the_cap_and_then_it_asks_once(self):
        goal = self.failed_goal()
        scripts = fixing(1, "fail") + fixing(2, "fail") + fixing(3, "fail") + fixing(4)
        self.loop(goal, scripts, passes=6)
        self.assertEqual(self.tries(goal), ["failed", "failed", "failed"])
        self.assertEqual(self.task_state(goal), ("needs owner", "fix_cap"))
        self.assertEqual(self.children.started(), 6)  # three tries of a builder and a tester; the fourth script never ran
        started = [line for line in self.out if "starts by itself" in line]
        self.assertEqual(len(started), 3, self.out)

    def test_a_try_that_met_a_busy_lock_is_asked_for_again_only_after_a_wait_not_in_every_pass(self):
        # Changed on 2026-12-13 (Q-0373): it was "not asked for again in the same loop", which left the task failed
        # until the loop was started again. It is asked for again after a wait that doubles: pass 1 and pass 3 of 4.
        goal = self.failed_goal()
        from umwayi import goalrun as gr
        with gr.run_lock(self.root):  # something else has the root: the try does not start
            code = self.loop(goal, fixing(1), passes=4)
        self.assertEqual((self.children.started(), self.tries(goal)), (0, []))
        self.assertEqual(self.task_state(goal), ("failed", "tests"))
        self.assertEqual(len([line for line in self.out if "starts by itself" in line]), 2, self.out)
        self.assertEqual(code, 0)  # the loop does not end on the task while a retry still waits (it was 2)

    def test_a_stopped_task_and_a_goal_with_no_failed_task_get_no_try(self):
        goal = self.g_approved()
        self.loop(goal, self.good_scripts(), passes=1)
        self.assertFalse(any("starts by itself" in line for line in self.out))


class WaitingListTests(cs.CmdCase):
    """Queue row Q-0201: one list of what waits for the owner, each with its command, said when it changes.
    G-0527: the waits use the reason `dirty`, which is the owner's alone; a wait with an open gap row is `handled` (test_g0527_handled_gaps)."""

    def test_the_list_names_plans_tasks_that_need_the_owner_tasks_in_review_and_halted_tasks(self):
        waiting = self.g_start()  # a plan that waits for approval
        goal = self.g_start(3)
        self.assertEqual(self.g_approve(goal, goal_budget_uu=200), 0, self.err)
        gs.change_state(self.root, goal, "T-01", "running", "start", when=self.when, now=self.clock())
        gs.change_state(self.root, goal, "T-01", "in review", "checked", when=self.when, now=self.clock(),
                        branch=f"umwayi/{goal.lower()}-t-01", tip="b" * 40)
        gs.change_state(self.root, goal, "T-02", "needs owner", "dirty", when=self.when, now=self.clock())
        with mock.patch.object(needsyou, "enabled", lambda environ=None: False):  # G-0619: with the panel on, a plan no vote has read is the panel's
            lines = goalloop.waiting_for_owner(self.ctx())
        self.assertEqual(lines, [
            f"the plan of goal {waiting}: umwayi goal show {waiting}, then {gl.APPROVE_COMMAND % waiting} (reason: no_panel_line)",  # G-0653
            f"goal {goal} task T-01 is in review and not published yet",
            f"goal {goal} task T-02 needs you (dirty): umwayi goal answer {goal} T-02 yes|no"])

    def test_the_loop_says_the_list_before_it_waits_and_again_only_when_it_changed(self):
        goal = self.g_approved(1)
        gs.change_state(self.root, goal, "T-01", "needs owner", "dirty", when=self.when, now=self.clock())
        goalloop.run_loop(self.ctx(), goal, 1, 3, lambda s: None)
        heads = [line for line in self.out if line.startswith("Owner list (")]  # G-0612: a pass with no change says one short `unchanged` line
        self.assertEqual(heads, ["Owner list (1):"], self.out)
        self.assertIn(f"  1. goal {goal} task T-01 needs you (dirty): umwayi goal answer {goal} T-01 yes|no", self.out)

    def test_a_list_that_did_not_change_is_said_again_after_an_hour(self):
        import dataclasses
        goal = self.g_approved(1)
        gs.change_state(self.root, goal, "T-01", "needs owner", "dirty", when=self.when, now=self.clock())
        st, ctx = goalloop._State(), self.ctx()
        goalloop._say_waiting(ctx, st)
        goalloop._say_waiting(dataclasses.replace(ctx, now=ctx.now + 1800), st)
        self.assertEqual(len([line for line in self.out if line.startswith("Owner list (")]), 1)
        goalloop._say_waiting(dataclasses.replace(ctx, now=ctx.now + goalloop.OWNER_LIST_AGAIN_S), st)
        self.assertEqual(len([line for line in self.out if line.startswith("Owner list (")]), 2)

    def test_nothing_waiting_is_no_list(self):
        self.g_approved(1)
        self.assertEqual(goalloop.waiting_for_owner(self.ctx()), [])


if __name__ == "__main__":
    unittest.main()
